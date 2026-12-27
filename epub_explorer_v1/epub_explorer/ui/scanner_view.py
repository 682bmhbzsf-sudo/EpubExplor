"""Vue Disques et indexation avec worker d'arrière-plan, pause/reprise et ajout de dossier."""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig
from ..database import DatabaseManager
from ..volume_scanner import VolumeScanner
from ..workers import ScanWorker


class ScannerView(QWidget):
    index_updated = Signal()

    def __init__(self, db: DatabaseManager, config: AppConfig, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.db = db
        self.config = config
        self.scanner = VolumeScanner()
        self._worker: Optional[ScanWorker] = None
        self._build_ui()
        self.refresh_volumes()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        header = QLabel("Disques et indexation")
        header.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(header)

        self.volumes_list = QListWidget()
        layout.addWidget(self.volumes_list, 1)

        controls = QHBoxLayout()
        refresh_btn = QPushButton("Actualiser les volumes")
        refresh_btn.clicked.connect(self.refresh_volumes)
        controls.addWidget(refresh_btn)

        folder_btn = QPushButton("Scanner un dossier…")
        folder_btn.clicked.connect(self._scan_custom_folder)
        controls.addWidget(folder_btn)

        self.start_btn = QPushButton("Lancer l'indexation")
        self.start_btn.setObjectName("PrimaryButton")
        self.start_btn.clicked.connect(self._start_selected_scan)
        controls.addWidget(self.start_btn)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setEnabled(False)
        self.pause_btn.clicked.connect(self._toggle_pause)
        controls.addWidget(self.pause_btn)

        self.stop_btn = QPushButton("Arrêter")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop_scan)
        controls.addWidget(self.stop_btn)
        layout.addLayout(controls)

        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel("Prêt.")
        self.status_label.setStyleSheet("color: #5E6570;")
        layout.addWidget(self.status_label)

    def refresh_volumes(self) -> None:
        self.volumes_list.clear()
        for vol in self.scanner.detect_volumes():
            kind = "Externe" if vol.is_external else "Interne"
            state = "Accessible" if vol.accessible else "Déconnecté / Inaccessible"
            text = f"{vol.label} — {vol.mount_point} ({kind}, {vol.fs_type}, {state})"
            item = QListWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if vol.mount_point in self.config.selected_volumes else Qt.CheckState.Unchecked
            )
            item.setData(Qt.ItemDataRole.UserRole, (vol.mount_point, vol.volume_id))
            self.volumes_list.addItem(item)

    def _selected_targets(self) -> List[tuple[str, str]]:
        targets: List[tuple[str, str]] = []
        for i in range(self.volumes_list.count()):
            item = self.volumes_list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                targets.append(item.data(Qt.ItemDataRole.UserRole))
        return targets

    def _scan_custom_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choisir un dossier contenant des EPUB")
        if folder:
            self._launch_worker([(folder, "custom")])

    def _start_selected_scan(self) -> None:
        targets = self._selected_targets()
        if not targets:
            self.status_label.setText("Sélectionnez au moins un volume ou utilisez « Scanner un dossier… ».")
            return
        self._launch_worker(targets)

    def _launch_worker(self, targets: List[tuple[str, str]]) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self._worker = ScanWorker(
            db_path=self.config.db_path,
            targets=targets,
            excluded_paths=self.config.excluded_paths,
            excluded_dir_names=self.config.excluded_dir_names,
            follow_symlinks=self.config.follow_symlinks,
            max_epub_bytes=self.config.max_epub_bytes,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.all_finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self.start_btn.setEnabled(False)
        self.pause_btn.setEnabled(True)
        self.stop_btn.setEnabled(True)
        self.progress_bar.setRange(0, 0)
        self._worker.start()

    def _toggle_pause(self) -> None:
        if not self._worker:
            return
        if self._worker.controller.is_paused:
            self._worker.resume()
            self.pause_btn.setText("Pause")
        else:
            self._worker.pause()
            self.pause_btn.setText("Reprendre")

    def _stop_scan(self) -> None:
        if self._worker:
            self._worker.cancel()

    def _on_progress(self, stage: str, current: int, total: int, message: str) -> None:
        if stage == "indexing" and total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(current)
        self.status_label.setText(message)

    def _on_finished(self, summaries: list) -> None:
        self.start_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.pause_btn.setText("Pause")
        self.stop_btn.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        disc = sum(s.discovered_count for s in summaries)
        idx = sum(s.indexed_count + s.updated_count for s in summaries)
        err = sum(s.error_count for s in summaries)
        self.status_label.setText(f"Terminé : {disc} détecté(s), {idx} indexé(s)/mis à jour, {err} erreur(s).")
        self.index_updated.emit()

    def _on_failed(self, error_msg: str) -> None:
        self.start_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.stop_btn.setEnabled(False)
        self.status_label.setText(f"Erreur d'indexation : {error_msg}")
