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
        batch_size: int = 25,
    ) -> None:
        self.db = db
        self.excluded_paths = list(excluded_paths or [])
        self.excluded_dir_names = excluded_dir_names
        self.follow_symlinks = follow_symlinks
        self.max_epub_bytes = max_epub_bytes
        self.batch_size = max(1, min(500, int(batch_size)))

    def _process_queue_batches(
        self,
        scan_id: int,
        summary: ScanSummary,
        controller: Optional[CrawlController],
        on_progress: Optional[ProgressCallback],
        total_expected: int,
        already_done: int = 0,
        batch_size: Optional[int] = None,
    ) -> Set[str]:
        effective_batch = max(1, min(500, int(batch_size or self.batch_size)))
        summary.batch_size = effective_batch
        processed = already_done
        seen_paths: Set[str] = set()
        self.db.reset_stale_queue_processing(scan_id)

        while True:
            if controller and not controller.checkpoint():
                summary.status = "cancelled"
                break

            batch = self.db.claim_scan_queue_batch(scan_id, batch_size=effective_batch)
            if not batch:
                break

            batch_updates: List[tuple[int, str, str]] = []
            for row in batch:
                if controller and not controller.checkpoint():
                    summary.status = "cancelled"
                    # Remettre les éléments non encore traités du lot courant en attente
                    batch_updates.append((int(row["id"]), "pending", ""))
                    continue

                processed += 1
                fp = str(row["file_path"])
                norm_fp = os.path.normpath(os.path.abspath(fp))
                seen_paths.add(norm_fp)
                if on_progress:
                    on_progress(
                        "indexing",
                        processed,
                        max(total_expected, processed),
                        f"Lot ({effective_batch}) · {Path(fp).name}",
                    )

                outcome = self.index_single_file(
                    fp,
                    volume_id=str(row["volume_id"]),
                    known_size=int(row["file_size"]) if row.get("file_size") is not None else None,
                    known_mtime=float(row["file_mtime"]) if row.get("file_mtime") is not None else None,
                )
                if outcome == "indexed":
                    summary.indexed_count += 1
                    batch_updates.append((int(row["id"]), "done", ""))
                elif outcome == "updated":
                    summary.updated_count += 1
                    batch_updates.append((int(row["id"]), "done", ""))
                elif outcome == "moved":
                    summary.moved_count += 1
                    batch_updates.append((int(row["id"]), "done", ""))
                elif outcome == "duplicate":
                    summary.duplicate_count += 1
                    batch_updates.append((int(row["id"]), "done", ""))
                elif outcome == "unchanged":
                    summary.unchanged_count += 1
                    batch_updates.append((int(row["id"]), "done", ""))
                else:
                    summary.error_count += 1
                    summary.errors.append(f"{fp} : {outcome}")
                    summary.error_details.append(ScanError(file_path=fp, message=outcome, stage="indexing"))
                    batch_updates.append((int(row["id"]), "error", outcome))

            self.db.mark_scan_queue_batch_results(batch_updates)
            if summary.status == "cancelled":
                break

        q_summary = self.db.get_scan_queue_summary(scan_id)
        summary.pending_queue_count = q_summary["pending"] + q_summary["processing"]
        return seen_paths

    def scan_and_index(
        self,
        root_dir: str | Path,
        volume_id: str,
        controller: Optional[CrawlController] = None,
        on_progress: Optional[ProgressCallback] = None,
        batch_size: Optional[int] = None,
        max_items: Optional[int] = None,
    ) -> ScanSummary:
        effective_batch = max(1, min(500, int(batch_size or self.batch_size)))
        root_str = os.path.normpath(os.path.abspath(os.path.expanduser(str(root_dir))))
        summary = ScanSummary(volume_path=root_str, batch_size=effective_batch)
        scan_id = self.db.start_scan_record(root_str)
        summary.scan_history_id = scan_id

        crawler = FolderCrawler(
            excluded_paths=self.excluded_paths,
            excluded_dir_names=self.excluded_dir_names,
            follow_symlinks=self.follow_symlinks,
        )

        if on_progress:
            on_progress("crawling", 0, 0, f"Exploration de {root_str}…")

        queue_buffer: List[tuple[str, str, int, float]] = []
        discovered_count = 0
        for item in crawler.iter_epub_files(
            root_str,
            volume_id=volume_id,
            controller=controller,
            on_discovered=lambda f, n: on_progress("crawling", n, n, f"Détecté : {Path(f.path).name}") if on_progress else None,
        ):
            discovered_count += 1
            queue_buffer.append((item.path, item.volume_id, item.size, item.mtime))
            if len(queue_buffer) >= max(50, effective_batch * 4):
                self.db.enqueue_scan_files(scan_id, queue_buffer)
                queue_buffer.clear()

        if queue_buffer:
            self.db.enqueue_scan_files(scan_id, queue_buffer)
            queue_buffer.clear()

        summary.discovered_count = discovered_count
        summary.errors.extend(crawler.errors)
        summary.error_details.extend(crawler.error_details)
        summary.failed_dirs_count = len(crawler.failed_dirs)
        crawl_error_count = max(crawler.error_total, len(crawler.errors))
        summary.error_count += crawl_error_count

        if controller and controller.is_cancelled:
            summary.status = "cancelled"
            summary.pending_queue_count = self.db.get_scan_queue_summary(scan_id)["pending"]
            self.db.record_scan_errors(scan_id, summary.error_details)
            self.db.finish_scan_record(scan_id, summary.discovered_count, 0, summary.error_count, "cancelled")
            return summary

        if not crawler.root_accessible:
            summary.status = "failed"
            self.db.record_scan_errors(scan_id, summary.error_details)
            self.db.finish_scan_record(scan_id, summary.discovered_count, 0, summary.error_count, "failed")
            return summary

        if max_items is not None and max_items > 0:
            # Mode traitement partiel borné (utile pour reprise progressive ou lots manuels)
            processed_now = 0
            seen_now: Set[str] = set()
            while processed_now < max_items:
                take = min(effective_batch, max_items - processed_now)
                batch = self.db.claim_scan_queue_batch(scan_id, batch_size=take)
                if not batch:
                    break
                updates: List[tuple[int, str, str]] = []
                for row in batch:
                    processed_now += 1
                    fp = str(row["file_path"])
                    seen_now.add(os.path.normpath(os.path.abspath(fp)))
                    outcome = self.index_single_file(
                        fp,
                        volume_id=str(row["volume_id"]),
                        known_size=int(row["file_size"]),
                        known_mtime=float(row["file_mtime"]),
                    )
                    if outcome in {"indexed", "updated", "moved", "duplicate", "unchanged"}:
                        setattr(summary, f"{outcome}_count", getattr(summary, f"{outcome}_count") + 1)
                        updates.append((int(row["id"]), "done", ""))
                    else:
                        summary.error_count += 1
                        summary.errors.append(f"{fp} : {outcome}")
                        summary.error_details.append(ScanError(file_path=fp, message=outcome, stage="indexing"))
                        updates.append((int(row["id"]), "error", outcome))
                self.db.mark_scan_queue_batch_results(updates)
            q_sum = self.db.get_scan_queue_summary(scan_id)
            summary.pending_queue_count = q_sum["pending"] + q_sum["processing"]
            summary.status = "partial" if summary.pending_queue_count > 0 or crawler.had_errors or summary.error_count > 0 else "completed"
            self.db.record_scan_errors(scan_id, summary.error_details)
            self.db.finish_scan_record(
                scan_id,
                summary.discovered_count,
                summary.indexed_count + summary.updated_count,
                summary.error_count,
                summary.status,
            )
            return summary

        seen_paths = self._process_queue_batches(
            scan_id=scan_id,
            summary=summary,
            controller=controller,
            on_progress=on_progress,
            total_expected=discovered_count,
            already_done=0,
            batch_size=effective_batch,
        )

        if summary.status != "cancelled":
            if crawler.errors_truncated:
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

    def resume_scan(
        self,
        scan_id: int,
        controller: Optional[CrawlController] = None,
        on_progress: Optional[ProgressCallback] = None,
        batch_size: Optional[int] = None,
    ) -> ScanSummary:
        """Reprend un scan interrompu à partir de la file persistante scan_queue."""
        row = self.db.connection.execute(
            "SELECT * FROM scan_history WHERE id = ?;",
            (int(scan_id),),
        ).fetchone()
        if row is None:
            raise ValueError(f"Scan #{scan_id} introuvable.")

        effective_batch = max(1, min(500, int(batch_size or self.batch_size)))
        q_before = self.db.get_scan_queue_summary(int(scan_id))
        summary = ScanSummary(
            volume_path=str(row["volume_path"]),
            discovered_count=int(q_before["total"] or row["discovered_count"]),
            scan_history_id=int(scan_id),
            batch_size=effective_batch,
            resumed_from_queue=True,
        )
        self._process_queue_batches(
            scan_id=int(scan_id),
            summary=summary,
            controller=controller,
            on_progress=on_progress,
            total_expected=q_before["total"],
            already_done=q_before["done"] + q_before["error"],
            batch_size=effective_batch,
        )
        q_after = self.db.get_scan_queue_summary(int(scan_id))
        summary.pending_queue_count = q_after["pending"] + q_after["processing"]
        if summary.status != "cancelled":
            summary.status = "partial" if (q_after["error"] > 0 or summary.pending_queue_count > 0) else "completed"
        self.db.record_scan_errors(int(scan_id), summary.error_details)
        total_indexed = int(row["indexed_count"]) + summary.indexed_count + summary.updated_count
        total_errors = int(row["error_count"]) + summary.error_count
        self.db.finish_scan_record(
            int(scan_id),
            summary.discovered_count,
            total_indexed,
            total_errors,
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
