"""Moteur de recherche plein texte basé sur SQLite FTS5 avec assainissement strict."""

from __future__ import annotations

import re
import time
import unicodedata
from typing import List, Tuple

from .database import DatabaseManager
from .models import SearchHit, SearchQuery, SearchResponse
from .text_processor import build_highlighted_snippet

_TOKEN_RE = re.compile(r'"([^"]+)"|(\S+)', re.UNICODE)
# \u0300-\u036f : diacritiques combinants (texte NFD que la normalisation NFC n'a pas recomposé)
_SAFE_WORD_RE = re.compile(r"[\wÀ-ÖØ-öø-ÿ\u0300-\u036f'-]+", re.UNICODE)


def _quote_fts_term(term: str) -> str:
    escaped = term.replace('"', '""').strip()
    return f'"{escaped}"' if escaped else ""


def compile_fts_query(raw_query: str, mode: str = "all") -> Tuple[str, List[str]]:
    """
    Transforme une requête utilisateur libre en expression FTS5 sûre et valide.
    Retourne (expression_fts5, termes_a_surligner).
    """
    # NFC : « é » saisi en NFD (e + accent combinant, fréquent sous macOS ou par copier-coller)
    # ne doit pas couper le mot en deux (« cafe » + « »)
    cleaned = unicodedata.normalize("NFC", raw_query or "").strip()
    if not cleaned:
        return "", []

    # Mode expression exacte
    if mode == "exact":
        phrase = cleaned.strip('"').strip()
        if not phrase:
            return "", []
        return _quote_fts_term(phrase), [phrase]

    tokens: List[Tuple[str, bool]] = []  # (texte, est_guillemets)
    for m in _TOKEN_RE.finditer(cleaned):
        if m.group(1) is not None:
            phrase = m.group(1).strip()
            if phrase:
                tokens.append((phrase, True))
        elif m.group(2) is not None:
            tokens.append((m.group(2), False))

    if not tokens:
        return "", []

    highlight_terms: List[str] = []

    if mode == "any":
        parts = []
        for tok, is_phrase in tokens:
            if is_phrase:
                parts.append(_quote_fts_term(tok))
                highlight_terms.append(tok)
            else:
                for w in _SAFE_WORD_RE.findall(tok):
                    parts.append(_quote_fts_term(w))
                    highlight_terms.append(w)
        parts = [p for p in parts if p]
        return " OR ".join(parts), highlight_terms

    if mode == "boolean":
        expr_parts: List[str] = []
        prev_was_operand = False
        pending_op: str | None = None
        for tok, is_phrase in tokens:
            upper = tok.upper()
            if not is_phrase and upper in {"AND", "OR", "NOT"}:
                if upper == "NOT":
                    if prev_was_operand:
                        pending_op = "NOT"
                    else:
                        # SQLite FTS5 exige un opérande gauche avant NOT
                        continue
                elif prev_was_operand:
                    pending_op = upper
                continue

            if not is_phrase and tok.startswith("-") and len(tok) > 1:
                neg_words = _SAFE_WORD_RE.findall(tok[1:])
                if prev_was_operand and neg_words:
                    expr_parts.append("NOT " + _quote_fts_term(" ".join(neg_words)))
                continue

            if is_phrase:
                operand = _quote_fts_term(tok)
                if pending_op != "NOT":
                    highlight_terms.append(tok)
            else:
                words = _SAFE_WORD_RE.findall(tok)
                if not words:
                    continue
                operand = " ".join(_quote_fts_term(w) for w in words)
                if pending_op != "NOT":
                    highlight_terms.extend(words)

            if prev_was_operand:
                expr_parts.append(pending_op or "AND")
            expr_parts.append(operand)
            prev_was_operand = True
            pending_op = None

        return " ".join(expr_parts), highlight_terms

    # Mode "all" (défaut) : tous les mots avec support implicite de "-mot" et guillemets
    positive_parts: List[str] = []
    negative_parts: List[str] = []
    for tok, is_phrase in tokens:
        if is_phrase:
            positive_parts.append(_quote_fts_term(tok))
            highlight_terms.append(tok)
        elif tok.startswith("-") and len(tok) > 1:
            words = _SAFE_WORD_RE.findall(tok[1:])
            if words:
                negative_parts.append(_quote_fts_term(" ".join(words)))
        else:
            words = _SAFE_WORD_RE.findall(tok)
            for w in words:
                positive_parts.append(_quote_fts_term(w))
                highlight_terms.append(w)

    if not positive_parts:
        return "", []
    expr = " AND ".join(positive_parts)
    if negative_parts:
        expr = " ".join([expr] + [f"NOT {n}" for n in negative_parts])
    return expr, highlight_terms


