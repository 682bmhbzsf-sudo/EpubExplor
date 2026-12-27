"""Vue principale de recherche plein texte FTS5."""

from __future__ import annotations

import html
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..database import DatabaseManager
from ..models import SearchHit, SearchQuery
from ..search_engine import SearchEngine


class SearchView(QWidget):
    open_chapter_requested = Signal(int, int, str)  # book_id, chapter_id, query
    favorite_added = Signal()

    def __init__(self, db: DatabaseManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.db = db
        self.engine = SearchEngine(db)
        self._current_page = 1
        self._page_size = 20
        self._total_results = 0
        self._last_query = ""
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        header = QLabel("Recherche plein texte")
        header.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(header)

        bar = QHBoxLayout()
        self.query_input = QLineEdit()
        self.query_input.setPlaceholderText("Rechercher un mot, une expression exacte ou AND / OR / NOT…")
        self.query_input.returnPressed.connect(lambda: self.run_search(page=1))
        bar.addWidget(self.query_input, 1)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Tous les mots", "all")
        self.mode_combo.addItem("Expression exacte", "exact")
        self.mode_combo.addItem("Au moins un mot", "any")
        self.mode_combo.addItem("Booléen (AND/OR/NOT)", "boolean")
        bar.addWidget(self.mode_combo)

        self.search_btn = QPushButton("Rechercher")
        self.search_btn.setObjectName("PrimaryButton")
        self.search_btn.clicked.connect(lambda: self.run_search(page=1))
        bar.addWidget(self.search_btn)
        layout.addLayout(bar)

        filters = QHBoxLayout()
        self.author_input = QLineEdit()
        self.author_input.setPlaceholderText("Filtrer par auteur…")
        filters.addWidget(self.author_input)

        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Filtrer par titre…")
        filters.addWidget(self.title_input)

        self.book_combo = QComboBox()
        self.book_combo.addItem("Toute la bibliothèque", None)
        filters.addWidget(self.book_combo)
        layout.addLayout(filters)

        self.summary_label = QLabel("Saisissez une requête pour rechercher dans tous vos chapitres indexés.")
        self.summary_label.setStyleSheet("color: #5E6570;")
        layout.addWidget(self.summary_label)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.results_container = QWidget()
        self.results_layout = QVBoxLayout(self.results_container)
        self.results_layout.setContentsMargins(0, 0, 0, 0)
        self.results_layout.setSpacing(10)
        self.results_layout.addStretch(1)
        self.scroll.setWidget(self.results_container)
        layout.addWidget(self.scroll, 1)

        pager = QHBoxLayout()
        self.prev_page_btn = QPushButton("Page précédente")
        self.prev_page_btn.clicked.connect(lambda: self.run_search(page=max(1, self._current_page - 1)))
        self.page_info_label = QLabel("Page 1")
        self.next_page_btn = QPushButton("Page suivante")
        self.next_page_btn.clicked.connect(lambda: self.run_search(page=self._current_page + 1))
        pager.addWidget(self.prev_page_btn)
        pager.addWidget(self.page_info_label)
        pager.addWidget(self.next_page_btn)
        pager.addStretch(1)
        layout.addLayout(pager)

    def refresh_books_filter(self) -> None:
        current = self.book_combo.currentData()
        self.book_combo.clear()
        self.book_combo.addItem("Toute la bibliothèque", None)
        for book in self.db.list_books():
            self.book_combo.addItem(book["title"], book["id"])
        idx = self.book_combo.findData(current)
        if idx >= 0:
            self.book_combo.setCurrentIndex(idx)

    def run_search(self, page: int = 1) -> None:
        raw = self.query_input.text().strip()
        self._current_page = page
        self._last_query = raw

        while self.results_layout.count() > 0:
            item = self.results_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        if not raw:
            self.summary_label.setText("Veuillez saisir un terme de recherche.")
            self.results_layout.addStretch(1)
            return

        response = self.engine.search(
            SearchQuery(
                raw_query=raw,
                mode=str(self.mode_combo.currentData()),
                book_id=self.book_combo.currentData(),
                author_filter=self.author_input.text(),
                title_filter=self.title_input.text(),
                page=page,
                page_size=self._page_size,
            )
        )
        self._total_results = response.total_results
        self.summary_label.setText(
            f"{response.total_results} résultat(s) dans {response.total_books} livre(s) — {response.elapsed_ms:.1f} ms"
        )
        total_pages = max(1, (response.total_results + self._page_size - 1) // self._page_size)
        self.page_info_label.setText(f"Page {response.page} / {total_pages}")
        self.prev_page_btn.setEnabled(response.page > 1)
        self.next_page_btn.setEnabled(response.page < total_pages)

        if response.warnings:
            warn = QLabel(" | ".join(response.warnings))
            warn.setStyleSheet("color: #B42318;")
            self.results_layout.addWidget(warn)

        for hit in response.hits:
            self.results_layout.addWidget(self._build_hit_card(hit, raw))

        if not response.hits:
            empty = QLabel("Aucun passage correspondant trouvé.")
            empty.setStyleSheet("color: #5E6570; padding: 24px;")
            self.results_layout.addWidget(empty)

        self.results_layout.addStretch(1)

    def _build_hit_card(self, hit: SearchHit, raw_query: str) -> QWidget:
        card = QWidget()
        card.setStyleSheet("background: #FFFFFF; border: 1px solid #E2E5E9; border-radius: 8px;")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(6)

        title = QLabel(f"<b>{html.escape(hit.title)}</b> — {html.escape(hit.authors or 'Auteur inconnu')}")
        title.setTextFormat(Qt.TextFormat.RichText)
        box.addWidget(title)

        meta = QLabel(
            f"Chapitre {hit.chapter_order} : {hit.chapter_title}  ·  {hit.occurrence_count} occurrence(s)  ·  {hit.file_path}"
        )
        meta.setStyleSheet("color: #5E6570; font-size: 12px;")
        meta.setWordWrap(True)
        box.addWidget(meta)

        snippet = QLabel(hit.snippet_html)
        snippet.setTextFormat(Qt.TextFormat.RichText)
        snippet.setWordWrap(True)
        snippet.setStyleSheet("line-height: 1.5; padding: 4px 0;")
        box.addWidget(snippet)

        actions = QHBoxLayout()
        open_btn = QPushButton("Ouvrir le chapitre")
        open_btn.setObjectName("PrimaryButton")
        open_btn.clicked.connect(
            lambda: self.open_chapter_requested.emit(hit.book_id, hit.chapter_id, raw_query)
        )
        actions.addWidget(open_btn)

        copy_btn = QPushButton("Copier le passage")
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(hit.plain_excerpt))
        actions.addWidget(copy_btn)

        fav_btn = QPushButton("Ajouter aux favoris")
        fav_btn.clicked.connect(lambda: self._add_favorite(hit))
        actions.addWidget(fav_btn)
        actions.addStretch(1)
        box.addLayout(actions)
        return card

    def _add_favorite(self, hit: SearchHit) -> None:
        self.db.add_favorite(hit.book_id, hit.chapter_id, hit.plain_excerpt)
        self.favorite_added.emit()
