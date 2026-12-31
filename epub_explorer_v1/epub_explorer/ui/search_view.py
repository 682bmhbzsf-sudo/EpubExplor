"""Vue principale de recherche plein texte FTS5."""

from __future__ import annotations

import html
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig
from ..database import DatabaseManager
from ..models import SearchHit, SearchQuery
from ..search_engine import SearchEngine, compile_fts_query
from ..semantic_search import HybridSearchEngine, create_default_semantic_backend
from ..text_processor import find_chapter_occurrences
from .flow_layout import FlowLayout, flow_widget


class SearchView(QWidget):
    open_chapter_requested = Signal(int, int, str)  # book_id, chapter_id, query
    favorite_added = Signal()
    # Occurrence affichée dans une carte (index 0-based) : permet au lecteur voisin de s'y positionner
    occurrence_selected = Signal(int, int, int)  # book_id, chapter_id, occurrence_index

    def __init__(self, db: DatabaseManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.db = db
        self.engine = SearchEngine(db)
        cfg = AppConfig()
        self.semantic_backend = create_default_semantic_backend(
            db,
            model_name=cfg.semantic_model_name,
            local_files_only=cfg.semantic_local_only,
        )
        self.hybrid_engine = HybridSearchEngine(
            db,
            fts_engine=self.engine,
            semantic_backend=self.semantic_backend,
        )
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

        self.engine_combo = QComboBox()
        self.engine_combo.addItem("Mots-clés (FTS5)", "fts5")
        self.engine_combo.addItem("Hybride (RRF)", "hybrid")
        self.engine_combo.addItem("Sémantique local", "semantic")

        self.search_btn = QPushButton("Rechercher")
        self.search_btn.setObjectName("PrimaryButton")
        self.search_btn.clicked.connect(lambda: self.run_search(page=1))
        bar.addWidget(self.search_btn)
        layout.addLayout(bar)

        filters = FlowLayout()
        filters.addWidget(self.mode_combo)
        filters.addWidget(self.engine_combo)
        self.author_input = QLineEdit()
        self.author_input.setPlaceholderText("Filtrer par auteur…")
        filters.addWidget(self.author_input)

        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Filtrer par titre…")
        filters.addWidget(self.title_input)

        self.book_combo = QComboBox()
        self.book_combo.addItem("Toute la bibliothèque", None)
        filters.addWidget(self.book_combo)

        self.status_combo = QComboBox()
        self.status_combo.addItem("Tous statuts", "")
        self.status_combo.addItem("En cours", "in_progress")
        self.status_combo.addItem("Terminés", "finished")
        self.status_combo.addItem("Favoris", "favorites")
        self.status_combo.addItem("Non lus", "unread")
        self.status_combo.addItem("Absents", "missing")
        filters.addWidget(self.status_combo)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Tri : Pertinence", "relevance")
        self.sort_combo.addItem("Tri : Titre", "title")
        self.sort_combo.addItem("Tri : Date", "date")
        self.sort_combo.addItem("Tri : Occurrences (page)", "occurrences")
        filters.addWidget(self.sort_combo)

        self.group_checkbox = QCheckBox("Regrouper par livre")
        filters.addWidget(self.group_checkbox)
        layout.addWidget(flow_widget(filters))
        self.book_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.book_combo.setMinimumContentsLength(18)

        self.summary_label = QLabel("Saisissez une requête pour rechercher dans tous vos chapitres indexés.")
        self.summary_label.setStyleSheet("color: #5E6570;")
        self.summary_label.setWordWrap(True)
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

        pager = FlowLayout()
        self.prev_page_btn = QPushButton("Page précédente")
        self.prev_page_btn.clicked.connect(lambda: self.run_search(page=max(1, self._current_page - 1)))
        self.page_info_label = QLabel("Page 1")
        self.next_page_btn = QPushButton("Page suivante")
        self.next_page_btn.clicked.connect(lambda: self.run_search(page=self._current_page + 1))
        pager.addWidget(self.prev_page_btn)
        pager.addWidget(self.page_info_label)
        pager.addWidget(self.next_page_btn)
        layout.addWidget(flow_widget(pager))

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

        selected_engine = str(self.engine_combo.currentData() or "fts5")
        search_query = SearchQuery(
            raw_query=raw,
            mode=str(self.mode_combo.currentData()),
            book_id=self.book_combo.currentData(),
            author_filter=self.author_input.text(),
            title_filter=self.title_input.text(),
            status_filter=str(self.status_combo.currentData() or ""),
            sort_by=str(self.sort_combo.currentData() or "relevance"),
            group_by_book=self.group_checkbox.isChecked(),
            page=page,
            page_size=self._page_size,
        )
        if selected_engine == "hybrid":
            response = self.hybrid_engine.search_hybrid(search_query)
        elif selected_engine == "semantic":
            response = self.hybrid_engine.search_semantic_only(search_query)
        else:
            response = self.engine.search(search_query)

        self._total_results = response.total_results
        self.summary_label.setText(
            f"{response.total_results} résultat(s) dans {response.total_books} livre(s) — {response.elapsed_ms:.1f} ms — moteur : {response.search_engine}"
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
        # Style limité à la carte : sans sélecteur, il s'appliquait aussi aux boutons (texte blanc sur blanc)
        card.setObjectName("HitCard")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        card.setStyleSheet("#HitCard { background: #FFFFFF; border: 1px solid #E2E5E9; border-radius: 8px; }")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(6)

        title = QLabel(f"<b>{html.escape(hit.title)}</b> — {html.escape(hit.authors or 'Auteur inconnu')}")
        title.setTextFormat(Qt.TextFormat.RichText)
        title.setWordWrap(True)
        box.addWidget(title)

        origin_map = {"hybrid": "Hybride", "semantic": "Sémantique", "fts5": "FTS5"}
        origin_text = origin_map.get(hit.origin, "FTS5")
        chap_extra = f"  ·  {hit.chapters_matched_in_book} chap. correspondants" if hit.chapters_matched_in_book > 1 else ""
        meta = QLabel(
            f"{origin_text}  ·  Chapitre {hit.chapter_order} : {hit.chapter_title}  ·  {hit.occurrence_count} occurrence(s){chap_extra}  ·  {hit.file_path}"
        )
        meta.setStyleSheet("color: #5E6570; font-size: 12px;")
        meta.setWordWrap(True)
        box.addWidget(meta)

        snippet = QLabel(hit.snippet_html)
        snippet.setTextFormat(Qt.TextFormat.RichText)
        snippet.setWordWrap(True)
        snippet.setStyleSheet("line-height: 1.5; padding: 4px 0;")
        box.addWidget(snippet)

        actions = FlowLayout()
        open_btn = QPushButton("Ouvrir le chapitre")
        open_btn.setObjectName("PrimaryButton")
        state: dict[str, object] = {"excerpt": hit.plain_excerpt, "items": None, "idx": 0}

        def _open_in_reader(_hit=hit, _q=raw_query, _st=state) -> None:
            self.open_chapter_requested.emit(_hit.book_id, _hit.chapter_id, _q)
            self.occurrence_selected.emit(_hit.book_id, _hit.chapter_id, int(_st["idx"]))

        open_btn.clicked.connect(lambda _checked=False: _open_in_reader())
        actions.addWidget(open_btn)

        copy_btn = QPushButton("Copier le passage")
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(str(state["excerpt"])))
        actions.addWidget(copy_btn)

        fav_btn = QPushButton("Ajouter aux favoris")
        fav_btn.clicked.connect(lambda: self._add_favorite(hit, str(state["excerpt"])))
        actions.addWidget(fav_btn)

        if hit.occurrence_count > 1:
            occ_prev = QPushButton("← Occ.")
            occ_pos = QLabel(f"1 / {hit.occurrence_count}")
            occ_pos.setStyleSheet("color: #1F4E5F; font-size: 12px; font-weight: 600; padding: 0 4px;")
            occ_next = QPushButton("Occ. →")

            def _step_occurrence(delta: int, _hit=hit, _q=raw_query, _mode=str(self.mode_combo.currentData()), _snippet=snippet, _lbl=occ_pos, _st=state) -> None:
                if _st["items"] is None:
                    ch = self.db.get_chapter(_hit.chapter_id)
                    _expr, terms = compile_fts_query(_q, _mode)
                    _st["items"] = find_chapter_occurrences(str((ch or {}).get("extracted_text") or ""), terms)
                items = _st["items"]
                if not items:
                    return
                next_idx = (int(_st["idx"]) + delta) % len(items)
                _st["idx"] = next_idx
                occ = items[next_idx]
                _st["excerpt"] = str(occ["plain_excerpt"])
                _snippet.setText(str(occ["snippet_html"]))
                _lbl.setText(f"{occ['index']} / {occ['total']}")
                self.occurrence_selected.emit(_hit.book_id, _hit.chapter_id, next_idx)

            occ_prev.clicked.connect(lambda: _step_occurrence(-1))
            occ_next.clicked.connect(lambda: _step_occurrence(1))
            actions.addWidget(occ_prev)
            actions.addWidget(occ_pos)
            actions.addWidget(occ_next)

        box.addWidget(flow_widget(actions))
        return card

    def _add_favorite(self, hit: SearchHit, passage: Optional[str] = None) -> None:
        self.db.add_favorite(hit.book_id, hit.chapter_id, passage or hit.plain_excerpt)
        self.favorite_added.emit()
