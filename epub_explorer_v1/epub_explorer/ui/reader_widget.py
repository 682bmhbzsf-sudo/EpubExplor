"""Lecteur EPUB intégré sécurisé (Qt WebEngine si disponible, repli QTextBrowser).

JavaScript est désactivé, les requêtes réseau distantes sont bloquées et aucun
accès arbitraire aux fichiers locaux n'est autorisé.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..database import DatabaseManager
from ..reader_service import EpubReaderService

try:
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings  # type: ignore
    from PySide6.QtWebEngineWidgets import QWebEngineView  # type: ignore

    HAS_WEBENGINE = True
except ImportError:
    HAS_WEBENGINE = False


if HAS_WEBENGINE:
    class _SandboxedEpubPage(QWebEnginePage):
        """Bloque toute navigation externe et toute requête hors data:."""

        def acceptNavigationRequest(self, url: QUrl, nav_type: object, is_main_frame: bool) -> bool:
            scheme = url.scheme().lower()
            if scheme in {"data", "about", ""}:
                return True
            return False


class ReaderWidget(QWidget):
    """Lecteur EPUB indépendant du moteur de recherche."""

    favorite_requested = Signal(int, int, str)
    fullscreen_toggled = Signal(bool)

    def __init__(self, db: DatabaseManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.db = db
        self.service = EpubReaderService()
        self._book_id: Optional[int] = None
        self._chapters: List[Dict[str, object]] = []
        self._active_chapter_index: int = 0
        self._epub_path: Optional[str] = None
        self._font_size: int = 17
        self._theme: str = "paper"
        self._is_fullscreen: bool = False
        self._highlight_query: str = ""

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        toolbar = QHBoxLayout()
        self.title_label = QLabel("Aucun livre ouvert")
        self.title_label.setStyleSheet("font-size: 15px; font-weight: 600;")
        toolbar.addWidget(self.title_label, 1)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Rechercher dans ce livre…")
        self.search_input.setMaximumWidth(220)
        self.search_input.returnPressed.connect(self._on_in_book_search)
        toolbar.addWidget(self.search_input)

        self.prev_btn = QPushButton("Précédent")
        self.prev_btn.clicked.connect(self._prev_chapter)
        toolbar.addWidget(self.prev_btn)

        self.next_btn = QPushButton("Suivant")
        self.next_btn.clicked.connect(self._next_chapter)
        toolbar.addWidget(self.next_btn)

        self.font_spin = QSpinBox()
        self.font_spin.setRange(12, 32)
        self.font_spin.setValue(self._font_size)
        self.font_spin.setSuffix(" px")
        self.font_spin.valueChanged.connect(self._on_font_changed)
        toolbar.addWidget(self.font_spin)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Papier", "paper")
        self.theme_combo.addItem("Sépia", "sepia")
        self.theme_combo.addItem("Sombre", "dark")
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        toolbar.addWidget(self.theme_combo)

        self.fav_btn = QPushButton("Ajouter aux favoris")
        self.fav_btn.clicked.connect(self._add_current_passage_favorite)
        toolbar.addWidget(self.fav_btn)

        self.fs_btn = QPushButton("Plein écran")
        self.fs_btn.clicked.connect(self._toggle_fullscreen)
        toolbar.addWidget(self.fs_btn)
        root.addLayout(toolbar)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.toc_list = QListWidget()
        self.toc_list.setMaximumWidth(290)
        self.toc_list.currentRowChanged.connect(self._on_toc_selected)
        self.splitter.addWidget(self.toc_list)

        if HAS_WEBENGINE:
            self.web_view = QWebEngineView()
            page = _SandboxedEpubPage(self.web_view)
            settings = page.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
            self.web_view.setPage(page)
            self.text_browser = None
            self.splitter.addWidget(self.web_view)
        else:
            self.web_view = None
            self.text_browser = QTextBrowser()
            self.text_browser.setOpenExternalLinks(False)
            self.splitter.addWidget(self.text_browser)

        self.splitter.setSizes([250, 900])
        root.addWidget(self.splitter, 1)

        self.status_label = QLabel(
            "Moteur : Qt WebEngine (JavaScript désactivé)"
            if HAS_WEBENGINE
            else "Moteur : QTextBrowser (mode de repli sécurisé sans Qt WebEngine)"
        )
        self.status_label.setStyleSheet("color: #5E6570; font-size: 12px;")
        root.addWidget(self.status_label)

    def open_book(
        self,
        book_id: int,
        chapter_id: Optional[int] = None,
        highlight_query: str = "",
    ) -> None:
        book = self.db.get_book_by_id(book_id)
        if not book:
            QMessageBox.warning(self, "Livre introuvable", "Ce livre n'existe plus dans la base.")
            return

        self._book_id = book_id
        self._chapters = list(book.get("chapters") or [])
        self._highlight_query = highlight_query
        self.title_label.setText(f"{book['title']} — {book['authors'] or 'Auteur inconnu'}")

        locations = book.get("locations") or []
        available = next((l["file_path"] for l in locations if Path(l["file_path"]).exists()), None)
        self._epub_path = available

        self.toc_list.blockSignals(True)
        self.toc_list.clear()
        for ch in self._chapters:
            item = QListWidgetItem(f"{ch['chapter_order']}. {ch['chapter_title']}")
            item.setData(Qt.ItemDataRole.UserRole, ch["id"])
            self.toc_list.addItem(item)

        target_index = 0
        if chapter_id is not None:
            for idx, ch in enumerate(self._chapters):
                if int(ch["id"]) == int(chapter_id):
                    target_index = idx
                    break
        else:
            saved = self.db.get_reading_position(book_id)
            if saved and saved.get("chapter_id"):
                for idx, ch in enumerate(self._chapters):
                    if int(ch["id"]) == int(saved["chapter_id"]):
                        target_index = idx
                        break

        self._active_chapter_index = target_index
        if self._chapters:
            self.toc_list.setCurrentRow(target_index)
        self.toc_list.blockSignals(False)
        self._render_active_chapter()

    def _render_active_chapter(self) -> None:
        if not self._chapters or self._book_id is None:
            return
        ch = self._chapters[self._active_chapter_index]
        chapter_id = int(ch["id"])
        self.db.record_reading_position(self._book_id, chapter_id, 0.0)

        document_html = ""
        if self._epub_path:
            try:
                loaded = self.service.load_chapter_html(
                    self._epub_path,
                    str(ch["source_href"]),
                    font_size=self._font_size,
                    theme=self._theme,
                    highlight_query=self._highlight_query,
                )
                document_html = str(loaded["html"])
            except Exception as exc:
                self.status_label.setText(f"Lecture depuis le texte indexé (source indisponible : {exc})")

        if not document_html:
            full_ch = self.db.get_chapter(chapter_id)
            text = str((full_ch or {}).get("extracted_text") or "")
            paragraphs = "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n") if p.strip())
            document_html = (
                f"<html><body style='font-size:{self._font_size}px; line-height:1.6; padding:24px;'>"
                f"<h2>{html.escape(str(ch['chapter_title']))}</h2>{paragraphs}</body></html>"
            )

        if self.web_view is not None:
            self.web_view.setHtml(document_html, QUrl("about:blank"))
        elif self.text_browser is not None:
            self.text_browser.setHtml(document_html)

        self.prev_btn.setEnabled(self._active_chapter_index > 0)
        self.next_btn.setEnabled(self._active_chapter_index < len(self._chapters) - 1)

    def _on_toc_selected(self, row: int) -> None:
        if 0 <= row < len(self._chapters):
            self._active_chapter_index = row
            self._highlight_query = self.search_input.text().strip()
            self._render_active_chapter()

    def _prev_chapter(self) -> None:
        if self._active_chapter_index > 0:
            self.toc_list.setCurrentRow(self._active_chapter_index - 1)

    def _next_chapter(self) -> None:
        if self._active_chapter_index < len(self._chapters) - 1:
            self.toc_list.setCurrentRow(self._active_chapter_index + 1)

    def _on_font_changed(self, value: int) -> None:
        self._font_size = value
        self._render_active_chapter()

    def _on_theme_changed(self) -> None:
        self._theme = str(self.theme_combo.currentData())
        self._render_active_chapter()

    def _on_in_book_search(self) -> None:
        self._highlight_query = self.search_input.text().strip()
        self._render_active_chapter()

    def _add_current_passage_favorite(self) -> None:
        if self._book_id is None or not self._chapters:
            return
        ch = self._chapters[self._active_chapter_index]
        full = self.db.get_chapter(int(ch["id"]))
        excerpt = str((full or {}).get("extracted_text") or "")[:240]
        self.favorite_requested.emit(self._book_id, int(ch["id"]), excerpt)

    def _toggle_fullscreen(self) -> None:
        self._is_fullscreen = not self._is_fullscreen
        self.fs_btn.setText("Quitter plein écran" if self._is_fullscreen else "Plein écran")
        self.fullscreen_toggled.emit(self._is_fullscreen)