class SearchEngine:
    """Exécute les requêtes FTS5 classées par pertinence BM25 avec pagination."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def search(self, query: SearchQuery) -> SearchResponse:
        start_time = time.perf_counter()
        page = max(1, int(query.page))
        page_size = max(1, min(100, int(query.page_size)))
        offset = (page - 1) * page_size

        fts_expr, highlight_terms = compile_fts_query(query.raw_query, query.mode)
        if not fts_expr:
            return SearchResponse(
                hits=[],
                total_results=0,
                total_books=0,
                page=page,
                page_size=page_size,
                fts_expression="",
                elapsed_ms=0.0,
                warnings=[],
            )

        filters: List[str] = ["chapters_fts MATCH ?"]
        params: List[object] = [fts_expr]

        def _esc(val: str) -> str:
            return val.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

        if query.book_id is not None:
            filters.append("c.book_id = ?")
            params.append(int(query.book_id))
        if query.author_filter.strip():
            filters.append("b.authors LIKE ? ESCAPE '\\'")
            params.append(f"%{_esc(query.author_filter.strip())}%")
        if query.title_filter.strip():
            filters.append("(b.title LIKE ? ESCAPE '\\' OR b.description LIKE ? ESCAPE '\\')")
            pat = f"%{_esc(query.title_filter.strip())}%"
            params.extend([pat, pat])
        if query.language_filter.strip():
            filters.append("LOWER(b.language) = LOWER(?)")
            params.append(query.language_filter.strip())
        if query.volume_filter.strip():
            filters.append("EXISTS (SELECT 1 FROM locations lv WHERE lv.book_id = b.id AND lv.volume_id = ?)")
            params.append(query.volume_filter.strip())

        st = (query.status_filter or "").strip().lower()
        if st == "indexed":
            filters.append("b.status = 'indexed'")
        elif st == "missing":
            filters.append("b.status = 'missing'")
        elif st == "in_progress":
            filters.append(
                "EXISTS (SELECT 1 FROM reading_history rh WHERE rh.book_id = b.id AND rh.is_finished = 0 AND rh.reading_position > 0 AND rh.reading_position < 0.98)"
            )
        elif st == "finished":
            filters.append(
                "EXISTS (SELECT 1 FROM reading_history rh WHERE rh.book_id = b.id AND (rh.is_finished = 1 OR rh.reading_position >= 0.98))"
            )
        elif st == "unread":
            filters.append("NOT EXISTS (SELECT 1 FROM reading_history rh WHERE rh.book_id = b.id)")
        elif st == "favorites":
            filters.append("EXISTS (SELECT 1 FROM favorites fv WHERE fv.book_id = b.id)")

        where_sql = " AND ".join(filters)
        sort_key = (query.sort_by or "relevance").strip().lower()
        if sort_key == "title":
            order_sql = "b.title COLLATE NOCASE ASC, score ASC, c.chapter_order ASC"
        elif sort_key == "date":
            order_sql = "b.last_indexed DESC, score ASC, c.chapter_order ASC"
        else:
            order_sql = "score ASC, b.title COLLATE NOCASE ASC, c.chapter_order ASC"

        # Vérifier la présence de la colonne book_description (compatibilité schémas v1/v2)
        conn = self.db.connection
        fts_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(chapters_fts);").fetchall()}
        if "book_description" in fts_cols:
            bm25_expr = "bm25(chapters_fts, 0.0, 0.0, 2.5, 1.8, 1.4, 1.8, 1.0)"
        else:
            bm25_expr = "bm25(chapters_fts, 0.0, 0.0, 2.0, 1.5, 1.8, 1.0)"

        try:
            count_row = conn.execute(
                f"""
                SELECT COUNT(*) AS total_results, COUNT(DISTINCT c.book_id) AS total_books
                FROM chapters_fts
                JOIN chapters c ON c.id = chapters_fts.chapter_id
                JOIN books b ON b.id = c.book_id
                WHERE {where_sql};
                """,
                params,
            ).fetchone()
            total_results = int(count_row["total_results"])
            total_books = int(count_row["total_books"])

            if query.group_by_book:
                rows = conn.execute(
                    f"""
                    WITH matched AS (
                        SELECT
                            c.id AS chapter_id,
                            c.book_id,
                            c.chapter_order,
                            c.chapter_title,
                            c.source_href,
                            c.extracted_text,
                            b.title,
                            b.authors,
                            b.language,
                            b.description,
                            b.status AS book_status,
                            b.last_indexed,
                            {bm25_expr} AS score
                        FROM chapters_fts
                        JOIN chapters c ON c.id = chapters_fts.chapter_id
                        JOIN books b ON b.id = c.book_id
                        WHERE {where_sql}
                    ),
                    ranked AS (
                        SELECT
                            m.*,
                            COUNT(*) OVER (PARTITION BY m.book_id) AS chapters_matched_in_book,
                            ROW_NUMBER() OVER (PARTITION BY m.book_id ORDER BY m.score ASC, m.chapter_order ASC) AS rn
                        FROM matched m
                    )
                    SELECT r.*,
                           (SELECT file_path FROM locations l WHERE l.book_id = r.book_id
                            ORDER BY l.status = 'available' DESC, l.last_seen DESC LIMIT 1) AS file_path,
                           (SELECT volume_id FROM locations l WHERE l.book_id = r.book_id
                            ORDER BY l.status = 'available' DESC, l.last_seen DESC LIMIT 1) AS volume_id
                    FROM ranked r
                    WHERE r.rn = 1
                    ORDER BY {'r.title COLLATE NOCASE ASC, r.score ASC' if sort_key == 'title' else ('r.last_indexed DESC, r.score ASC' if sort_key == 'date' else 'r.score ASC, r.title COLLATE NOCASE ASC')}
                    LIMIT ? OFFSET ?;
                    """,
                    params + [page_size, offset],
                ).fetchall()
                total_display = total_books
            else:
                order_cte = order_sql.replace("b.title", "m.title").replace("b.last_indexed", "m.last_indexed").replace("c.chapter_order", "m.chapter_order")
                rows = conn.execute(
                    f"""
                    WITH matched AS (
                        SELECT
                            c.id AS chapter_id,
                            c.book_id,
                            c.chapter_order,
                            c.chapter_title,
                            c.source_href,
                            c.extracted_text,
                            b.title,
                            b.authors,
                            b.language,
                            b.description,
                            b.status AS book_status,
                            b.last_indexed,
                            {bm25_expr} AS score
                        FROM chapters_fts
                        JOIN chapters c ON c.id = chapters_fts.chapter_id
                        JOIN books b ON b.id = c.book_id
                        WHERE {where_sql}
                    )
                    SELECT
                        m.*,
                        COUNT(*) OVER (PARTITION BY m.book_id) AS chapters_matched_in_book,
                        (SELECT file_path FROM locations l WHERE l.book_id = m.book_id
                         ORDER BY l.status = 'available' DESC, l.last_seen DESC LIMIT 1) AS file_path,
                        (SELECT volume_id FROM locations l WHERE l.book_id = m.book_id
                         ORDER BY l.status = 'available' DESC, l.last_seen DESC LIMIT 1) AS volume_id
                    FROM matched m
                    ORDER BY {order_cte}
                    LIMIT ? OFFSET ?;
                    """,
                    params + [page_size, offset],
                ).fetchall()
                total_display = total_results
        except Exception as exc:
            elapsed = (time.perf_counter() - start_time) * 1000.0
            return SearchResponse(
                hits=[],
                total_results=0,
                total_books=0,
                page=page,
                page_size=page_size,
                fts_expression=fts_expr,
                elapsed_ms=round(elapsed, 2),
                warnings=[f"Erreur de requête FTS5 : {exc}"],
                search_engine="fts5",
            )

        hits: List[SearchHit] = []
        for row in rows:
            snippet_html, plain_excerpt, occ_count = build_highlighted_snippet(
                row["extracted_text"],
                highlight_terms,
                max_length=260,
            )
            score_val = float(row["score"] or 0.0)
            hits.append(
                SearchHit(
                    book_id=int(row["book_id"]),
                    chapter_id=int(row["chapter_id"]),
                    chapter_order=int(row["chapter_order"]),
                    title=str(row["title"]),
                    authors=str(row["authors"] or ""),
                    language=str(row["language"] or ""),
                    chapter_title=str(row["chapter_title"]),
                    source_href=str(row["source_href"]),
                    snippet_html=snippet_html,
                    plain_excerpt=plain_excerpt,
                    occurrence_count=occ_count,
                    rank=score_val,
                    file_path=str(row["file_path"] or ""),
                    volume_id=str(row["volume_id"] or ""),
                    book_status=str(row["book_status"] or "indexed"),
                    description=str(row["description"] or "") if "description" in row.keys() else "",
                    origin="fts5",
                    fts_score=round(-score_val, 4),
                    chapters_matched_in_book=int(row["chapters_matched_in_book"] or 1)
                    if "chapters_matched_in_book" in row.keys()
                    else 1,
                )
            )

        if sort_key == "occurrences":
            hits.sort(key=lambda h: (-h.occurrence_count, h.rank, h.title.lower()))

        elapsed = (time.perf_counter() - start_time) * 1000.0
        return SearchResponse(
            hits=hits,
            total_results=total_display,
            total_books=total_books,
            page=page,
            page_size=page_size,
            fts_expression=fts_expr,
            elapsed_ms=round(elapsed, 2),
            warnings=[],
            search_engine="fts5",
        )

    def search_in_book(self, book_id: int, raw_query: str, mode: str = "all") -> SearchResponse:
        return self.search(
            SearchQuery(
                raw_query=raw_query,
                mode=mode,
                book_id=book_id,
                page=1,
                page_size=100,
            )
        )
