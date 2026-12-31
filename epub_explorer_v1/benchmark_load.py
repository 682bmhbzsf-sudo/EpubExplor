#!/usr/bin/env python3
"""Script de test de charge réutilisable pour EPUB Explorer (100, 1 000, 10 000, 50 000 livres).

Mesure :
- temps d'insertion/indexation SQLite + FTS5 par lots,
- temps de recherche plein texte FTS5 (BM25 + fenêtres),
- temps de pagination bibliothèque,
- mémoire RSS maximale (via resource.getrusage sur Linux).

Utilisation :
    PYTHONPATH=. python3 benchmark_load.py --counts 100 1000 10000
    PYTHONPATH=. python3 benchmark_load.py --counts 50000 --with-real-scan 100
"""

from __future__ import annotations

import argparse
import gc
import resource
import shutil
import tempfile
import time
from pathlib import Path
from typing import List

from epub_explorer.database import DatabaseManager
from epub_explorer.indexer import LibraryIndexer
from epub_explorer.models import BookMetadata, ChapterData, ExtractedBook, SearchQuery
from epub_explorer.search_engine import SearchEngine
from sample_epubs_generator import build_epub_file

_TOPICS = (
    "nostalgie memoire enfance solitude amour passion liberte Paris ocean",
    "architecture pierre seche lumiere acoustique cour interieure",
    "courants marins salinite temperature profondeurs atlantique",
    "typographie alpine gravure papier encre edition numerique",
)


