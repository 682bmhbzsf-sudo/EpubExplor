"""Fenêtre principale redimensionnable PySide6 d'EPUB Explorer."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig, ConfigManager
from ..database import DatabaseManager
from .favorites_view import FavoritesView
from .history_view import HistoryView
from .library_view import LibraryView
from .reader_widget import ReaderWidget
from .scanner_view import ScannerView
from .search_view import SearchView
from .settings_view import SettingsView


class MainWindow(QMainWindow):
    def __init__(self, db: DatabaseManager, config: AppConfig, config_manager: ConfigManager) -> None:
        super().__init__()
        self.db = db
        self.config = config
        self.config_manager = config_manager
        self.setWindowTitle("EPUB Explorer")
        self.resize(1280, 820)

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Barre latérale
        self.sidebar = QWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(220)
        sb_layout = QVBoxLayout(self.sidebar)
        sb_layout.setContentsMargins(12, 16, 12, 16)
        sb_layout.setSpacing(12)

        brand = QLabel("EPUB Explorer")
        brand.setObjectName("SidebarTitle")
        sb_layout.addWidget(brand)

        self.nav = QListWidget()
        self.nav.setObjectName("NavList")
        for label in [
            "Recherche",
            "Bibliothèque",
            "Disques et indexation",
            "Lecteur",
            "Favoris",
            "Historique",
            "Paramètres",
        ]:
            self.nav.addItem(label)
        self.nav.currentRowChanged.connect(self._on_nav_changed)
        sb_layout.addWidget(self.nav, 1)

        self.stack = QStackedWidget()
        self.search_view = SearchView(db)
        self.library_view = LibraryView(db)
        self.scanner_view = ScannerView(db, config)
        self.reader_view = ReaderWidget(db)
        self.favorites_view = FavoritesView(db)
        self.history_view = HistoryView(db)
        self.settings_view = SettingsView(db, config, config_manager)

        for view in [
            self.search_view,
            self.library_view,
            self.scanner_view,
            self.reader_view,
            self.favorites_view,
            self.history_view,
            self.settings_view,
        ]:
            self.stack.addWidget(view)

        # Signaux croisés
        self.search_view.open_chapter_requested.connect(self._open_chapter_in_reader)
        self.search_view.favorite_added.connect(self.favorites_view.refresh)
        self.library_view.open_book_requested.connect(lambda bid: self._open_chapter_in_reader(bid, 0, ""))
        self.library_view.library_changed.connect(self.search_view.refresh_books_filter)
        self.scanner_view.index_updated.connect(self._refresh_all)
        self.favorites_view.open_chapter_requested.connect(lambda bid, cid: self._open_chapter_in_reader(bid, cid, ""))
        self.history_view.open_book_requested.connect(lambda bid, cid: self._open_chapter_in_reader(bid, cid, ""))
        self.reader_view.favorite_requested.connect(self._add_favorite_from_reader)
        self.reader_view.fullscreen_toggled.connect(self._on_fullscreen_toggle)

        layout.addWidget(self.sidebar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.nav.setCurrentRow(0)
        self.search_view.refresh_books_filter()

    def _on_nav_changed(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        if row == 0:
            self.search_view.refresh_books_filter()
        elif row == 1:
            self.library_view.refresh()
        elif row == 4:
            self.favorites_view.refresh()
        elif row == 5:
            self.history_view.refresh()

    def _open_chapter_in_reader(self, book_id: int, chapter_id: int, query: str) -> None:
        self.nav.setCurrentRow(3)
        self.reader_view.open_book(book_id, chapter_id=chapter_id or None, highlight_query=query)
        self.history_view.refresh()

    def _add_favorite_from_reader(self, book_id: int, chapter_id: int, excerpt: str) -> None:
        self.db.add_favorite(book_id, chapter_id, excerpt)
        self.favorites_view.refresh()

    def _refresh_all(self) -> None:
        self.library_view.refresh()
        self.search_view.refresh_books_filter()
        self.favorites_view.refresh()
        self.history_view.refresh()

    def _on_fullscreen_toggle(self, active: bool) -> None:
        self.sidebar.setVisible(not active)
        if active:
            self.showFullScreen()
        else:
            self.showNormal()
