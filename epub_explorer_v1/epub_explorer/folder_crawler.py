"""Parcours récursif des dossiers avec exclusions, protection anti-boucles et pause."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Sequence, Set

from .config import DEFAULT_EXCLUDED_DIR_NAMES, VIRTUAL_MOUNT_PREFIXES
from .epub_detector import is_epub_extension
from .logging_utils import get_logger
from .models import DiscoveredFile, ScanError

logger = get_logger(__name__)


class CrawlController:
    """Contrôleur coopératif pour suspendre, reprendre ou annuler un parcours."""

    def __init__(self) -> None:
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._cancel_event = threading.Event()

    def pause(self) -> None:
        self._pause_event.clear()

    def resume(self) -> None:
        self._pause_event.set()

    def cancel(self) -> None:
        self._cancel_event.set()
        self._pause_event.set()

    @property
    def is_paused(self) -> bool:
        return not self._pause_event.is_set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def checkpoint(self) -> bool:
        """Attend si en pause ; retourne False si l'opération est annulée."""
        self._pause_event.wait()
        return not self._cancel_event.is_set()


class FolderCrawler:
    """Parcourt une arborescence pour trouver les fichiers EPUB sans bloquer."""

    def __init__(
        self,
        excluded_paths: Optional[Sequence[str]] = None,
        excluded_dir_names: Optional[Sequence[str]] = None,
        follow_symlinks: bool = False,
    ) -> None:
        self.excluded_paths: Set[str] = {
            os.path.normpath(os.path.abspath(os.path.expanduser(p)))
            for p in (excluded_paths or [])
            if p and p.strip()
        }
        names = excluded_dir_names if excluded_dir_names is not None else DEFAULT_EXCLUDED_DIR_NAMES
        self.excluded_dir_names: Set[str] = {n.strip().strip("/") for n in names if n and n.strip()}
        self.follow_symlinks = follow_symlinks
        self.errors: List[str] = []
        self.error_details: List[ScanError] = []
        self.failed_dirs: Set[str] = set()
        self.root_accessible: bool = True
        self.had_errors: bool = False
        self.error_total: int = 0
        self.errors_truncated: bool = False

    def _is_virtual_mount_path(self, candidate_path: str) -> bool:
        normalized = os.path.normpath(os.path.abspath(candidate_path))
        try:
            real = os.path.normpath(os.path.realpath(normalized))
        except OSError:
            real = normalized
        for prefix in VIRTUAL_MOUNT_PREFIXES:
            if (
                normalized == prefix
                or normalized.startswith(prefix + "/")
                or real == prefix
                or real.startswith(prefix + "/")
            ):
                return True
        return False

    def _is_excluded(self, full_path: str, entry_name: str, root_path: str) -> bool:
        del root_path  # Les systèmes virtuels sont exclus quel que soit le point de départ
        normalized = os.path.normpath(full_path)
        if normalized in self.excluded_paths:
            return True
        for excl in self.excluded_paths:
            if normalized.startswith(excl + os.sep):
                return True
        if self._is_virtual_mount_path(normalized):
            return True
        if entry_name in self.excluded_dir_names:
            return True
        for pattern in self.excluded_dir_names:
            if "/" in pattern and normalized.endswith("/" + pattern):
                return True
        return False

    def crawl(
        self,
        root_dir: str | Path,
        volume_id: str,
        controller: Optional[CrawlController] = None,
        on_discovered: Optional[Callable[[DiscoveredFile, int], None]] = None,
    ) -> List[DiscoveredFile]:
        """Retourne la liste des fichiers EPUB détectés sous root_dir."""
        return list(self.iter_epub_files(root_dir, volume_id, controller, on_discovered))

    def iter_epub_files(
        self,
        root_dir: str | Path,
        volume_id: str,
        controller: Optional[CrawlController] = None,
        on_discovered: Optional[Callable[[DiscoveredFile, int], None]] = None,
    ) -> Iterable[DiscoveredFile]:
        """Générateur résilient : gère accents, espaces, symlinks cycliques et permissions."""
        root_str = os.path.normpath(os.path.abspath(os.path.expanduser(str(root_dir))))
        self.errors = []
        self.error_details = []
        self.failed_dirs = set()
        self.root_accessible = True
        self.had_errors = False
        self.error_total = 0
        self.errors_truncated = False

        if self._is_virtual_mount_path(root_str):
            self.root_accessible = False
            msg = f"Système de fichiers virtuel ou protégé refusé : {root_str}"
            self._record_error(root_str, msg, failed_path=root_str)
            return

        try:
            root_is_dir = os.path.isdir(root_str)
        except OSError as exc:
            self.root_accessible = False
            self._record_error(root_str, f"Dossier racine inaccessible : {exc}", failed_path=root_str)
            return

        if not root_is_dir:
            self.root_accessible = False
            msg = f"Dossier inaccessible ou introuvable : {root_str}"
            self._record_error(root_str, msg, failed_path=root_str)
            return

        visited_dirs: Set[tuple[int, int]] = set()
        stack: List[str] = [root_str]
        discovered_count = 0

        while stack:
            if controller and not controller.checkpoint():
                logger.info("Parcours annulé par l'utilisateur.")
                return

            current = stack.pop()
            try:
                dir_stat = os.stat(current, follow_symlinks=self.follow_symlinks)
            except OSError as exc:
                if current == root_str:
                    self.root_accessible = False
                self._record_error(current, f"Impossible de lire le dossier : {exc}", failed_path=current)
                continue

            dir_key = (dir_stat.st_dev, dir_stat.st_ino)
            if dir_key in visited_dirs:
                continue
            visited_dirs.add(dir_key)

            try:
                with os.scandir(current) as entries:
                    subdirs: List[str] = []
                    for entry in entries:
                        if controller and not controller.checkpoint():
                            return
                        entry_path = os.path.normpath(entry.path)
                        try:
                            if entry.is_symlink() and not self.follow_symlinks:
                                # Éviter les boucles dues aux liens symboliques
                                continue
                            if self._is_excluded(entry_path, entry.name, root_str):
                                continue
                            if entry.is_dir(follow_symlinks=self.follow_symlinks):
                                subdirs.append(entry_path)
                            elif entry.is_file(follow_symlinks=self.follow_symlinks):
                                if is_epub_extension(entry.name):
                                    st = entry.stat(follow_symlinks=self.follow_symlinks)
                                    discovered = DiscoveredFile(
                                        path=entry_path,
                                        volume_id=volume_id,
                                        size=int(st.st_size),
                                        mtime=float(st.st_mtime),
                                    )
                                    discovered_count += 1
                                    if on_discovered:
                                        on_discovered(discovered, discovered_count)
                                    yield discovered
                        except PermissionError as exc:
                            self._record_error(entry_path, f"Permission refusée : {exc}", failed_path=entry_path)
                        except OSError as exc:
                            self._record_error(entry_path, f"Erreur d'accès : {exc}", failed_path=entry_path)
                    # Ordre stable alphabétique
                    subdirs.sort(reverse=True)
                    stack.extend(subdirs)
            except PermissionError as exc:
                if current == root_str:
                    self.root_accessible = False
                self._record_error(current, f"Permission refusée : {exc}", failed_path=current)
            except OSError as exc:
                if current == root_str:
                    self.root_accessible = False
                self._record_error(current, f"Impossible de parcourir le dossier : {exc}", failed_path=current)

    def _record_error(self, file_path: str, message: str, failed_path: Optional[str] = None) -> None:
        self.had_errors = True
        self.error_total += 1
        if failed_path:
            self.failed_dirs.add(os.path.normpath(os.path.abspath(failed_path)))
        formatted = f"{file_path} : {message}"
        logger.warning(formatted)
        if len(self.errors) < 500:
            self.errors.append(formatted)
            self.error_details.append(ScanError(file_path=file_path, message=message, stage="crawling"))
        else:
            self.errors_truncated = True
