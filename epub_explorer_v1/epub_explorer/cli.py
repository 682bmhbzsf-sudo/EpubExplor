"""Interface CLI JSON d'EPUB Explorer (automatisation, diagnostics et pont serveur)."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path
from typing import Any

from .database import DatabaseManager
from .indexer import LibraryIndexer
from .models import SearchQuery
from .reader_service import EpubReaderService
from .search_engine import SearchEngine, compile_fts_query
from .semantic_search import (
    DEFAULT_SEMANTIC_MODEL,
    HybridSearchEngine,
    LocalSemanticSearchBackend,
    create_default_semantic_backend,
    inspect_semantic_environment,
)
from .text_processor import find_chapter_occurrences
from .volume_scanner import VolumeScanner


def _to_jsonable(obj: Any) -> Any:
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return _to_jsonable(dataclasses.asdict(obj))
    if isinstance(obj, dict):
        return {k: _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(i) for i in obj]
    if isinstance(obj, set):
        return [_to_jsonable(i) for i in sorted(obj, key=str)]
    if isinstance(obj, Path):
        return str(obj)
    return obj


def _emit(payload: Any) -> None:
    sys.stdout.write(json.dumps(_to_jsonable(payload), ensure_ascii=False))
    sys.stdout.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="epub-explorer-cli")
    parser.add_argument("--db", required=False, default="", help="Chemin vers la base SQLite.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("volumes")
    sub.add_parser("stats")
    p_sem_status = sub.add_parser("semantic-status")
    p_sem_status.add_argument("--model", default=DEFAULT_SEMANTIC_MODEL)
    p_sem_idx = sub.add_parser("semantic-index")
    p_sem_idx.add_argument("--model", default=DEFAULT_SEMANTIC_MODEL)
    p_sem_idx.add_argument("--batch-size", type=int, default=16)
    p_sem_idx.add_argument("--max-chapters", type=int, default=None)
    p_sem_idx.add_argument("--allow-download", action="store_true")
    p_sem_reb = sub.add_parser("semantic-rebuild")
    p_sem_reb.add_argument("--model", default=DEFAULT_SEMANTIC_MODEL)
    p_sem_reb.add_argument("--batch-size", type=int, default=16)
    p_sem_reb.add_argument("--allow-download", action="store_true")

    sub.add_parser("integrity")
    sub.add_parser("rebuild-fts")
    sub.add_parser("scan-history")
    sub.add_parser("resumable-scans")
    p_qstatus = sub.add_parser("queue-status")
    p_qstatus.add_argument("--scan-id", type=int, default=None)
    p_scan_errors = sub.add_parser("scan-errors")
    p_scan_errors.add_argument("--scan-id", type=int, default=None)
    sub.add_parser("favorites")
    sub.add_parser("history")
    sub.add_parser("languages")
    sub.add_parser("library-facets")
    sub.add_parser("shelf-counts")

    p_scan = sub.add_parser("scan")
    p_scan.add_argument("--path", required=True)
    p_scan.add_argument("--volume-id", default="local")
    p_scan.add_argument("--exclude", action="append", default=[])
    p_scan.add_argument("--batch-size", type=int, default=25)
    p_scan.add_argument("--max-items", type=int, default=None)

    p_resume = sub.add_parser("resume-scan")
    p_resume.add_argument("--scan-id", type=int, required=True)
    p_resume.add_argument("--batch-size", type=int, default=25)

    p_index_file = sub.add_parser("index-file")
    p_index_file.add_argument("--path", required=True)
    p_index_file.add_argument("--volume-id", default="local")
    p_index_file.add_argument("--force", action="store_true")

    p_search = sub.add_parser("search")
    p_search.add_argument("--query", required=True)
    p_search.add_argument("--mode", default="all", choices=["all", "exact", "any", "boolean"])
    p_search.add_argument("--engine", default="fts5", choices=["fts5", "semantic", "hybrid"])
    p_search.add_argument("--model", default=DEFAULT_SEMANTIC_MODEL)
    p_search.add_argument("--book-id", type=int, default=None)
    p_search.add_argument("--author", default="")
    p_search.add_argument("--title", default="")
    p_search.add_argument("--language", default="")
    p_search.add_argument("--volume", default="")
    p_search.add_argument("--status", default="")
    p_search.add_argument("--sort", default="relevance", choices=["relevance", "title", "date", "occurrences"])
    p_search.add_argument("--group-by-book", action="store_true")
    p_search.add_argument("--page", type=int, default=1)
    p_search.add_argument("--page-size", type=int, default=20)

    p_books = sub.add_parser("books")
    p_books.add_argument("--title", default="")
    p_books.add_argument("--author", default="")
    p_books.add_argument("--language", default="")
    p_books.add_argument("--folder", default="")
    p_books.add_argument("--volume", default="")
    p_books.add_argument("--shelf", default="all")
    p_books.add_argument("--duplicates-only", action="store_true")
    p_books.add_argument("--sort", default="title")
    p_books.add_argument("--dir", default="asc")
    p_books.add_argument("--page", type=int, default=0)
    p_books.add_argument("--page-size", type=int, default=50)

    p_occ = sub.add_parser("occurrences")
    p_occ.add_argument("--chapter-id", type=int, required=True)
    p_occ.add_argument("--query", required=True)
    p_occ.add_argument("--mode", default="all", choices=["all", "exact", "any", "boolean"])
    p_occ.add_argument("--max", type=int, default=200)

    p_book = sub.add_parser("book")
    p_book.add_argument("--id", type=int, required=True)

    p_reindex = sub.add_parser("reindex-book")
    p_reindex.add_argument("--id", type=int, required=True)

    p_remove = sub.add_parser("remove-book")
    p_remove.add_argument("--id", type=int, required=True)

    p_read = sub.add_parser("read-chapter")
    p_read.add_argument("--book-id", type=int, required=True)
    p_read.add_argument("--chapter-id", type=int, default=0)
    p_read.add_argument("--font-size", type=int, default=17)
    p_read.add_argument("--theme", default="paper")
    p_read.add_argument("--highlight", default="")
    p_read.add_argument("--layout-mode", default="auto", choices=["auto", "original", "reflowable"])

    p_add_fav = sub.add_parser("add-favorite")
    p_add_fav.add_argument("--book-id", type=int, required=True)
    p_add_fav.add_argument("--chapter-id", type=int, default=0)
    p_add_fav.add_argument("--passage", required=True)

    p_del_fav = sub.add_parser("remove-favorite")
    p_del_fav.add_argument("--id", type=int, required=True)

    p_pos = sub.add_parser("save-position")
    p_pos.add_argument("--book-id", type=int, required=True)
    p_pos.add_argument("--chapter-id", type=int, required=True)
    p_pos.add_argument("--position", type=float, required=True)

    p_fin = sub.add_parser("set-finished")
    p_fin.add_argument("--book-id", type=int, required=True)
    p_fin.add_argument("--finished", type=int, choices=[0, 1], required=True)

    p_backup = sub.add_parser("backup")
    p_backup.add_argument("--dest", required=True)

    p_restore = sub.add_parser("restore")
    p_restore.add_argument("--source", required=True)

    args = parser.parse_args(argv)

    if args.cmd == "volumes":
        _emit({"volumes": VolumeScanner().detect_volumes()})
        return 0

    if args.cmd == "semantic-status" and not args.db:
        _emit(inspect_semantic_environment(db=None, model_name=args.model))
        return 0

    if not args.db:
        _emit({"error": "Argument --db requis pour cette commande."})
        return 2

    db = DatabaseManager(args.db)
    try:
        if args.cmd == "stats":
            _emit(db.get_stats())
        elif args.cmd == "semantic-status":
            _emit(inspect_semantic_environment(db=db, model_name=args.model))
        elif args.cmd == "semantic-index":
            backend = create_default_semantic_backend(
                db,
                model_name=args.model,
                local_files_only=not args.allow_download,
            )
            if not isinstance(backend, LocalSemanticSearchBackend):
                _emit({"ok": False, "error": backend.status_description()})
                return 0
            try:
                res = backend.index_pending_batch(
                    batch_size=args.batch_size,
                    max_chapters=args.max_chapters,
                )
                _emit({"ok": True, **res})
            except Exception as exc:
                _emit({"ok": False, "error": str(exc)})
        elif args.cmd == "semantic-rebuild":
            backend = create_default_semantic_backend(
                db,
                model_name=args.model,
                local_files_only=not args.allow_download,
            )
            if not isinstance(backend, LocalSemanticSearchBackend):
                _emit({"ok": False, "error": backend.status_description()})
                return 0
            try:
                res = backend.rebuild_index(batch_size=args.batch_size)
                _emit({"ok": True, **res})
            except Exception as exc:
                _emit({"ok": False, "error": str(exc)})
        elif args.cmd == "integrity":
            ok, msg = db.check_integrity()
            _emit({"ok": ok, "result": msg})
        elif args.cmd == "rebuild-fts":
            count = db.rebuild_fts_index()
            _emit({"reindexed_chapters": count})
        elif args.cmd == "scan-history":
            _emit({"history": db.list_scan_history()})
        elif args.cmd == "resumable-scans":
            _emit({"scans": db.list_resumable_scans()})
        elif args.cmd == "queue-status":
            _emit({"queue": db.get_scan_queue_summary(scan_id=args.scan_id)})
        elif args.cmd == "scan-errors":
            _emit({"errors": db.list_scan_errors(scan_history_id=args.scan_id)})
        elif args.cmd == "languages":
            _emit({"languages": db.list_languages()})
        elif args.cmd == "library-facets":
            _emit(
                {
                    "languages": db.list_languages(),
                    "volumes": db.list_indexed_volumes(),
                    "folders": db.list_indexed_folders(),
                }
            )
        elif args.cmd == "shelf-counts":
            _emit({"shelves": db.get_library_shelf_counts()})
        elif args.cmd == "scan":
            indexer = LibraryIndexer(db, excluded_paths=args.exclude, batch_size=args.batch_size)
            summary = indexer.scan_and_index(
                args.path,
                volume_id=args.volume_id,
                batch_size=args.batch_size,
                max_items=args.max_items,
            )
            _emit(summary)
        elif args.cmd == "resume-scan":
            indexer = LibraryIndexer(db, batch_size=args.batch_size)
            summary = indexer.resume_scan(args.scan_id, batch_size=args.batch_size)
            _emit(summary)
        elif args.cmd == "index-file":
            indexer = LibraryIndexer(db)
            outcome = indexer.index_single_file(args.path, volume_id=args.volume_id, force_reindex=args.force)
            _emit({"outcome": outcome, "path": args.path})
        elif args.cmd == "search":
            sq = SearchQuery(
                raw_query=args.query,
                mode=args.mode,
                book_id=args.book_id,
                author_filter=args.author,
                title_filter=args.title,
                language_filter=args.language,
                volume_filter=args.volume,
                status_filter=args.status,
                sort_by=args.sort,
                group_by_book=args.group_by_book,
                page=args.page,
                page_size=args.page_size,
            )
            if args.engine == "fts5":
                res = SearchEngine(db).search(sq)
            else:
                sem_backend = create_default_semantic_backend(db, model_name=args.model, local_files_only=True)
                hybrid = HybridSearchEngine(db, fts_engine=SearchEngine(db), semantic_backend=sem_backend)
                res = hybrid.search_semantic_only(sq) if args.engine == "semantic" else hybrid.search_hybrid(sq)
            _emit(res)
        elif args.cmd == "books":
            if args.page and args.page > 0:
                _emit(
                    db.list_books_paginated(
                        title_filter=args.title,
                        author_filter=args.author,
                        language_filter=args.language,
                        folder_filter=args.folder,
                        volume_filter=args.volume,
                        shelf=args.shelf,
                        duplicates_only=bool(args.duplicates_only),
                        sort_by=args.sort,
                        sort_dir=args.dir,
                        page=args.page,
                        page_size=args.page_size,
                    )
                )
            else:
                _emit(
                    {
                        "books": db.list_books(
                            title_filter=args.title,
                            author_filter=args.author,
                            language_filter=args.language,
                            folder_filter=args.folder,
                            volume_filter=args.volume,
                            shelf=args.shelf,
                            duplicates_only=bool(args.duplicates_only),
                            sort_by=args.sort,
                            sort_dir=args.dir,
                        )
                    }
                )
        elif args.cmd == "occurrences":
            ch = db.get_chapter(args.chapter_id)
            if not ch:
                _emit({"error": "Chapitre introuvable."})
                return 1
            _fts_expr, terms = compile_fts_query(args.query, args.mode)
            items = find_chapter_occurrences(
                str(ch.get("extracted_text") or ""),
                terms,
                max_length=260,
                max_occurrences=args.max,
            )
            _emit(
                {
                    "chapter_id": int(ch["id"]),
                    "book_id": int(ch["book_id"]),
                    "query": args.query,
                    "total": int(items[0]["total"]) if items else 0,
                    "returned": len(items),
                    "occurrences": items,
                }
            )
        elif args.cmd == "book":
            book = db.get_book_by_id(args.id)
            if not book:
                _emit({"error": "Livre introuvable."})
                return 1
            book["reading_position"] = db.get_reading_position(args.id)
            _emit({"book": book})
        elif args.cmd == "reindex-book":
            outcome = LibraryIndexer(db).reindex_book(args.id)
            _emit({"outcome": outcome})
        elif args.cmd == "remove-book":
            db.remove_book(args.id)
            _emit({"ok": True})
        elif args.cmd == "read-chapter":
            book = db.get_book_by_id(args.book_id)
            if not book:
                _emit({"error": "Livre introuvable."})
                return 1
            chapters = book["chapters"]
            if not chapters:
                _emit({"error": "Aucun chapitre indexé pour ce livre."})
                return 1
            target_ch = None
            if args.chapter_id:
                target_ch = next((c for c in chapters if c["id"] == args.chapter_id), None)
            if target_ch is None:
                saved = db.get_reading_position(args.book_id)
                if saved and saved.get("chapter_id"):
                    target_ch = next((c for c in chapters if c["id"] == saved["chapter_id"]), None)
            if target_ch is None:
                target_ch = chapters[0]

            full_ch = db.get_chapter(int(target_ch["id"]))
            locations = book.get("locations") or []
            available_loc = next((l for l in locations if Path(l["file_path"]).exists()), None)
            rendered = None
            speech_text = ""
            page_list_mapped: list[dict[str, object]] = []
            if available_loc is not None:
                try:
                    svc = EpubReaderService()
                    rendered = svc.load_chapter_html(
                        available_loc["file_path"],
                        target_ch["source_href"],
                        font_size=args.font_size,
                        theme=args.theme,
                        highlight_query=args.highlight,
                        layout_mode=args.layout_mode,
                    )
                    speech_text = svc.extract_chapter_plain_text(
                        available_loc["file_path"],
                        target_ch["source_href"],
                    )
                    raw_pages = svc.extract_page_list(available_loc["file_path"])
                    href_to_ch = {str(c["source_href"]).lower(): c for c in chapters}
                    for p in raw_pages:
                        base_href = str(p["href"]).split("#", 1)[0].lower()
                        ch_match = href_to_ch.get(base_href)
                        if ch_match is None:
                            ch_match = next(
                                (c for k, c in href_to_ch.items() if k.endswith("/" + base_href) or base_href.endswith("/" + k)),
                                None,
                            )
                        page_list_mapped.append(
                            {
                                "label": p["label"],
                                "href": p["href"],
                                "chapter_id": int(ch_match["id"]) if ch_match else None,
                                "chapter_order": int(ch_match["chapter_order"]) if ch_match else None,
                            }
                        )
                except Exception:
                    rendered = None

            _emit(
                {
                    "book": {
                        "id": book["id"],
                        "title": book["title"],
                        "authors": book["authors"],
                        "language": book["language"],
                        "description": book.get("description", ""),
                        "chapter_count": book["chapter_count"],
                        "word_count": book["word_count"],
                    },
                    "chapters": chapters,
                    "page_list": page_list_mapped,
                    "active_chapter": full_ch,
                    "speech_text": speech_text or str((full_ch or {}).get("extracted_text") or ""),
                    "rendered_body_html": rendered["body_html"] if rendered else None,
                    "rendered_body_attrs": rendered.get("body_attrs", "") if rendered else "",
                    "rendered_css": rendered["css"] if rendered else "",
                    "rendered_reader_css": rendered.get("reader_css", "") if rendered else "",
                    "is_fixed_layout": bool(rendered.get("is_fixed_layout")) if rendered else False,
                    "effective_layout": rendered.get("effective_layout", "reflowable") if rendered else "reflowable",
                    "page_width": rendered.get("page_width") if rendered else None,
                    "page_height": rendered.get("page_height") if rendered else None,
                    "reading_position": db.get_reading_position(args.book_id),
                    "source_available": available_loc is not None,
                }
            )
        elif args.cmd == "favorites":
            _emit({"favorites": db.list_favorites()})
        elif args.cmd == "add-favorite":
            fav_id = db.add_favorite(args.book_id, args.chapter_id or None, args.passage)
            _emit({"id": fav_id})
        elif args.cmd == "remove-favorite":
            db.remove_favorite(args.id)
            _emit({"ok": True})
        elif args.cmd == "history":
            _emit({"history": db.list_reading_history()})
        elif args.cmd == "save-position":
            db.record_reading_position(args.book_id, args.chapter_id, args.position)
            _emit({"ok": True})
        elif args.cmd == "set-finished":
            db.set_book_finished(args.book_id, bool(args.finished))
            _emit({"ok": True, "is_finished": bool(args.finished)})
        elif args.cmd == "backup":
            dest = db.backup_to(args.dest)
            _emit({"backup_path": str(dest)})
        elif args.cmd == "restore":
            safety = db.restore_from(args.source)
            _emit({"ok": True, "safety_backup": str(safety)})
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
