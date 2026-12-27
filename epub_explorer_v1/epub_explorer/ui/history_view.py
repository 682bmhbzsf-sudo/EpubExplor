"""Vue Historique de lecture."""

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


class HistoryView(QWidget):
    open_book_requested = Signal(int, int)

    def __init__(self, db: DatabaseManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.db = db
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        header = QLabel("Historique de lecture")
        header.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(header)

        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget, 1)

        row = QHBoxLayout()
        open_btn = QPushButton("Reprendre la lecture")
        open_btn.setObjectName("PrimaryButton")
        open_btn.clicked.connect(self._open_selected)
        row.addWidget(open_btn)
        row.addStretch(1)
        layout.addLayout(row)

    def refresh(self) -> None:
        self.list_widget.clear()
        for entry in self.db.list_reading_history():
            pct = int(round(float(entry["reading_position"]) * 100))
            label = (
                f"{entry['book_title']} — {entry.get('chapter_title') or 'Chapitre'}  "
                f"(position : {pct}%, ouvert le {entry['last_opened']})"
            )
            item = QListWidgetItem(label)
            item.setData(256, entry)
            self.list_widget.addItem(item)

    def _open_selected(self) -> None:
        item = self.list_widget.currentItem()
        if item:
            entry = item.data(256)
            self.open_book_requested.emit(int(entry["book_id"]), int(entry["chapter_id"] or 0))
