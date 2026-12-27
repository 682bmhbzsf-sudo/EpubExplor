"""Vue Favoris : passages sauvegardés avec accès direct au chapitre."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..database import DatabaseManager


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
        header.setStyleSheet("font-size: 20px; font-weight: 700;")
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
        layout.addLayout(buttons)

    def refresh(self) -> None:
        self.list_widget.clear()
        for fav in self.db.list_favorites():
            label = f"{fav['book_title']} — {fav.get('chapter_title') or 'Chapitre'}\n« {fav['passage'][:180]} »"
            item = QListWidgetItem(label)
            item.setData(256, fav)
            self.list_widget.addItem(item)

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