def _rss_mb() -> float:
    # Sur Linux ru_maxrss est exprimé en Kio
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def _benchmark_real_epub_scan(count: int) -> dict[str, object]:
    tmp = Path(tempfile.mkdtemp(prefix="epub_bench_real_"))
    try:
        lib_dir = tmp / "library"
        lib_dir.mkdir(parents=True, exist_ok=True)
        for i in range(count):
            topic = _TOPICS[i % len(_TOPICS)]
            build_epub_file(
                lib_dir / f"Rayon_{i % 10}" / f"livre_{i:05d}.epub",
                title=f"Ouvrage réel {i}",
                authors=[f"Auteur {i % 50}"],
                language="fr" if i % 3 else "en",
                publisher="Atelier Bench",
                publication_date="2025-01-01",
                isbn=f"97800000{i:05d}",
                chapters=[
                    ("Chapitre 1", f"<p>Le temps qui passe révèle {topic}. Livre numéro {i}.</p>"),
                    ("Chapitre 2", f"<p>Dans Paris, la liberté et la nostalgie se croisent.</p>"),
                ],
            )
        db = DatabaseManager(tmp / "real.db")
        try:
            indexer = LibraryIndexer(db, batch_size=50)
            t0 = time.perf_counter()
            summary = indexer.scan_and_index(lib_dir, volume_id="bench-real", batch_size=50)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            t1 = time.perf_counter()
            res = SearchEngine(db).search(SearchQuery(raw_query="nostalgie", page=1, page_size=20))
            search_ms = (time.perf_counter() - t1) * 1000.0
            return {
                "real_epubs": count,
                "discovered": summary.discovered_count,
                "indexed": summary.indexed_count,
                "errors": summary.error_count,
                "scan_and_index_ms": round(elapsed_ms, 1),
                "search_ms": round(search_ms, 2),
                "search_hits": res.total_results,
                "rss_mb": round(_rss_mb(), 1),
            }
        finally:
            db.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _benchmark_db_scale(count: int, batch_size: int = 250) -> dict[str, object]:
    tmp = Path(tempfile.mkdtemp(prefix=f"epub_bench_{count}_"))
    db_path = tmp / f"scale_{count}.db"
    db = DatabaseManager(db_path)
    try:
        t0 = time.perf_counter()
        conn = db.connection
        conn.execute("BEGIN IMMEDIATE;")
        try:
            for i in range(count):
                topic = _TOPICS[i % len(_TOPICS)]
                meta = BookMetadata(
                    title=f"Livre {i:06d} — Étude {i % 20}",
                    authors=f"Auteur {i % 400}",
                    publisher="Éditions Benchmark",
                    language="fr" if i % 4 else "en",
                    publication_date=f"20{10 + (i % 16):02d}-05-01",
                    description=f"Synthèse sur {topic} et indexation.",
                )
                ch_text = f"Le temps qui passe nourrit la {topic}. Volume {i} de la bibliothèque."
                extracted = ExtractedBook(
                    metadata=meta,
                    chapters=[ChapterData(1, "Chapitre unique", "c1.xhtml", ch_text, len(ch_text.split()))],
                    word_count=len(ch_text.split()),
                    chapter_count=1,
                )
                cur = conn.execute(
                    """
                    INSERT INTO books (
                        title, authors, publisher, language, publication_date, isbn, description,
                        file_size, sha256, word_count, chapter_count, last_indexed, status
                    ) VALUES (?, ?, ?, ?, ?, '', ?, 2048, ?, ?, 1, '2026-01-01T00:00:00+00:00', 'indexed');
                    """,
                    (
                        meta.title,
                        meta.authors,
                        meta.publisher,
                        meta.language,
                        meta.publication_date,
                        meta.description,
                        f"sha-{count}-{i:07d}",
                        extracted.word_count,
                    ),
                )
                book_id = int(cur.lastrowid)
                conn.execute(
                    """
                    INSERT INTO locations (book_id, file_path, volume_id, last_seen, file_size, file_mtime, status)
                    VALUES (?, ?, ?, '2026-01-01T00:00:00+00:00', 2048, 1.0, 'available');
                    """,
                    (book_id, f"/media/disk_{i % 3}/rayon_{i % 50}/livre_{i:06d}.epub", f"vol-{i % 3}"),
                )
                ch_cur = conn.execute(
                    """
                    INSERT INTO chapters (book_id, chapter_order, chapter_title, source_href, extracted_text, word_count)
                    VALUES (?, 1, 'Chapitre unique', 'c1.xhtml', ?, ?);
                    """,
                    (book_id, ch_text, extracted.word_count),
                )
                chapter_id = int(ch_cur.lastrowid)
                conn.execute(
                    """
                    INSERT INTO chapters_fts (
                        chapter_id, book_id, book_title, book_authors, book_description, chapter_title, extracted_text
                    ) VALUES (?, ?, ?, ?, ?, 'Chapitre unique', ?);
                    """,
                    (chapter_id, book_id, meta.title, meta.authors, meta.description, ch_text),
                )
                if (i + 1) % batch_size == 0:
                    conn.commit()
                    conn.execute("BEGIN IMMEDIATE;")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        insert_ms = (time.perf_counter() - t0) * 1000.0

        engine = SearchEngine(db)
        t_s1 = time.perf_counter()
        r_single = engine.search(SearchQuery(raw_query="nostalgie", mode="all", page=1, page_size=20))
        search_single_ms = (time.perf_counter() - t_s1) * 1000.0

        t_s2 = time.perf_counter()
        r_phrase = engine.search(SearchQuery(raw_query="le temps qui passe", mode="exact", page=1, page_size=20))
        search_phrase_ms = (time.perf_counter() - t_s2) * 1000.0

        t_s3 = time.perf_counter()
        r_bool = engine.search(SearchQuery(raw_query="amour AND solitude", mode="boolean", page=1, page_size=20))
        search_bool_ms = (time.perf_counter() - t_s3) * 1000.0

        target_page = min(50, max(1, count // 50))
        t_p = time.perf_counter()
        paged = db.list_books_paginated(page=target_page, page_size=50, sort_by="title")
        paginate_ms = (time.perf_counter() - t_p) * 1000.0

        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        except Exception:
            pass
        wal_path = Path(f"{db_path}-wal")
        db_bytes = (db_path.stat().st_size if db_path.exists() else 0) + (wal_path.stat().st_size if wal_path.exists() else 0)
        db_size_mb = db_bytes / (1024 * 1024)
        return {
            "books": count,
            "insert_ms": round(insert_ms, 1),
            "db_size_mb": round(db_size_mb, 2),
            "fts_single_ms": round(search_single_ms, 2),
            "fts_single_hits": r_single.total_results,
            "fts_phrase_ms": round(search_phrase_ms, 2),
            "fts_phrase_hits": r_phrase.total_results,
            "fts_bool_ms": round(search_bool_ms, 2),
            "fts_bool_hits": r_bool.total_results,
            "paginate_page": target_page,
            "paginate_ms": round(paginate_ms, 2),
            "paginate_total": paged["total"],
            "rss_mb": round(_rss_mb(), 1),
        }
    finally:
        db.close()
        shutil.rmtree(tmp, ignore_errors=True)
        gc.collect()


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark de charge EPUB Explorer (SQLite FTS5).")
    parser.add_argument(
        "--counts",
        type=int,
        nargs="+",
        default=[100, 1000, 10000],
        help="Tailles de bibliothèque à tester (ex: 100 1000 10000 50000).",
    )
    parser.add_argument(
        "--with-real-scan",
        type=int,
        default=100,
        help="Nombre de vrais fichiers EPUB ZIP à scanner et indexer (0 pour désactiver).",
    )
    args = parser.parse_args(argv)

    print("=== Benchmark réel EPUB (disque -> ZIP -> extraction -> SQLite FTS5) ===")
    if args.with_real_scan > 0:
        real = _benchmark_real_epub_scan(args.with_real_scan)
        print(
            f"real_epubs={real['real_epubs']} discovered={real['discovered']} indexed={real['indexed']} "
            f"errors={real['errors']} scan_and_index_ms={real['scan_and_index_ms']} "
            f"search_ms={real['search_ms']} hits={real['search_hits']} rss_mb={real['rss_mb']}"
        )

    print("=== Benchmark montée en charge SQLite FTS5 ===")
    for n in args.counts:
        row = _benchmark_db_scale(n)
        print(
            f"books={row['books']} insert_ms={row['insert_ms']} db_mb={row['db_size_mb']} "
            f"fts_single_ms={row['fts_single_ms']} ({row['fts_single_hits']} hits) "
            f"fts_phrase_ms={row['fts_phrase_ms']} ({row['fts_phrase_hits']} hits) "
            f"fts_bool_ms={row['fts_bool_ms']} ({row['fts_bool_hits']} hits) "
            f"paginate_p{row['paginate_page']}_ms={row['paginate_ms']} rss_mb={row['rss_mb']}"
        )
    print("Note sémantique : non mesurée ici (sentence-transformers/numpy optionnels et hors périmètre CPU FTS5).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
