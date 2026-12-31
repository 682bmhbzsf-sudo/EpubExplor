"""Recherche sémantique et hybride 100 % locale (sentence-transformers optionnel + index SQLite float32).

Principes de conception :
- Aucun envoi de texte vers un service externe.
- Aucun téléchargement automatique de modèle : `local_files_only=True` par défaut.
- La recherche classique FTS5 fonctionne intégralement si `sentence-transformers` est absent.
- Les embeddings float32 normalisés L2 sont stockés dans la table SQLite `chapter_embeddings`
  (indexation progressive par lots, reprise incrémentale et reconstruction complète).
- La recherche hybride combine FTS5 et proximité cosinus par Reciprocal Rank Fusion (RRF),
  en annotant chaque résultat avec son origine (`fts5`, `semantic`, `hybrid`) et ses scores.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import importlib.util
import math
import struct
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from .database import DatabaseManager
from .models import SearchHit, SearchQuery, SearchResponse
from .search_engine import SearchEngine

DEFAULT_SEMANTIC_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class SemanticSearchUnavailableError(RuntimeError):
    """Levée lorsqu'une recherche sémantique est demandée sans moteur local prêt."""


@dataclass
class SemanticResult:
    book_id: int
    chapter_id: int
    score: float
    excerpt: str


def _pack_vector(vec: Sequence[float]) -> Tuple[bytes, int]:
    """Normalise L2 et sérialise un vecteur float32 en BLOB compact little-endian."""
    norm = math.sqrt(sum(float(x) * float(x) for x in vec))
    if norm <= 0.0:
        norm = 1.0
    normalized = [float(x) / norm for x in vec]
    return struct.pack(f"<{len(normalized)}f", *normalized), len(normalized)


def _unpack_vector(blob: bytes, dimension: int) -> Tuple[float, ...]:
    if dimension <= 0 or len(blob) != dimension * 4:
        return ()
    return struct.unpack(f"<{dimension}f", blob)


