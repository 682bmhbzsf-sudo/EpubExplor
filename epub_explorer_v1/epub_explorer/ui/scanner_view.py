"""Vue Disques et indexation avec worker d'arrière-plan, pause/reprise et erreurs cliquables."""

from __future__ import annotations

import html
import os
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig
from ..database import DatabaseManager
from ..models import ScanError
from ..volume_scanner import VolumeScanner
from ..workers import ScanWorker
from .theme import token


class ScanErrorsDialog(QDialog):
    """Fenêtre détaillée listant les fichiers en erreur avec ouverture directe du dossier/fichier."""

    def __init__(self, errors: List[ScanError], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.errors = errors
        self.setWindowTitle(f"Erreurs d'indexation ({len(errors)})")
        self.resize(880, 440)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        intro = QLabel(
            "Double-cliquez sur une ligne ou utilisez les boutons ci-dessous pour ouvrir le dossier contenant le fichier."
        )
        intro.setWordWrap(True)
        intro.setProperty("role", "muted")
        layout.addWidget(intro)

        self.table = QTableWidget(len(self.errors), 4)
        self.table.setHorizontalHeaderLabels(["Fichier / Dossier", "Étape", "Erreur", "Chemin complet"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.doubleClicked.connect(self._open_parent_folder)

        for row_idx, err in enumerate(self.errors):
            name = Path(err.file_path).name or err.file_path
            stage_label = "Parcours" if err.stage == "crawling" else "Extraction"
            name_item = QTableWidgetItem(name)
            name_item.setToolTip(err.file_path)
            stage_item = QTableWidgetItem(stage_label)
            msg_item = QTableWidgetItem(err.message)
            msg_item.setToolTip(err.message)
            path_item = QTableWidgetItem(err.file_path)
            path_item.setToolTip(err.file_path)
            self.table.setItem(row_idx, 0, name_item)
            self.table.setItem(row_idx, 1, stage_item)
            self.table.setItem(row_idx, 2, msg_item)
            self.table.setItem(row_idx, 3, path_item)

        if self.errors:
            self.table.selectRow(0)
        layout.addWidget(self.table, 1)

        buttons = QHBoxLayout()
        open_dir_btn = QPushButton("Ouvrir le dossier")
        open_dir_btn.setObjectName("PrimaryButton")
        open_dir_btn.clicked.connect(self._open_parent_folder)
        buttons.addWidget(open_dir_btn)

        open_file_btn = QPushButton("Ouvrir le fichier")
        open_file_btn.clicked.connect(self._open_selected_file)
        buttons.addWidget(open_file_btn)

        copy_path_btn = QPushButton("Copier le chemin")
        copy_path_btn.clicked.connect(self._copy_selected_path)
        buttons.addWidget(copy_path_btn)

        copy_all_btn = QPushButton("Copier le rapport")
        copy_all_btn.clicked.connect(self._copy_all_errors)
        buttons.addWidget(copy_all_btn)

        buttons.addStretch(1)
        close_btn = QPushButton("Fermer")
        close_btn.clicked.connect(self.accept)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)

    def _selected_error(self) -> Optional[ScanError]:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.errors):
            return None
        return self.errors[row]

    def _open_parent_folder(self) -> None:
        err = self._selected_error()
        if not err:
            return
        target = Path(err.file_path)
        folder = target if target.is_dir() else target.parent
        if not folder.exists():
            QMessageBox.warning(
                self,
                "Dossier introuvable",
                f"Le dossier n'est plus accessible :\n{folder}",
            )
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _open_selected_file(self) -> None:
        err = self._selected_error()
        if not err:
            return
        target = Path(err.file_path)
        if not target.exists():
            QMessageBox.warning(
                self,
                "Fichier introuvable",
                f"Le fichier n'est plus accessible :\n{target}",
            )
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _copy_selected_path(self) -> None:
        err = self._selected_error()
        if err:
            QApplication.clipboard().setText(err.file_path)

    def _copy_all_errors(self) -> None:
        lines = [f"[{e.stage}] {e.file_path} — {e.message}" for e in self.errors]
        QApplication.clipboard().setText(os.linesep.join(lines))


class ScannerView(QWidget):
    index_updated = Signal()

    def __init__(self, db: DatabaseManager, config: AppConfig, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.db = db
        self.config = config
        self.scanner = VolumeScanner()
        self._worker: Optional[ScanWorker] = None
        self._last_errors: List[ScanError] = []
        self._build_ui()
        self.refresh_volumes()
        self._load_persisted_errors()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        header = QLabel("Disques et indexation")
        header.setProperty("role", "h1")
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
        self._update_progress_style(0)
        layout.addWidget(self.progress_bar)

        status_row = QHBoxLayout()
        self.status_label = QLabel("Prêt.")
        self.status_label.setTextFormat(Qt.TextFormat.RichText)
        self.status_label.setOpenExternalLinks(False)
        self.status_label.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.status_label.setCursor(Qt.CursorShape.ArrowCursor)
        self.status_label.linkActivated.connect(self._on_status_link_clicked)
        self.status_label.setProperty("role", "muted")
        status_row.addWidget(self.status_label, 1)

        self.errors_btn = QPushButton("Voir les erreurs")
        self.errors_btn.setVisible(False)
        self.errors_btn.clicked.connect(self.show_errors_dialog)
        status_row.addWidget(self.errors_btn)
        layout.addLayout(status_row)

    def _update_progress_style(self, value: int) -> None:
        # Texte blanc sur la partie remplie (à partir de 55 %), couleur du thème sinon
        text_color = token("ON_ACCENT") if value >= 55 else token("TEXT")
        self.progress_bar.setStyleSheet(
            f"QProgressBar {{ color: {text_color}; font-weight: 600; }}"
        )

    def _load_persisted_errors(self) -> None:
        rows = self.db.list_scan_errors(limit=200)
        if not rows:
            return
        latest_scan_id = rows[0]["scan_history_id"]
        latest_rows = [r for r in rows if r["scan_history_id"] == latest_scan_id]
        self._last_errors = [
            ScanError(
                file_path=str(r["file_path"]),
                message=str(r["message"]),
                stage=str(r["stage"] or "indexing"),
            )
            for r in latest_rows
        ]
        if self._last_errors:
            count = len(self._last_errors)
            self.errors_btn.setText(f"Voir les erreurs ({count})")
            self.errors_btn.setVisible(True)
            self.status_label.setText(
                f"Dernier scan : "
                f"<a href='errors' style='color:{token('DANGER')}; font-weight:600; text-decoration:underline;'>"
                f"{count} erreur(s) enregistrée(s)</a>."
            )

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
        self._last_errors = []
        self.errors_btn.setVisible(False)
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
        self._update_progress_style(0)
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
            self._update_progress_style(int(current * 100 / total))
        self.status_label.setText(html.escape(message))

    def _on_finished(self, summaries: list) -> None:
        self.start_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.pause_btn.setText("Pause")
        self.stop_btn.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self._update_progress_style(100)

        disc = sum(s.discovered_count for s in summaries)
        idx = sum(s.indexed_count + s.updated_count for s in summaries)
        preserved = sum(getattr(s, "preserved_count", 0) for s in summaries)
        statuses = {getattr(s, "status", "completed") for s in summaries}
        collected: List[ScanError] = []
        for s in summaries:
            details = getattr(s, "error_details", None) or []
            if details:
                collected.extend(details)
            else:
                for raw in getattr(s, "errors", []):
                    if " : " in raw:
                        path_part, msg_part = raw.split(" : ", 1)
                        collected.append(ScanError(file_path=path_part.strip(), message=msg_part.strip()))
                    else:
                        collected.append(ScanError(file_path=s.volume_path, message=raw))

        self._last_errors = collected
        err = max(sum(s.error_count for s in summaries), len(collected))

        if "failed" in statuses:
            headline = "Scan échoué (racine inaccessible — aucun livre marqué absent)"
        elif "cancelled" in statuses:
            headline = "Scan annulé (aucun livre marqué absent)"
        elif "partial" in statuses or err > 0:
            headline = "Scan partiel (livres des dossiers inaccessibles préservés)"
        else:
            headline = "Terminé"

        preserved_note = f", {preserved} préservé(s)" if preserved > 0 else ""

        if err > 0 and collected:
            self.errors_btn.setText(f"Voir les erreurs ({err})")
            self.errors_btn.setVisible(True)
            self.status_label.setText(
                f"{headline} : {disc} détecté(s), {idx} indexé(s)/mis à jour{preserved_note}, "
                f"<a href='errors' style='color:{token('DANGER')}; font-weight:600; text-decoration:underline;'>"
                f"{err} erreur(s)</a> — cliquez pour voir le fichier concerné."
            )
        else:
            self.errors_btn.setVisible(False)
            self.status_label.setText(
                f"{headline} : {disc} détecté(s), {idx} indexé(s)/mis à jour{preserved_note}, 0 erreur."
            )

        self.index_updated.emit()

    def _on_status_link_clicked(self, link: str) -> None:
        if link == "errors":
            self.show_errors_dialog()

    def show_errors_dialog(self) -> None:
        if not self._last_errors:
            return
        dialog = ScanErrorsDialog(self._last_errors, parent=self)
        dialog.exec()

    def _on_failed(self, error_msg: str) -> None:
        self.start_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.stop_btn.setEnabled(False)
        self._last_errors = [ScanError(file_path="", message=error_msg, stage="indexing")]
        self.errors_btn.setText("Voir l'erreur")
        self.errors_btn.setVisible(True)
        self.status_label.setText(
            f"Erreur d'indexation : "
            f"<a href='errors' style='color:{token('DANGER')}; font-weight:600; text-decoration:underline;'>"
            f"{html.escape(error_msg)}</a>"
        )
