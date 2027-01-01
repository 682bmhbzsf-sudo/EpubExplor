"""Fenêtre principale redimensionnable PySide6 d'EPUB Explorer."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..config import AppConfig, ConfigManager
from ..database import DatabaseManager
from .favorites_view import FavoritesView
from .history_view import HistoryView
from .icons import app_icon, icon
from .library_view import LibraryView
from .reader_widget import ReaderWidget
from .scanner_view import ScannerView
from .search_view import SearchView
from .settings_view import SettingsView
from .theme import ACCENT, ICON_MUTED
from .workspace_view import PANE_LIBRARY, PANE_READER, PANE_RESULTS, WorkspaceView

# Entrées de navigation → (page du QStackedWidget, zone de l'espace de travail à mettre en avant)
# Recherche, Bibliothèque et Lecteur partagent un même espace de travail à trois zones simultanées.
NAV_LABELS = [
    "Recherche",
    "Bibliothèque",
    "Disques et indexation",
    "Lecteur",
    "Favoris",
    "Historique",
    "Paramètres",
]
NAV_ICONS = ["search", "library", "drive", "book-open", "star", "history", "settings"]
NAV_ROW_SEARCH, NAV_ROW_LIBRARY, NAV_ROW_SCANNER, NAV_ROW_READER, NAV_ROW_FAVORITES, NAV_ROW_HISTORY, NAV_ROW_SETTINGS = range(7)
_WORKSPACE_PANE_FOR_ROW = {NAV_ROW_SEARCH: PANE_RESULTS, NAV_ROW_LIBRARY: PANE_LIBRARY, NAV_ROW_READER: PANE_READER}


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
        self.sidebar.setFixedWidth(224)
        sb_layout = QVBoxLayout(self.sidebar)
        sb_layout.setContentsMargins(12, 16, 12, 14)
        sb_layout.setSpacing(14)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 0, 0, 0)
        brand_row.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(QSize(32, 32)))
        logo.setFixedSize(32, 32)
        brand_row.addWidget(logo)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        brand = QLabel("EPUB Explorer")
        brand.setObjectName("SidebarTitle")
        brand_text.addWidget(brand)
        tagline = QLabel("Bibliothèque locale")
        tagline.setObjectName("SidebarSubtitle")
        brand_text.addWidget(tagline)
        brand_row.addLayout(brand_text, 1)
        sb_layout.addLayout(brand_row)

        self.nav = QListWidget()
        self.nav.setObjectName("NavList")
        self.nav.setIconSize(QSize(18, 18))
        for label, icon_name in zip(NAV_LABELS, NAV_ICONS):
            item = QListWidgetItem(icon(icon_name, ICON_MUTED, active_color=ACCENT), label)
            self.nav.addItem(item)
        self.nav.currentRowChanged.connect(self._on_nav_changed)
        sb_layout.addWidget(self.nav, 1)

        footer = QLabel(f"Version {__version__} · 100 % hors ligne")
        footer.setObjectName("SidebarFooter")
        footer.setContentsMargins(8, 0, 0, 0)
        sb_layout.addWidget(footer)

        self.stack = QStackedWidget()
        self.search_view = SearchView(db)
        self.library_view = LibraryView(db)
        self.scanner_view = ScannerView(db, config)
        self.reader_view = ReaderWidget(db, config=config, config_manager=config_manager)
        self.favorites_view = FavoritesView(db)
        self.history_view = HistoryView(db)
        self.settings_view = SettingsView(db, config, config_manager)

        # Bibliothèque | Résultats | Lecteur affichés simultanément (mêmes instances, aucune duplication)
        self.workspace = WorkspaceView(self.library_view, self.search_view, self.reader_view)
        self._page_for_row = {
            NAV_ROW_SEARCH: self.workspace,
            NAV_ROW_LIBRARY: self.workspace,
            NAV_ROW_SCANNER: self.scanner_view,
            NAV_ROW_READER: self.workspace,
            NAV_ROW_FAVORITES: self.favorites_view,
            NAV_ROW_HISTORY: self.history_view,
            NAV_ROW_SETTINGS: self.settings_view,
        }
        for view in [
            self.workspace,
            self.scanner_view,
            self.favorites_view,
            self.history_view,
            self.settings_view,
        ]:
            self.stack.addWidget(view)

        # Signaux croisés
        self.search_view.open_chapter_requested.connect(self._open_chapter_in_reader)
        self.search_view.favorite_added.connect(self.favorites_view.refresh)
        self.search_view.occurrence_selected.connect(self.reader_view.reveal_occurrence)
        self.library_view.open_book_requested.connect(lambda bid: self._open_chapter_in_reader(bid, 0, ""))
        self.library_view.library_changed.connect(self.search_view.refresh_books_filter)
        self.scanner_view.index_updated.connect(self._refresh_all)
        self.favorites_view.open_chapter_requested.connect(lambda bid, cid: self._open_chapter_in_reader(bid, cid, ""))
        self.history_view.open_book_requested.connect(lambda bid, cid: self._open_chapter_in_reader(bid, cid, ""))
        self.reader_view.favorite_requested.connect(self._add_favorite_from_reader)
        self.settings_view.voices_changed.connect(self.reader_view.refresh_voices)
        self.reader_view.fullscreen_toggled.connect(self._on_fullscreen_toggle)

        layout.addWidget(self.sidebar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.nav.setCurrentRow(0)
        self.search_view.refresh_books_filter()

    def _on_nav_changed(self, row: int) -> None:
        page = self._page_for_row.get(row)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        if row in _WORKSPACE_PANE_FOR_ROW:
            self.workspace.focus_pane(_WORKSPACE_PANE_FOR_ROW[row])
        if row == NAV_ROW_SEARCH:
            self.search_view.refresh_books_filter()
        elif row == NAV_ROW_LIBRARY:
            self.library_view.refresh()
        elif row == NAV_ROW_FAVORITES:
            self.favorites_view.refresh()
        elif row == NAV_ROW_HISTORY:
            self.history_view.refresh()

    def _open_chapter_in_reader(self, book_id: int, chapter_id: int, query: str) -> None:
        if self.stack.currentWidget() is not self.workspace:
            # Depuis Favoris / Historique : revenir à l'espace de travail, zone Lecteur
            self.nav.setCurrentRow(NAV_ROW_READER)
        else:
            # Déjà dans l'espace de travail : les trois zones restent affichées, aucun changement d'écran
            self.workspace.set_pane_visible(PANE_READER, True)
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
        # Plein écran : le lecteur occupe tout l'espace de travail, puis la disposition est restaurée
        self.workspace.set_reader_maximized(active)
        if active:
            self.showFullScreen()
        else:
            self.showNormal()

    def closeEvent(self, event: object) -> None:  # type: ignore[override]
        self.settings_view.shutdown()
        super().closeEvent(event)  # type: ignore[arg-type]
