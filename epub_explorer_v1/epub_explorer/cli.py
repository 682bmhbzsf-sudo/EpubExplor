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
from .search_engine import SearchEngine
from .semantic_search import DisabledSemanticSearchBackend
from .volume_scanner import VolumeScanner


def _to_jsonable(obj: Any) -> Any:
    if dataclasses.is_dataclass(obj):
        return dataclasses.asdict(obj)
    if isinstance(obj, list):
        return [_to_jsonable(i) for i in obj]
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
    sub.add_parser("semantic-status")
    sub.add_parser("integrity")
    sub.add_parser("rebuild-fts")
    sub.add_parser("scan-history")
    p_scan_errors = sub.add_parser("scan-errors")
    p_scan_errors.add_argument("--scan-id", type=int, default=None)
    sub.add_parser("favorites")
    sub.add_parser("history")
    sub.add_parser("languages")

    p_scan = sub.add_parser("scan")
    p_scan.add_argument("--path", required=True)
    p_scan.add_argument("--volume-id", default="local")
    p_scan.add_argument("--exclude", action="append", default=[])

    p_index_file = sub.add_parser("index-file")
    p_index_file.add_argument("--path", required=True)
    p_index_file.add_argument("--volume-id", default="local")
    p_index_file.add_argument("--force", action="store_true")

    p_search = sub.add_parser("search")
    p_search.add_argument("--query", required=True)
    p_search.add_argument("--mode", default="all", choices=["all", "exact", "any", "boolean"])
    p_search.add_argument("--book-id", type=int, default=None)
    p_search.add_argument("--author", default="")
    p_search.add_argument("--title", default="")
    p_search.add_argument("--language", default="")
    p_search.add_argument("--page", type=int, default=1)
    p_search.add_argument("--page-size", type=int, default=20)

    p_books = sub.add_parser("books")
    p_books.add_argument("--title", default="")
    p_books.add_argument("--author", default="")
    p_books.add_argument("--language", default="")
    p_books.add_argument("--folder", default="")
    p_books.add_argument("--sort", default="title")
    p_books.add_argument("--dir", default="asc")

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

    p_backup = sub.add_parser("backup")
    p_backup.add_argument("--dest", required=True)

    p_restore = sub.add_parser("restore")
    p_restore.add_argument("--source", required=True)

    args = parser.parse_args(argv)

    if args.cmd == "volumes":
        _emit({"volumes": VolumeScanner().detect_volumes()})
        return 0

    if args.cmd == "semantic-status":
        backend = DisabledSemanticSearchBackend()
        _emit({"available": backend.is_available(), "description": backend.status_description()})
        return 0

    if not args.db:
        _emit({"error": "Argument --db requis pour cette commande."})
        return 2

    db = DatabaseManager(args.db)
    try:
        if args.cmd == "stats":
            _emit(db.get_stats())
        elif args.cmd == "integrity":
            ok, msg = db.check_integrity()
            _emit({"ok": ok, "result": msg})
        elif args.cmd == "rebuild-fts":
            count = db.rebuild_fts_index()
            _emit({"reindexed_chapters": count})
        elif args.cmd == "scan-history":
            _emit({"history": db.list_scan_history()})
        elif args.cmd == "scan-errors":
            _emit({"errors": db.list_scan_errors(scan_history_id=args.scan_id)})
        elif args.cmd == "languages":
            _emit({"languages": db.list_languages()})
        elif args.cmd == "scan":
            indexer = LibraryIndexer(db, excluded_paths=args.exclude)
            summary = indexer.scan_and_index(args.path, volume_id=args.volume_id)
            _emit(summary)
        elif args.cmd == "index-file":
            indexer = LibraryIndexer(db)
            outcome = indexer.index_single_file(args.path, volume_id=args.volume_id, force_reindex=args.force)
            _emit({"outcome": outcome, "path": args.path})
        elif args.cmd == "search":
            engine = SearchEngine(db)
            res = engine.search(
                SearchQuery(
                    raw_query=args.query,
                    mode=args.mode,
                    book_id=args.book_id,
                    author_filter=args.author,
                    title_filter=args.title,
                    language_filter=args.language,
                    page=args.page,
                    page_size=args.page_size,
                )
            )
            _emit(res)
        elif args.cmd == "books":
            _emit(
                {
                    "books": db.list_books(
                        title_filter=args.title,
                        author_filter=args.author,
                        language_filter=args.language,
                        folder_filter=args.folder,
                        sort_by=args.sort,
                        sort_dir=args.dir,
                    )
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
                except Exception:
                    rendered = None

            _emit(
                {
                    "book": {
                        "id": book["id"],
                        "title": book["title"],
                        "authors": book["authors"],
                        "language": book["language"],
                        "chapter_count": book["chapter_count"],
                        "word_count": book["word_count"],
                    },
                    "chapters": chapters,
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
