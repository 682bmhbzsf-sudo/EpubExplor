"""Vue Paramètres : base SQLite, sauvegardes, exclusions, intégrité, recherche sémantique."""

from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig, ConfigManager
from ..database import DatabaseManager
from ..semantic_search import create_default_semantic_backend, inspect_semantic_environment


class SettingsView(QWidget):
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
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        header = QLabel("Paramètres")
        header.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(header)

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

        excl_group = QGroupBox("Dossiers exclus du scan (un chemin par ligne)")
        excl_box = QVBoxLayout(excl_group)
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