def _dot_product(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _content_hash(title: str, chapter_title: str, text: str) -> str:
    h = hashlib.sha256()
    h.update(f"{title}\n{chapter_title}\n{text}".encode("utf-8", errors="ignore"))
    return h.hexdigest()[:32]


def _make_excerpt(text: str, max_len: int = 240) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[:max_len].rstrip() + "…"


class EmbeddingProvider(ABC):
    """Fournisseur d'embeddings locaux (modèle réel sentence-transformers ou adaptateur de test)."""

    model_name: str = DEFAULT_SEMANTIC_MODEL

    @abstractmethod
    def encode(self, texts: Sequence[str]) -> List[List[float]]:
        """Retourne un vecteur float par texte fourni."""


class SemanticSearchBackend(ABC):
    """Contrat commun pour un moteur sémantique local."""

    @abstractmethod
    def is_available(self) -> bool:
        """Indique si un modèle local et ses dépendances sont prêts."""

    @abstractmethod
    def status_description(self) -> str:
        """Explique l'état courant du module sémantique à l'utilisateur."""

    @abstractmethod
    def index_chapter(self, book_id: int, chapter_id: int, text: str) -> None:
        """Calcule et stocke l'embedding local d'un chapitre."""

    @abstractmethod
    def search(self, query: str, top_k: int = 20, book_id: Optional[int] = None) -> List[SemanticResult]:
        """Recherche par proximité sémantique locale."""


class DisabledSemanticSearchBackend(SemanticSearchBackend):
    """Fallback honnête utilisé lorsqu'aucun modèle local ni bibliothèque optionnelle n'est installé."""

    def __init__(self, model_name: str = DEFAULT_SEMANTIC_MODEL, reason: str = "") -> None:
        self.model_name = model_name
        self._reason = reason or (
            "Module sémantique local prêt mais non activé : installez les dépendances optionnelles "
            "(requirements-semantic.txt : sentence-transformers) et fournissez un modèle multilingue "
            "en local (aucun téléchargement automatique)."
        )

    def is_available(self) -> bool:
        return False

    def status_description(self) -> str:
        return self._reason

    def index_chapter(self, book_id: int, chapter_id: int, text: str) -> None:
        raise SemanticSearchUnavailableError(self._reason)

    def search(self, query: str, top_k: int = 20, book_id: Optional[int] = None) -> List[SemanticResult]:
        raise SemanticSearchUnavailableError(self._reason)


class SentenceTransformersProvider(EmbeddingProvider):
    """Charge paresseusement un modèle multilingue local via sentence-transformers (local_files_only par défaut)."""

    def __init__(
        self,
        model_name: str = DEFAULT_SEMANTIC_MODEL,
        local_files_only: bool = True,
    ) -> None:
        self.model_name = model_name
        self.local_files_only = local_files_only
        self._model = None

    def _load(self):
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
        except ImportError as exc:
            raise SemanticSearchUnavailableError(
                "Le paquet optionnel 'sentence-transformers' n'est pas installé."
            ) from exc
        try:
            self._model = SentenceTransformer(
                self.model_name,
                local_files_only=self.local_files_only,
            )
        except Exception as exc:
            raise SemanticSearchUnavailableError(
                f"Impossible de charger le modèle local '{self.model_name}' "
                f"(local_files_only={self.local_files_only}) : {exc}"
            ) from exc
        return self._model

    def encode(self, texts: Sequence[str]) -> List[List[float]]:
        model = self._load()
        vecs = model.encode(list(texts), normalize_embeddings=True, show_progress_bar=False)
        return [list(map(float, v)) for v in vecs]


class LocalSemanticSearchBackend(SemanticSearchBackend):
    """Index vectoriel SQLite local (BLOB float32 normalisé L2) + recherche cosinus."""

    def __init__(
        self,
        db: DatabaseManager,
        provider: EmbeddingProvider,
        model_name: Optional[str] = None,
        max_chars: int = 2400,
    ) -> None:
        self.db = db
        self.provider = provider
        self.model_name = model_name or getattr(provider, "model_name", DEFAULT_SEMANTIC_MODEL)
        self.max_chars = max(256, int(max_chars))

    def is_available(self) -> bool:
        return True

    def status_description(self) -> str:
        stats = self.db.get_semantic_index_stats(self.model_name)
        return (
            f"Moteur sémantique local actif ({self.model_name}) : "
            f"{stats['indexed_chapters']}/{stats['total_chapters']} chapitre(s) vectorisé(s)."
        )

    def _prepare_text(self, book_title: str, chapter_title: str, text: str) -> str:
        combined = " — ".join(p for p in (book_title.strip(), chapter_title.strip()) if p)
        body = (text or "")[: self.max_chars].strip()
        return f"{combined}\n{body}".strip()

    def index_chapter(self, book_id: int, chapter_id: int, text: str) -> None:
        row = self.db.get_chapter(chapter_id)
        chapter_title = str(row["chapter_title"]) if row else ""
        book = self.db.get_book_by_id(book_id)
        book_title = str(book["title"]) if book else ""
        prepared = self._prepare_text(book_title, chapter_title, text)
        vec = self.provider.encode([prepared])[0]
        blob, dim = _pack_vector(vec)
        sha = _content_hash(book_title, chapter_title, text)
        self.db.upsert_chapter_embeddings(
            [(chapter_id, book_id, self.model_name, dim, blob, sha, _make_excerpt(text))]
        )

    def index_pending_batch(
        self,
        batch_size: int = 16,
        max_chapters: Optional[int] = None,
        book_id: Optional[int] = None,
    ) -> Dict[str, int]:
        """Indexe progressivement les chapitres sans embedding pour ce modèle."""
        effective_batch = max(1, min(128, int(batch_size)))
        indexed = 0
        while True:
            take = effective_batch
            if max_chapters is not None:
                remaining = max_chapters - indexed
                if remaining <= 0:
                    break
                take = min(take, remaining)
            rows = self.db.get_chapters_pending_embeddings(
                self.model_name,
                limit=take,
                book_id=book_id,
            )
            if not rows:
                break
            texts = [
                self._prepare_text(str(r["book_title"]), str(r["chapter_title"]), str(r["extracted_text"]))
                for r in rows
            ]
            vectors = self.provider.encode(texts)
            entries: List[Tuple[int, int, str, int, bytes, str, str]] = []
            for r, vec in zip(rows, vectors):
                blob, dim = _pack_vector(vec)
                sha = _content_hash(
                    str(r["book_title"]),
                    str(r["chapter_title"]),
                    str(r["extracted_text"]),
                )
                entries.append(
                    (
                        int(r["chapter_id"]),
                        int(r["book_id"]),
                        self.model_name,
                        dim,
                        blob,
                        sha,
                        _make_excerpt(str(r["extracted_text"])),
                    )
                )
            indexed += self.db.upsert_chapter_embeddings(entries)
        stats = self.db.get_semantic_index_stats(self.model_name)
        return {
            "indexed_now": indexed,
            "indexed_chapters": stats["indexed_chapters"],
            "total_chapters": stats["total_chapters"],
            "pending_chapters": stats["pending_chapters"],
        }

    def rebuild_index(self, batch_size: int = 16) -> Dict[str, int]:
        """Reconstruit intégralement l'index vectoriel local du modèle courant."""
        removed = self.db.clear_chapter_embeddings(self.model_name)
        res = self.index_pending_batch(batch_size=batch_size)
        res["cleared_previous"] = removed
        return res

    def search(
        self,
        query: str,
        top_k: int = 20,
        book_id: Optional[int] = None,
    ) -> List[SemanticResult]:
        q_clean = (query or "").strip()
        if not q_clean:
            return []
        q_vec_raw = self.provider.encode([q_clean])[0]
        q_blob, q_dim = _pack_vector(q_vec_raw)
        q_vec = _unpack_vector(q_blob, q_dim)

        params: List[object] = [self.model_name]
        book_clause = ""
        if book_id is not None:
            book_clause = "AND e.book_id = ?"
            params.append(int(book_id))

        # Parcours en streaming par curseur pour limiter l'empreinte mémoire
        scored: List[SemanticResult] = []
        cursor = self.db.connection.execute(
            f"""
            SELECT e.book_id, e.chapter_id, e.dimension, e.embedding, e.excerpt
            FROM chapter_embeddings e
            WHERE e.model_name = ? {book_clause};
            """,
            params,
        )
        for row in cursor:
            dim = int(row["dimension"])
            if dim != q_dim:
                continue
            vec = _unpack_vector(bytes(row["embedding"]), dim)
            if not vec:
                continue
            sim = _dot_product(q_vec, vec)
            scored.append(
                SemanticResult(
                    book_id=int(row["book_id"]),
                    chapter_id=int(row["chapter_id"]),
                    score=float(sim),
                    excerpt=str(row["excerpt"] or ""),
                )
            )
        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[: max(1, int(top_k))]


def inspect_semantic_environment(
    db: Optional[DatabaseManager] = None,
    model_name: str = DEFAULT_SEMANTIC_MODEL,
) -> Dict[str, object]:
    """Rapport honnête sur la disponibilité locale de sentence-transformers et de l'index vectoriel."""
    has_st = importlib.util.find_spec("sentence_transformers") is not None
    has_np = importlib.util.find_spec("numpy") is not None
    stats = db.get_semantic_index_stats(model_name) if db is not None else {
        "total_chapters": 0,
        "indexed_chapters": 0,
        "pending_chapters": 0,
        "models": [],
    }
    if has_st:
        desc = (
            f"Bibliothèque sentence-transformers détectée. Modèle configuré : {model_name} "
            f"(mode strictement local, aucun téléchargement automatique). "
            f"{stats['indexed_chapters']}/{stats['total_chapters']} chapitre(s) vectorisé(s)."
        )
    else:
        desc = (
            "Dépendance optionnelle sentence-transformers non installée. "
            "La recherche plein texte FTS5 reste pleinement opérationnelle. "
            "Pour activer la recherche sémantique locale sur Debian 13, installez "
            "requirements-semantic.txt et placez un modèle multilingue en local "
            "(aucun téléchargement automatique)."
        )
    return {
        "available": has_st,
        "has_sentence_transformers": has_st,
        "has_numpy": has_np,
        "model_name": model_name,
        "local_only_default": True,
        "description": desc,
        "index_stats": stats,
        "recommended_models": [
            {
                "id": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
                "dimension": 384,
                "size_approx": "~470 Mo",
                "note": "Recommandé pour Debian 13 CPU (français + multilingue).",
            },
            {
                "id": "intfloat/multilingual-e5-small",
                "dimension": 384,
                "size_approx": "~470 Mo",
                "note": "Alternative compacte performante en recherche sémantique.",
            },
        ],
    }


def create_default_semantic_backend(
    db: DatabaseManager,
    model_name: str = DEFAULT_SEMANTIC_MODEL,
    local_files_only: bool = True,
    max_chars: int = 2400,
) -> SemanticSearchBackend:
    """Crée un backend local réel si sentence-transformers est installé, sinon DisabledSemanticSearchBackend."""
    info = inspect_semantic_environment(db=db, model_name=model_name)
    if not info["has_sentence_transformers"]:
        return DisabledSemanticSearchBackend(model_name=model_name, reason=str(info["description"]))
    provider = SentenceTransformersProvider(model_name=model_name, local_files_only=local_files_only)
    return LocalSemanticSearchBackend(db=db, provider=provider, model_name=model_name, max_chars=max_chars)


class HybridSearchEngine:
    """Combine FTS5 et proximité sémantique locale via Reciprocal Rank Fusion (RRF)."""

    def __init__(
        self,
        db: DatabaseManager,
        fts_engine: Optional[SearchEngine] = None,
        semantic_backend: Optional[SemanticSearchBackend] = None,
        rrf_k: int = 60,
    ) -> None:
        self.db = db
        self.fts = fts_engine or SearchEngine(db)
        self.semantic = semantic_backend or DisabledSemanticSearchBackend()
        self.rrf_k = max(1, int(rrf_k))

    def _hydrate_semantic_hit(self, res: SemanticResult) -> Optional[SearchHit]:
        row = self.db.connection.execute(
            """
            SELECT c.id AS chapter_id, c.book_id, c.chapter_order, c.chapter_title, c.source_href,
                   b.title, b.authors, b.language, b.description, b.status AS book_status,
                   (SELECT file_path FROM locations l WHERE l.book_id = b.id
                    ORDER BY l.status = 'available' DESC, l.last_seen DESC LIMIT 1) AS file_path,
                   (SELECT volume_id FROM locations l WHERE l.book_id = b.id
                    ORDER BY l.status = 'available' DESC, l.last_seen DESC LIMIT 1) AS volume_id
            FROM chapters c
            JOIN books b ON b.id = c.book_id
            WHERE c.id = ?;
            """,
            (res.chapter_id,),
        ).fetchone()
        if row is None:
            return None
        excerpt = res.excerpt or ""
        return SearchHit(
            book_id=int(row["book_id"]),
            chapter_id=int(row["chapter_id"]),
            chapter_order=int(row["chapter_order"]),
            title=str(row["title"]),
            authors=str(row["authors"] or ""),
            language=str(row["language"] or ""),
            chapter_title=str(row["chapter_title"]),
            source_href=str(row["source_href"]),
            snippet_html=html_lib.escape(excerpt),
            plain_excerpt=excerpt,
            occurrence_count=0,
            rank=-float(res.score),
            file_path=str(row["file_path"] or ""),
            volume_id=str(row["volume_id"] or ""),
            book_status=str(row["book_status"] or "indexed"),
            description=str(row["description"] or ""),
            origin="semantic",
            fts_score=None,
            semantic_score=round(float(res.score), 4),
            hybrid_score=None,
        )

    def _matches_filters(self, hit: SearchHit, query: SearchQuery) -> bool:
        if query.book_id is not None and hit.book_id != int(query.book_id):
            return False
        if query.author_filter.strip() and query.author_filter.strip().lower() not in hit.authors.lower():
            return False
        if query.title_filter.strip():
            needle = query.title_filter.strip().lower()
            if needle not in hit.title.lower() and needle not in hit.description.lower():
                return False
        if query.language_filter.strip() and hit.language.lower() != query.language_filter.strip().lower():
            return False
        if query.volume_filter.strip() and hit.volume_id != query.volume_filter.strip():
            return False
        return True

    def search_semantic_only(self, query: SearchQuery) -> SearchResponse:
        start = time.perf_counter()
        if not self.semantic.is_available():
            return SearchResponse(
                hits=[],
                total_results=0,
                total_books=0,
                page=max(1, int(query.page)),
                page_size=max(1, min(100, int(query.page_size))),
                fts_expression="",
                elapsed_ms=round((time.perf_counter() - start) * 1000.0, 2),
                warnings=[self.semantic.status_description()],
                search_engine="semantic",
                semantic_available=False,
                semantic_model=getattr(self.semantic, "model_name", DEFAULT_SEMANTIC_MODEL),
            )
        try:
            raw_results = self.semantic.search(query.raw_query, top_k=100, book_id=query.book_id)
        except Exception as exc:
            return SearchResponse(
                hits=[],
                total_results=0,
                total_books=0,
                page=max(1, int(query.page)),
                page_size=max(1, min(100, int(query.page_size))),
                fts_expression="",
                elapsed_ms=round((time.perf_counter() - start) * 1000.0, 2),
                warnings=[str(exc)],
                search_engine="semantic",
                semantic_available=False,
                semantic_model=getattr(self.semantic, "model_name", DEFAULT_SEMANTIC_MODEL),
            )

        hydrated: List[SearchHit] = []
        for r in raw_results:
            hit = self._hydrate_semantic_hit(r)
            if hit is not None and self._matches_filters(hit, query):
                hydrated.append(hit)
        page = max(1, int(query.page))
        page_size = max(1, min(100, int(query.page_size)))
        start_idx = (page - 1) * page_size
        page_hits = hydrated[start_idx : start_idx + page_size]
        return SearchResponse(
            hits=page_hits,
            total_results=len(hydrated),
            total_books=len({h.book_id for h in hydrated}),
            page=page,
            page_size=page_size,
            fts_expression="",
            elapsed_ms=round((time.perf_counter() - start) * 1000.0, 2),
            warnings=[],
            search_engine="semantic",
            semantic_available=True,
            semantic_model=getattr(self.semantic, "model_name", DEFAULT_SEMANTIC_MODEL),
        )

    def search_hybrid(self, query: SearchQuery) -> SearchResponse:
        start = time.perf_counter()
        page = max(1, int(query.page))
        page_size = max(1, min(100, int(query.page_size)))
        pool_size = max(50, page * page_size * 2)

        fts_query = SearchQuery(
            raw_query=query.raw_query,
            mode=query.mode if query.mode in {"all", "exact", "any", "boolean"} else "all",
            book_id=query.book_id,
            author_filter=query.author_filter,
            title_filter=query.title_filter,
            language_filter=query.language_filter,
            volume_filter=query.volume_filter,
            status_filter=query.status_filter,
            sort_by="relevance",
            group_by_book=False,
            page=1,
            page_size=min(100, pool_size),
        )
        fts_res = self.fts.search(fts_query)
        warnings = list(fts_res.warnings)

        if not self.semantic.is_available():
            warnings.append(self.semantic.status_description() + " Résultats affichés via FTS5 uniquement.")
            fts_res.warnings = warnings
            fts_res.search_engine = "fts5"
            fts_res.semantic_available = False
            fts_res.semantic_model = getattr(self.semantic, "model_name", DEFAULT_SEMANTIC_MODEL)
            return fts_res

        try:
            sem_results = self.semantic.search(query.raw_query, top_k=min(100, pool_size), book_id=query.book_id)
        except Exception as exc:
            warnings.append(f"Recherche sémantique indisponible ({exc}). Résultats affichés via FTS5 uniquement.")
            fts_res.warnings = warnings
            fts_res.search_engine = "fts5"
            fts_res.semantic_available = False
            fts_res.semantic_model = getattr(self.semantic, "model_name", DEFAULT_SEMANTIC_MODEL)
            return fts_res

        merged: Dict[int, SearchHit] = {}
        rrf_scores: Dict[int, float] = {}

        for rank_idx, hit in enumerate(fts_res.hits, start=1):
            merged[hit.chapter_id] = hit
            rrf_scores[hit.chapter_id] = rrf_scores.get(hit.chapter_id, 0.0) + 1.0 / (self.rrf_k + rank_idx)

        for rank_idx, sem in enumerate(sem_results, start=1):
            cid = sem.chapter_id
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (self.rrf_k + rank_idx)
            if cid in merged:
                merged[cid].origin = "hybrid"
                merged[cid].semantic_score = round(float(sem.score), 4)
            else:
                hydrated = self._hydrate_semantic_hit(sem)
                if hydrated is not None and self._matches_filters(hydrated, query):
                    merged[cid] = hydrated
                else:
                    rrf_scores.pop(cid, None)

        combined_hits = list(merged.values())
        for hit in combined_hits:
            hit.hybrid_score = round(rrf_scores.get(hit.chapter_id, 0.0), 6)

        combined_hits.sort(
            key=lambda h: (-(h.hybrid_score or 0.0), -(h.semantic_score or 0.0), h.title.lower(), h.chapter_order)
        )

        if query.group_by_book:
            seen_books = set()
            deduped: List[SearchHit] = []
            counts: Dict[int, int] = {}
            for h in combined_hits:
                counts[h.book_id] = counts.get(h.book_id, 0) + 1
            for h in combined_hits:
                if h.book_id in seen_books:
                    continue
                seen_books.add(h.book_id)
                h.chapters_matched_in_book = counts[h.book_id]
                deduped.append(h)
            combined_hits = deduped

        total_results = len(combined_hits)
        total_books = len({h.book_id for h in combined_hits})
        start_idx = (page - 1) * page_size
        page_hits = combined_hits[start_idx : start_idx + page_size]

        return SearchResponse(
            hits=page_hits,
            total_results=total_results,
            total_books=total_books,
            page=page,
            page_size=page_size,
            fts_expression=fts_res.fts_expression,
            elapsed_ms=round((time.perf_counter() - start) * 1000.0, 2),
            warnings=warnings,
            search_engine="hybrid",
            semantic_available=True,
            semantic_model=getattr(self.semantic, "model_name", DEFAULT_SEMANTIC_MODEL),
        )
