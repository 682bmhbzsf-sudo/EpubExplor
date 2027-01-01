"""Vue Favoris : passages sauvegardés avec accès direct au chapitre."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..database import DatabaseManager
from ..export import EXPORT_FORMATS, export_favorites
from .widgets import set_button_icon


class FavoritesView(QWidget):
    open_chapter_requested = Signal(int, int)

    def __init__(self, db: DatabaseManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.db = db
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        header = QLabel("Favoris")
        header.setProperty("role", "h1")
        layout.addWidget(header)

        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget, 1)

        buttons = QHBoxLayout()
        open_btn = QPushButton("Ouvrir le passage")
        open_btn.setObjectName("PrimaryButton")
        open_btn.clicked.connect(self._open_selected)
        buttons.addWidget(open_btn)

        del_btn = QPushButton("Supprimer")
        del_btn.clicked.connect(self._delete_selected)
        buttons.addWidget(del_btn)
        buttons.addStretch(1)
        self.export_btn = QPushButton("Exporter…")
        set_button_icon(self.export_btn, "export")
        self.export_btn.setToolTip("Enregistrer tous les passages favoris en Markdown, CSV ou JSON")
        self.export_btn.clicked.connect(self._export)
        buttons.addWidget(self.export_btn)
        layout.addLayout(buttons)

    def refresh(self) -> None:
        self.list_widget.clear()
        for fav in self.db.list_favorites():
            label = f"{fav['book_title']} — {fav.get('chapter_title') or 'Chapitre'}\n« {fav['passage'][:180]} »"
            item = QListWidgetItem(label)
            item.setData(256, fav)
            self.list_widget.addItem(item)

    def _export(self) -> None:
        rows = self.db.list_favorites()
        if not rows:
            QMessageBox.information(self, "Exporter les favoris", "Aucun passage favori à exporter.")
            return
        filters = ";;".join(EXPORT_FORMATS.values())
        default = str(Path.home() / "favoris-epub-explorer.md")
        path, chosen = QFileDialog.getSaveFileName(self, "Exporter les favoris", default, filters)
        if not path:
            return
        fmt = Path(path).suffix.lower().lstrip(".")
        if fmt not in EXPORT_FORMATS:
            fmt = next((k for k, v in EXPORT_FORMATS.items() if v == chosen), "md")
            path = f"{path}.{fmt}"
        try:
            Path(path).write_text(export_favorites(rows, fmt), encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, "Export impossible", str(exc))
            return
        QMessageBox.information(self, "Favoris exportés", f"{len(rows)} passage(s) enregistré(s) dans :\n{path}")

    def _open_selected(self) -> None:
        item = self.list_widget.currentItem()
        if item:
            fav = item.data(256)
            self.open_chapter_requested.emit(int(fav["book_id"]), int(fav["chapter_id"] or 0))

    def _delete_selected(self) -> None:
        item = self.list_widget.currentItem()
        if item:
            fav = item.data(256)
            self.db.remove_favorite(int(fav["id"]))
            self.refresh()
