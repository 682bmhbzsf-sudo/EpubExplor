"""Vue Paramètres : voix de lecture, base SQLite, sauvegardes, exclusions, intégrité, recherche sémantique."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QFile
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig, ConfigManager
from ..database import DatabaseManager
from ..semantic_search import create_default_semantic_backend, inspect_semantic_environment
from ..tts_engine import find_piper_binary
from ..voice_catalog import (
    CATALOG,
    LANGUAGE_NAMES,
    USER_VOICE_DIR,
    CatalogVoice,
    DownloadCancelled,
    InstalledVoice,
    download_voice,
    installed_voices,
    is_installed,
    voice_files,
)
from .widgets import set_button_icon


class VoiceDownloadWorker(QThread):
    """Téléchargement d'une voix hors du thread de l'interface (déclenché par l'utilisateur)."""

    progress = Signal(int, int)
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, voice: CatalogVoice, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.voice = voice
        self.cancel_event = threading.Event()

    def run(self) -> None:
        try:
            path = download_voice(
                self.voice,
                progress=lambda done, total: self.progress.emit(done // 1024, total // 1024),
                cancel=self.cancel_event,
            )
        except DownloadCancelled:
            self.failed.emit("Téléchargement annulé.")
        except Exception as exc:  # réseau, disque, réponse invalide
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.succeeded.emit(str(path))


class SettingsView(QWidget):
    voices_changed = Signal()
    theme_changed = Signal(str)
    shortcuts_requested = Signal()

    def __init__(
        self,
        db: DatabaseManager,
        config: AppConfig,
        config_manager: ConfigManager,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.config = config
        self.config_manager = config_manager
        self._download_worker: Optional[VoiceDownloadWorker] = None
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName("WorkspacePane")
        scroll.setWidget(content)
        outer.addWidget(scroll)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        header = QLabel("Paramètres")
        header.setProperty("role", "h1")
        layout.addWidget(header)

        layout.addWidget(self._build_appearance_group())
        layout.addWidget(self._build_voices_group())

        db_group = QGroupBox("Base de données SQLite")
        db_box = QVBoxLayout(db_group)
        self.db_path_input = QLineEdit(self.config.db_path)
        self.db_path_input.setReadOnly(True)
        db_box.addWidget(self.db_path_input)

        db_actions = QHBoxLayout()
        check_btn = QPushButton("Vérifier l'intégrité")
        check_btn.clicked.connect(self._check_integrity)
        db_actions.addWidget(check_btn)

        backup_btn = QPushButton("Sauvegarder la base…")
        backup_btn.clicked.connect(self._backup_db)
        db_actions.addWidget(backup_btn)

        rebuild_btn = QPushButton("Reconstruire l'index FTS5")
        rebuild_btn.clicked.connect(self._rebuild_fts)
        db_actions.addWidget(rebuild_btn)
        db_actions.addStretch(1)
        db_box.addLayout(db_actions)
        layout.addWidget(db_group)

        excl_group = QGroupBox("Scan des dossiers")
        excl_box = QVBoxLayout(excl_group)
        self.symlinks_check = QCheckBox("Suivre les liens symboliques (dossiers et fichiers)")
        self.symlinks_check.setToolTip(
            "Désactivé par défaut. Activé, un lien vers un dossier est parcouru comme un vrai dossier ; "
            "les boucles sont détectées et chaque dossier n'est visité qu'une fois."
        )
        self.symlinks_check.setChecked(bool(self.config.follow_symlinks))
        self.symlinks_check.toggled.connect(self._on_symlinks_toggled)
        excl_box.addWidget(self.symlinks_check)
        excl_label = QLabel("Dossiers exclus du scan (un chemin par ligne)")
        excl_label.setProperty("role", "muted")
        excl_box.addWidget(excl_label)
        self.excl_edit = QPlainTextEdit("\n".join(self.config.excluded_paths))
        self.excl_edit.setMaximumHeight(130)
        excl_box.addWidget(self.excl_edit)
        save_btn = QPushButton("Enregistrer les exclusions")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._save_exclusions)
        excl_box.addWidget(save_btn)
        layout.addWidget(excl_group)

        sem_group = QGroupBox("Recherche sémantique locale (optionnelle)")
        sem_box = QVBoxLayout(sem_group)
        self.sem_label = QLabel()
        self.sem_label.setWordWrap(True)
        sem_box.addWidget(self.sem_label)

        sem_actions = QHBoxLayout()
        self.sem_index_btn = QPushButton("Indexer par lots")
        self.sem_index_btn.clicked.connect(self._index_semantic)
        sem_actions.addWidget(self.sem_index_btn)

        self.sem_rebuild_btn = QPushButton("Reconstruire l'index vectoriel")
        self.sem_rebuild_btn.clicked.connect(self._rebuild_semantic)
        sem_actions.addWidget(self.sem_rebuild_btn)
        sem_actions.addStretch(1)
        sem_box.addLayout(sem_actions)
        layout.addWidget(sem_group)
        self._refresh_semantic_status()

        layout.addStretch(1)

    # ── Apparence ─────────────────────────────────────────────────────────────

    def _build_appearance_group(self) -> QGroupBox:
        group = QGroupBox("Apparence")
        row = QHBoxLayout(group)
        label = QLabel("Thème de l'interface")
        row.addWidget(label)
        self.theme_combo = QComboBox()
        for text, value in (("Système (suit le bureau)", "system"), ("Clair", "light"), ("Sombre", "dark")):
            self.theme_combo.addItem(text, value)
        idx = self.theme_combo.findData(self.config.ui_theme)
        self.theme_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.theme_combo.currentIndexChanged.connect(
            lambda: self.theme_changed.emit(str(self.theme_combo.currentData()))
        )
        row.addWidget(self.theme_combo)
        row.addStretch(1)
        shortcuts_btn = QPushButton("Raccourcis clavier…")
        shortcuts_btn.setToolTip("Liste des raccourcis (F1)")
        shortcuts_btn.clicked.connect(self.shortcuts_requested.emit)
        row.addWidget(shortcuts_btn)
        return group

    # ── Voix de lecture (Piper) ───────────────────────────────────────────────

    def _build_voices_group(self) -> QGroupBox:
        group = QGroupBox("Voix de lecture (Piper, hors ligne)")
        box = QVBoxLayout(group)

        self.piper_status = QLabel()
        self.piper_status.setWordWrap(True)
        self.piper_status.setProperty("role", "muted")
        box.addWidget(self.piper_status)

        self.voices_table = QTableWidget(0, 5)
        self.voices_table.setHorizontalHeaderLabels(["Voix", "Langue", "Qualité", "Fréquence", "Taille"])
        self.voices_table.verticalHeader().setVisible(False)
        self.voices_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.voices_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.voices_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.voices_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, 5):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.voices_table.setMinimumHeight(170)
        self.voices_table.itemSelectionChanged.connect(self._update_voice_buttons)
        box.addWidget(self.voices_table)

        actions = QHBoxLayout()
        self.voice_delete_btn = QPushButton("Supprimer la voix…")
        set_button_icon(self.voice_delete_btn, "trash")
        self.voice_delete_btn.clicked.connect(self._delete_selected_voice)
        actions.addWidget(self.voice_delete_btn)
        open_btn = QPushButton("Ouvrir le dossier des voix")
        set_button_icon(open_btn, "folder")
        open_btn.clicked.connect(self._open_voice_folder)
        actions.addWidget(open_btn)
        refresh_btn = QPushButton("Actualiser")
        set_button_icon(refresh_btn, "refresh")
        refresh_btn.clicked.connect(self._refresh_voice_list)
        actions.addWidget(refresh_btn)
        actions.addStretch(1)
        box.addLayout(actions)

        dl_title = QLabel("Ajouter une voix recommandée")
        dl_title.setProperty("role", "h2")
        box.addWidget(dl_title)
        dl_hint = QLabel(
            "Le téléchargement n'a lieu que lorsque vous cliquez sur « Télécharger » : les deux fichiers "
            "de la voix (.onnx et .onnx.json) viennent du dépôt public rhasspy/piper-voices (Hugging Face) "
            f"et sont enregistrés dans {USER_VOICE_DIR}."
        )
        dl_hint.setWordWrap(True)
        dl_hint.setProperty("role", "caption")
        box.addWidget(dl_hint)

        dl_row = QHBoxLayout()
        self.catalog_combo = QComboBox()
        self.catalog_combo.setMinimumWidth(260)
        dl_row.addWidget(self.catalog_combo, 1)
        self.voice_download_btn = QPushButton("Télécharger")
        self.voice_download_btn.setObjectName("PrimaryButton")
        set_button_icon(self.voice_download_btn, "download", primary=True)
        self.voice_download_btn.clicked.connect(self._download_selected_voice)
        dl_row.addWidget(self.voice_download_btn)
        self.voice_cancel_btn = QPushButton("Annuler")
        self.voice_cancel_btn.setVisible(False)
        self.voice_cancel_btn.clicked.connect(self._cancel_download)
        dl_row.addWidget(self.voice_cancel_btn)
        box.addLayout(dl_row)

        self.voice_progress = QProgressBar()
        self.voice_progress.setVisible(False)
        box.addWidget(self.voice_progress)

        self.auto_lang_check = QCheckBox("Choisir la langue de lecture d'après la langue du livre")
        self.auto_lang_check.setChecked(bool(self.config.tts_auto_language))
        self.auto_lang_check.toggled.connect(self._toggle_auto_language)
        box.addWidget(self.auto_lang_check)

        self._refresh_voice_list(emit=False)
        return group

    def _installed(self) -> List[InstalledVoice]:
        return installed_voices()

    def _refresh_voice_list(self, emit: bool = True) -> None:
        piper = find_piper_binary()
        self.piper_status.setText(
            f"Moteur Piper : {piper}" if piper else
            "Moteur Piper introuvable : installez-le avec « pipx install piper-tts » (voir le README). "
            "Sans lui, les voix ci-dessous ne peuvent pas être utilisées."
        )
        self._voices = self._installed()
        self.voices_table.setRowCount(len(self._voices))
        for row, v in enumerate(self._voices):
            name = v.name + (f" · {v.speakers} locuteurs" if v.speakers > 1 else "")
            if not v.deletable:
                name += "  (partagée avec LibreLector)"
            if not v.has_config:
                name += "  ⚠ .onnx.json manquant"
            cells = [
                name,
                LANGUAGE_NAMES.get(v.lang, v.lang),
                v.tier,
                f"{v.sample_rate / 1000:g} kHz".replace(".", ","),
                f"{v.size_bytes / 1_000_000:.0f} Mo",
            ]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setToolTip(str(v.model_path))
                self.voices_table.setItem(row, col, item)

        self.catalog_combo.clear()
        missing = [c for c in CATALOG if not is_installed(c)]
        for c in missing:
            self.catalog_combo.addItem(c.label, c)
        if not missing:
            self.catalog_combo.addItem("Toutes les voix recommandées sont installées", None)
        self._update_voice_buttons()
        if emit:
            self.voices_changed.emit()

    def _selected_voice(self) -> Optional[InstalledVoice]:
        rows = self.voices_table.selectionModel().selectedRows()
        if not rows:
            return None
        row = rows[0].row()
        return self._voices[row] if 0 <= row < len(self._voices) else None

    def _update_voice_buttons(self) -> None:
        busy = self._download_worker is not None
        selected = self._selected_voice()
        self.voice_delete_btn.setEnabled(bool(selected and selected.deletable) and not busy)
        self.voice_download_btn.setEnabled(self.catalog_combo.currentData() is not None and not busy)
        self.catalog_combo.setEnabled(not busy)

    def _open_voice_folder(self) -> None:
        USER_VOICE_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(USER_VOICE_DIR)))

    def _delete_selected_voice(self) -> None:
        voice = self._selected_voice()
        if voice is None or not voice.deletable:
            return
        files = voice_files(voice.model_path)
        answer = QMessageBox.question(
            self,
            "Supprimer la voix",
            f"Placer la voix « {voice.name} » dans la corbeille ?\n\n"
            + "\n".join(str(f) for f in files)
            + "\n\nVous pourrez la restaurer depuis la corbeille ou la retélécharger.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        failed = [f for f in files if not QFile.moveToTrash(str(f))]
        if failed:
            QMessageBox.warning(
                self,
                "Suppression impossible",
                "Ces fichiers n'ont pas pu être placés dans la corbeille :\n" + "\n".join(str(f) for f in failed),
            )
        self._refresh_voice_list()

    def _download_selected_voice(self) -> None:
        voice = self.catalog_combo.currentData()
        if not isinstance(voice, CatalogVoice) or self._download_worker is not None:
            return
        worker = VoiceDownloadWorker(voice, self)
        worker.progress.connect(self._on_download_progress)
        worker.succeeded.connect(self._on_download_succeeded)
        worker.failed.connect(self._on_download_failed)
        worker.finished.connect(self._on_download_finished)
        self._download_worker = worker
        self.voice_progress.setRange(0, voice.size_mb * 1000)
        self.voice_progress.setValue(0)
        self.voice_progress.setFormat(f"{voice.name} — %p %")
        self.voice_progress.setVisible(True)
        self.voice_cancel_btn.setVisible(True)
        self._update_voice_buttons()
        worker.start()

    def _cancel_download(self) -> None:
        if self._download_worker is not None:
            self._download_worker.cancel_event.set()

    def _on_download_progress(self, done_kb: int, total_kb: int) -> None:
        self.voice_progress.setMaximum(max(1, total_kb))
        self.voice_progress.setValue(min(done_kb, total_kb))

    def _on_download_succeeded(self, path: str) -> None:
        QMessageBox.information(
            self,
            "Voix installée",
            f"La voix {Path(path).stem} est installée. Elle est disponible dans la barre audio du lecteur.",
        )

    def _on_download_failed(self, message: str) -> None:
        QMessageBox.warning(self, "Téléchargement de la voix", message)

    def _on_download_finished(self) -> None:
        if self._download_worker is not None:
            self._download_worker.deleteLater()
        self._download_worker = None
        self.voice_progress.setVisible(False)
        self.voice_cancel_btn.setVisible(False)
        self._refresh_voice_list()

    def _toggle_auto_language(self, checked: bool) -> None:
        self.config.tts_auto_language = bool(checked)
        self.config_manager.save(self.config)

    def shutdown(self) -> None:
        """Interrompt proprement un téléchargement en cours (fermeture de la fenêtre)."""
        if self._download_worker is not None:
            self._download_worker.cancel_event.set()
            self._download_worker.wait(3000)

    def _check_integrity(self) -> None:
        ok, msg = self.db.check_integrity()
        QMessageBox.information(self, "Intégrité SQLite", f"Résultat : {msg} ({'valide' if ok else 'erreur'})")

    def _backup_db(self) -> None:
        dest, _ = QFileDialog.getSaveFileName(self, "Sauvegarder la base SQLite", "library-backup.db", "SQLite (*.db)")
        if dest:
            self.db.backup_to(dest)
            QMessageBox.information(self, "Sauvegarde terminée", f"Sauvegarde créée : {dest}")

    def _rebuild_fts(self) -> None:
        count = self.db.rebuild_fts_index()
        QMessageBox.information(self, "Reconstruction FTS5", f"{count} chapitre(s) réindexé(s).")

    def _on_symlinks_toggled(self, checked: bool) -> None:
        self.config.follow_symlinks = bool(checked)
        self.config_manager.save(self.config)

    def _save_exclusions(self) -> None:
        lines = [line.strip() for line in self.excl_edit.toPlainText().splitlines() if line.strip()]
        self.config.excluded_paths = lines
        self.config_manager.save(self.config)
        QMessageBox.information(self, "Paramètres enregistrés", "Les dossiers exclus ont été sauvegardés.")

    def _refresh_semantic_status(self) -> None:
        info = inspect_semantic_environment(self.db, self.config.semantic_model_name)
        idx = info.get("index_stats", {})
        self.sem_label.setText(
            f"{info.get('description', '')}\n"
            f"Modèle : {info.get('model_name')} · "
            f"Chapitres vectorisés : {idx.get('indexed_chapters', 0)} / {idx.get('total_chapters', 0)}"
        )
        enabled = bool(info.get("available"))
        self.sem_index_btn.setEnabled(enabled)
        self.sem_rebuild_btn.setEnabled(enabled)

    def _index_semantic(self) -> None:
        backend = create_default_semantic_backend(
            self.db,
            model_name=self.config.semantic_model_name,
            local_files_only=self.config.semantic_local_only,
        )
        if not backend.is_available():
            QMessageBox.warning(self, "Recherche sémantique", backend.status_description())
            return
        res = backend.index_pending_batch(batch_size=self.config.semantic_batch_size)
        self._refresh_semantic_status()
        QMessageBox.information(self, "Indexation sémantique", f"{res.get('indexed_now', 0)} chapitre(s) vectorisé(s).")

    def _rebuild_semantic(self) -> None:
        backend = create_default_semantic_backend(
            self.db,
            model_name=self.config.semantic_model_name,
            local_files_only=self.config.semantic_local_only,
        )
        if not backend.is_available():
            QMessageBox.warning(self, "Recherche sémantique", backend.status_description())
            return
        res = backend.rebuild_index(batch_size=self.config.semantic_batch_size)
        self._refresh_semantic_status()
        QMessageBox.information(
            self,
            "Reconstruction sémantique",
            f"{res.get('cleared_previous', 0)} supprimé(s), {res.get('indexed_now', 0)} réindexé(s).",
        )
