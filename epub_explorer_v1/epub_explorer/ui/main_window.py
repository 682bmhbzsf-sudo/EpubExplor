"""Fenêtre principale redimensionnable PySide6 d'EPUB Explorer."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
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
from .theme import apply_theme, token
from .widgets import refresh_icons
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
# Raccourcis clavier : (touches, description) — affichés par F1 et dans les Paramètres
SHORTCUTS = [
    ("Ctrl+K", "Recherche plein texte dans la bibliothèque"),
    ("Ctrl+F", "Rechercher dans le livre ouvert"),
    ("← / →", "Chapitre précédent / suivant (hors champ de saisie et liste)"),
    ("Alt+← / Alt+→", "Chapitre précédent / suivant (partout)"),
    ("Espace", "Lecture à voix haute : lire / pause (hors champ de saisie)"),
    ("Échap", "Arrêter la lecture à voix haute, quitter le plein écran"),
    ("F11", "Plein écran du lecteur"),
    ("Ctrl++ / Ctrl+-", "Agrandir / réduire le texte"),
    ("Ctrl+1 / Ctrl+2 / Ctrl+3", "Afficher la Bibliothèque / les Résultats / le Lecteur"),
    ("Ctrl+,", "Paramètres"),
    ("F1", "Liste des raccourcis clavier"),
]
# Sous cette largeur, la barre latérale ne garde que ses icônes (écrans de 1024 px)
COMPACT_SIDEBAR_BELOW = 1180
SIDEBAR_WIDTH = 224
SIDEBAR_COMPACT_WIDTH = 60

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
        self._brand_row = brand_row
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
        self._brand_labels = [brand, tagline]
        sb_layout.addLayout(brand_row)

        self.nav = QListWidget()
        self.nav.setObjectName("NavList")
        self.nav.setIconSize(QSize(18, 18))
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for label, icon_name in zip(NAV_LABELS, NAV_ICONS):
            item = QListWidgetItem(label)
            item.setToolTip(label)
            self.nav.addItem(item)
        self._refresh_nav_icons()
        self.nav.currentRowChanged.connect(self._on_nav_changed)
        sb_layout.addWidget(self.nav, 1)

        footer = QLabel(f"Version {__version__} · 100 % hors ligne")
        self._sidebar_footer = footer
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
        self.settings_view.theme_changed.connect(self.apply_ui_theme)
        self.settings_view.shortcuts_requested.connect(self.show_shortcuts)
        self.reader_view.fullscreen_toggled.connect(self._on_fullscreen_toggle)

        layout.addWidget(self.sidebar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.nav.setCurrentRow(0)
        self.search_view.refresh_books_filter()

        self._sidebar_compact = False
        # Largeur minimale de la fenêtre = celle du mode compact. Sans cela, Qt bornerait
        # un redimensionnement à la largeur minimale de la barre complète (≈ 1045 px) avant
        # que resizeEvent ne passe la barre en mode compact.
        self._set_sidebar_compact(True)
        self.centralWidget().setMinimumWidth(self.centralWidget().minimumSizeHint().width())
        self._set_sidebar_compact(False)
        # Petit écran : barre latérale compacte dès le départ
        screen = self.screen()
        if screen is not None and screen.availableGeometry().width() < COMPACT_SIDEBAR_BELOW:
            self._set_sidebar_compact(True)
        self.workspace.restore_layout_state(self.config.workspace_state)
        self._install_shortcuts()
        # Thème « Système » : suivre le passage clair / sombre du bureau
        try:
            QGuiApplication.styleHints().colorSchemeChanged.connect(self._on_system_scheme_changed)
        except AttributeError:  # Qt < 6.5
            pass

    # ── Thème ─────────────────────────────────────────────────────────────────

    def _refresh_nav_icons(self) -> None:
        for row, icon_name in enumerate(NAV_ICONS):
            item = self.nav.item(row)
            if item is not None:
                item.setIcon(icon(icon_name, token("ICON_MUTED"), active_color=token("ACCENT_FG")))

    def apply_ui_theme(self, setting: str) -> None:
        """Applique le thème Clair / Sombre / Système sans redémarrer, et le mémorise."""
        if setting not in {"system", "light", "dark"}:
            return
        if self.config.ui_theme != setting:
            self.config.ui_theme = setting
            self.config_manager.save(self.config)
        apply_theme(QApplication.instance(), setting)
        self._refresh_nav_icons()
        refresh_icons(self)
        self.reader_view.apply_ui_theme()

    def _on_system_scheme_changed(self, *_args: object) -> None:
        if self.config.ui_theme == "system":
            self.apply_ui_theme("system")

    # ── Barre latérale compacte ───────────────────────────────────────────────

    def _set_sidebar_compact(self, compact: bool) -> None:
        if compact == self._sidebar_compact:
            return
        self._sidebar_compact = compact
        self.sidebar.setFixedWidth(SIDEBAR_COMPACT_WIDTH if compact else SIDEBAR_WIDTH)
        margins = (8, 16, 8, 14) if compact else (12, 16, 12, 14)
        self.sidebar.layout().setContentsMargins(*margins)
        for label in self._brand_labels:
            label.setVisible(not compact)
        self._sidebar_footer.setVisible(not compact)
        for row, label in enumerate(NAV_LABELS):
            item = self.nav.item(row)
            if item is not None:
                item.setText("" if compact else label)

    def resizeEvent(self, event: object) -> None:  # type: ignore[override]
        super().resizeEvent(event)  # type: ignore[arg-type]
        if not self.isFullScreen():
            self._set_sidebar_compact(self.width() < COMPACT_SIDEBAR_BELOW)

    # ── Raccourcis clavier ────────────────────────────────────────────────────

    def _install_shortcuts(self) -> None:
        def add(keys, slot) -> None:
            for key in keys if isinstance(keys, (list, tuple)) else [keys]:
                shortcut = QShortcut(QKeySequence(key), self)
                shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
                shortcut.activated.connect(slot)

        add("Ctrl+K", self._shortcut_search)
        add("Ctrl+F", self._shortcut_find_in_book)
        add("Alt+Left", self.reader_view.prev_chapter)
        add("Alt+Right", self.reader_view.next_chapter)
        add("F11", self._shortcut_fullscreen)
        add(["Ctrl++", "Ctrl+=", "Ctrl+Shift+="], lambda: self.reader_view.change_font_size(1))
        add("Ctrl+-", lambda: self.reader_view.change_font_size(-1))
        add("Ctrl+1", lambda: self._show_pane(PANE_LIBRARY))
        add("Ctrl+2", lambda: self._show_pane(PANE_RESULTS))
        add("Ctrl+3", lambda: self._show_pane(PANE_READER))
        add("Ctrl+,", lambda: self.nav.setCurrentRow(NAV_ROW_SETTINGS))
        add("F1", self.show_shortcuts)

    def _show_pane(self, pane: int) -> None:
        if self.stack.currentWidget() is not self.workspace:
            self.stack.setCurrentWidget(self.workspace)
        self.workspace.focus_pane(pane)

    def _shortcut_search(self) -> None:
        self.nav.setCurrentRow(NAV_ROW_SEARCH)
        self.search_view.query_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search_view.query_input.selectAll()

    def _shortcut_find_in_book(self) -> None:
        if not self.reader_view.has_book():
            self._shortcut_search()
            return
        self._show_pane(PANE_READER)
        self.reader_view.focus_book_search()

    def _shortcut_fullscreen(self) -> None:
        if self.reader_view.has_book() or self.reader_view.is_fullscreen():
            self.reader_view.toggle_fullscreen()

    def _reader_keys_available(self) -> bool:
        if self.stack.currentWidget() is not self.workspace or not self.reader_view.has_book():
            return False
        return self.workspace.is_pane_visible(PANE_READER)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        """
        Touches seules (←, →, Espace, Échap) : elles n'arrivent ici que si le widget qui a le
        focus ne les a pas consommées — un champ de saisie, une liste ou un bouton les garde.
        """
        if not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            key = event.key()
            if key == Qt.Key.Key_Escape and self.reader_view.is_fullscreen():
                self.reader_view.toggle_fullscreen()
                return
            if self._reader_keys_available():
                if key == Qt.Key.Key_Left:
                    self.reader_view.prev_chapter()
                    return
                if key == Qt.Key.Key_Right:
                    self.reader_view.next_chapter()
                    return
                if key == Qt.Key.Key_Space:
                    self.reader_view.toggle_play_pause()
                    return
                if key == Qt.Key.Key_Escape:
                    self.reader_view.stop_reading()
                    return
        super().keyPressEvent(event)

    def show_shortcuts(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Raccourcis clavier")
        layout = QVBoxLayout(dialog)
        title = QLabel("Raccourcis clavier")
        title.setProperty("role", "h2")
        layout.addWidget(title)
        rows = "".join(
            f"<tr><td style='padding:4px 18px 4px 0'><b>{keys}</b></td><td style='padding:4px 0'>{desc}</td></tr>"
            for keys, desc in SHORTCUTS
        )
        table = QLabel(f"<table>{rows}</table>")
        table.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec()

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
        state = self.workspace.layout_state()
        if state and state != self.config.workspace_state:
            self.config.workspace_state = state
            try:
                self.config_manager.save(self.config)
            except OSError:
                pass
        super().closeEvent(event)  # type: ignore[arg-type]
