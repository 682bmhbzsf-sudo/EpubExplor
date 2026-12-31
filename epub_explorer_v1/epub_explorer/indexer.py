"""Orchestrateur d'indexation incrémentale (nouveaux, inchangés, modifiés, déplacés, doublons, absents)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Set

from .chapter_extractor import extract_epub_book
from .config import MAX_EPUB_FILE_SIZE_BYTES
from .database import DatabaseManager
from .epub_detector import compute_sha256, safe_stat
from .folder_crawler import CrawlController, FolderCrawler
from .logging_utils import get_logger
from .models import DiscoveredFile, ScanError, ScanSummary

logger = get_logger(__name__)

ProgressCallback = Callable[[str, int, int, str], None]


class LibraryIndexer:
    """Indexe incrémentalement les fichiers EPUB dans SQLite + FTS5."""

    def __init__(
        self,
        db: DatabaseManager,
        excluded_paths: Optional[Sequence[str]] = None,
        excluded_dir_names: Optional[Sequence[str]] = None,
        follow_symlinks: bool = False,
        max_epub_bytes: int = MAX_EPUB_FILE_SIZE_BYTES,
    ) -> None:
        self.db = db
        self.excluded_paths = list(excluded_paths or [])
        self.excluded_dir_names = excluded_dir_names
        self.follow_symlinks = follow_symlinks
        self.max_epub_bytes = max_epub_bytes

    def scan_and_index(
        self,
        root_dir: str | Path,
        volume_id: str,
        controller: Optional[CrawlController] = None,
        on_progress: Optional[ProgressCallback] = None,
    ) -> ScanSummary:
        root_str = os.path.normpath(os.path.abspath(os.path.expanduser(str(root_dir))))
        summary = ScanSummary(volume_path=root_str)
        scan_id = self.db.start_scan_record(root_str)
        summary.scan_history_id = scan_id

        crawler = FolderCrawler(
            excluded_paths=self.excluded_paths,
            excluded_dir_names=self.excluded_dir_names,
            follow_symlinks=self.follow_symlinks,
        )

        discovered: List[DiscoveredFile] = []
        if on_progress:
            on_progress("crawling", 0, 0, f"Exploration de {root_str}…")

        for item in crawler.iter_epub_files(
            root_str,
            volume_id=volume_id,
            controller=controller,
            on_discovered=lambda f, n: on_progress("crawling", n, n, f"Détecté : {Path(f.path).name}") if on_progress else None,
        ):
            discovered.append(item)

        summary.discovered_count = len(discovered)
        summary.errors.extend(crawler.errors)
        summary.error_details.extend(crawler.error_details)
        summary.failed_dirs_count = len(crawler.failed_dirs)
        crawl_error_count = max(crawler.error_total, len(crawler.errors))
        summary.error_count += crawl_error_count

        if controller and controller.is_cancelled:
            summary.status = "cancelled"
            self.db.record_scan_errors(scan_id, summary.error_details)
            self.db.finish_scan_record(scan_id, summary.discovered_count, 0, summary.error_count, "cancelled")
            return summary

        if not crawler.root_accessible:
            summary.status = "failed"
            self.db.record_scan_errors(scan_id, summary.error_details)
            self.db.finish_scan_record(scan_id, summary.discovered_count, 0, summary.error_count, "failed")
            return summary

        seen_paths: Set[str] = set()
        total = len(discovered)

        for idx, item in enumerate(discovered, start=1):
            if controller and not controller.checkpoint():
                summary.status = "cancelled"
                break

            seen_paths.add(os.path.normpath(os.path.abspath(item.path)))
            if on_progress:
                on_progress("indexing", idx, total, f"Traitement de {Path(item.path).name}")

            outcome = self.index_single_file(item.path, volume_id=item.volume_id, known_size=item.size, known_mtime=item.mtime)
            if outcome == "indexed":
                summary.indexed_count += 1
            elif outcome == "updated":
                summary.updated_count += 1
            elif outcome == "moved":
                summary.moved_count += 1
            elif outcome == "duplicate":
                summary.duplicate_count += 1
            elif outcome == "unchanged":
                summary.unchanged_count += 1
            else:
                summary.error_count += 1
                summary.errors.append(f"{item.path} : {outcome}")
                summary.error_details.append(ScanError(file_path=item.path, message=outcome, stage="indexing"))

        if summary.status != "cancelled":
            if crawler.errors_truncated:
                # Sécurité conservative : liste d'erreurs tronquée => ne rien marquer absent
                summary.status = "partial"
                summary.preserved_count = self.db.count_locations_in_root(root_str, seen_paths)
            else:
                missing_count, preserved_count = self.db.mark_missing_locations_in_root(
                    root_str,
                    seen_paths,
                    excluded_dirs=crawler.failed_dirs,
                    return_preserved=True,
                )
                summary.missing_count = missing_count
                summary.preserved_count = preserved_count
                if crawler.had_errors or summary.error_count > 0:
                    summary.status = "partial"

        self.db.record_scan_errors(scan_id, summary.error_details)
        self.db.finish_scan_record(
            scan_id,
            summary.discovered_count,
            summary.indexed_count + summary.updated_count,
            summary.error_count,
            summary.status,
        )
        return summary

    def index_single_file(
        self,
        file_path: str | Path,
        volume_id: str = "local",
        force_reindex: bool = False,
        known_size: Optional[int] = None,
        known_mtime: Optional[float] = None,
    ) -> str:
        """
        Indexe un fichier EPUB unique.
        Retourne : 'indexed' | 'updated' | 'moved' | 'duplicate' | 'unchanged' | '<message erreur>'.
        """
        norm_path = os.path.normpath(os.path.abspath(str(file_path)))
        try:
            size, mtime = (known_size, known_mtime) if (known_size is not None and known_mtime is not None) else safe_stat(norm_path)
        except OSError as exc:
            return f"Fichier inaccessible ({exc})"

        existing_loc = self.db.get_location_by_path(norm_path)

        # Optimisation : éviter le recalcul SHA-256 si taille et mtime sont strictement inchangés
        if (
            not force_reindex
            and existing_loc is not None
            and int(existing_loc["file_size"]) == int(size)
            and abs(float(existing_loc["file_mtime"]) - float(mtime)) < 0.001
            and existing_loc["book_status"] == "indexed"
        ):
            self.db.register_location(int(existing_loc["book_id"]), norm_path, volume_id, size, mtime)
            return "unchanged"

        try:
            sha256 = compute_sha256(norm_path)
        except OSError as exc:
            return f"Impossible de calculer SHA-256 ({exc})"

        # Vérifier si ce contenu exact existe déjà dans la bibliothèque (doublon ou fichier déplacé)
        existing_book = self.db.get_book_by_sha256(sha256)
        if existing_book is not None and not force_reindex:
            book_id = int(existing_book["id"])
            if existing_loc is not None and int(existing_loc["book_id"]) == book_id:
                self.db.register_location(book_id, norm_path, volume_id, size, mtime)
                return "unchanged"

            # Détecter si l'ancien emplacement n'existe plus (fichier déplacé) ou toujours présent (doublon)
            old_locs = self.db.connection.execute(
                "SELECT id, file_path, status FROM locations WHERE book_id = ?;",
                (book_id,),
            ).fetchall()
            missing_old = next(
                (loc for loc in old_locs if loc["file_path"] != norm_path and not os.path.exists(loc["file_path"])),
                None,
            )
            if missing_old is not None:
                from .database import utc_now_iso

                with self.db.transaction() as conn:
                    conn.execute(
                        """
                        UPDATE locations
                        SET file_path = ?, volume_id = ?, last_seen = ?, file_size = ?, file_mtime = ?, status = 'available'
                        WHERE id = ?;
                        """,
                        (norm_path, volume_id, utc_now_iso(), size, mtime, missing_old["id"]),
                    )
                    conn.execute("UPDATE books SET status = 'indexed' WHERE id = ?;", (book_id,))
                return "moved"

            self.db.register_location(book_id, norm_path, volume_id, size, mtime)
            return "duplicate"

        try:
            extracted = extract_epub_book(norm_path, max_file_bytes=self.max_epub_bytes)
        except Exception as exc:
            logger.warning("Échec extraction EPUB %s : %s", norm_path, exc)
            return str(exc)

        _book_id, created = self.db.upsert_book_with_chapters(
            extracted=extracted,
            sha256=sha256,
            file_size=size,
            file_path=norm_path,
            volume_id=volume_id,
            file_mtime=mtime,
        )
        return "indexed" if created else "updated"

    def reindex_book(self, book_id: int) -> str:
        book = self.db.get_book_by_id(book_id)
        if not book:
            return "Livre introuvable."
        locations = book.get("locations") or []
        available = [l for l in locations if os.path.exists(l["file_path"])]
        if not available:
            return "Aucun fichier EPUB accessible pour ce livre."
        loc = available[0]
        return self.index_single_file(loc["file_path"], volume_id=loc["volume_id"], force_reindex=True)
