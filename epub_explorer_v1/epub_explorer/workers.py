"""Tâches d'arrière-plan PySide6 (QThread) avec support pause, reprise et annulation."""

from __future__ import annotations

from typing import List, Optional, Sequence

from .database import DatabaseManager
from .folder_crawler import CrawlController
from .indexer import LibraryIndexer
from .models import ScanSummary

try:
    from PySide6.QtCore import QThread, Signal  # type: ignore

    HAS_PYSIDE6 = True
except ImportError:
    HAS_PYSIDE6 = False


if HAS_PYSIDE6:
    class ScanWorker(QThread):
        """Worker Qt exécutant le parcours de disques et l'indexation hors du thread UI."""

        progress = Signal(str, int, int, str)  # stage, current, total, message
        volume_finished = Signal(object)       # ScanSummary
        all_finished = Signal(list)            # List[ScanSummary]
        failed = Signal(str)

        def __init__(
            self,
            db_path: str,
            targets: Sequence[tuple[str, str]],  # (mount_or_dir_path, volume_id)
            excluded_paths: Optional[Sequence[str]] = None,
            excluded_dir_names: Optional[Sequence[str]] = None,
            follow_symlinks: bool = False,
            max_epub_bytes: int = 250 * 1024 * 1024,
        ) -> None:
            super().__init__()
            self.db_path = db_path
            self.targets = list(targets)
            self.excluded_paths = list(excluded_paths or [])
            self.excluded_dir_names = excluded_dir_names
            self.follow_symlinks = follow_symlinks
            self.max_epub_bytes = max_epub_bytes
            self.controller = CrawlController()

        def pause(self) -> None:
            self.controller.pause()

        def resume(self) -> None:
            self.controller.resume()

        def cancel(self) -> None:
            self.controller.cancel()

        def run(self) -> None:
            db: Optional[DatabaseManager] = None
            summaries: List[ScanSummary] = []
            try:
                db = DatabaseManager(self.db_path)
                indexer = LibraryIndexer(
                    db=db,
                    excluded_paths=self.excluded_paths,
                    excluded_dir_names=self.excluded_dir_names,
                    follow_symlinks=self.follow_symlinks,
                    max_epub_bytes=self.max_epub_bytes,
                )
                for path, vol_id in self.targets:
                    if self.controller.is_cancelled:
                        break
                    summary = indexer.scan_and_index(
                        root_dir=path,
                        volume_id=vol_id,
                        controller=self.controller,
                        on_progress=lambda stage, cur, tot, msg: self.progress.emit(stage, cur, tot, msg),
                    )
                    summaries.append(summary)
                    self.volume_finished.emit(summary)
                self.all_finished.emit(summaries)
            except Exception as exc:
                self.failed.emit(str(exc))
            finally:
                if db is not None:
                    db.close()

    class RebuildIndexWorker(QThread):
        """Worker Qt pour la reconstruction complète de l'index FTS5."""

        completed = Signal(int)
        failed = Signal(str)

        def __init__(self, db_path: str) -> None:
            super().__init__()
            self.db_path = db_path

        def run(self) -> None:
            db: Optional[DatabaseManager] = None
            try:
                db = DatabaseManager(self.db_path)
                count = db.rebuild_fts_index()
                self.completed.emit(count)
            except Exception as exc:
                self.failed.emit(str(exc))
            finally:
                if db is not None:
                    db.close()
