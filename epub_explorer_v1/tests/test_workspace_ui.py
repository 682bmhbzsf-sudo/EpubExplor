"""Tests de l'anomalie P2 n°2 : espace de travail à trois zones simultanées (interface native PySide6).

Exécution hors écran (QT_QPA_PLATFORM=offscreen), sur EPUB fictifs et base SQLite temporaire.
Ces tests sont ignorés si PySide6 n'est pas installé dans l'interpréteur utilisé.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")

try:
    from PySide6.QtWidgets import QApplication, QPushButton

    HAS_PYSIDE6 = True
except Exception:  # pragma: no cover - dépend de l'environnement
    HAS_PYSIDE6 = False

if HAS_PYSIDE6:
    from epub_explorer.config import ConfigManager
    from epub_explorer.database import DatabaseManager
    from epub_explorer.indexer import LibraryIndexer
    from epub_explorer.ui.reader_widget import register_epub_url_scheme
    from sample_epubs_generator import generate_sample_library

_APP = None


def _app():
    global _APP
    if _APP is None:
        register_epub_url_scheme()
        _APP = QApplication.instance() or QApplication([])
        from epub_explorer.ui.theme import APP_STYLESHEET

        _APP.setStyleSheet(APP_STYLESHEET)
    return _APP


def _wait(predicate, timeout: float = 15.0) -> bool:
    app = _app()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    app.processEvents()
    return bool(predicate())


@unittest.skipUnless(HAS_PYSIDE6, "PySide6 indisponible : tests d'interface native ignorés")
class TestThreeZoneWorkspace(unittest.TestCase):
    populated = True

    def setUp(self) -> None:
        _app()
        from epub_explorer.ui.main_window import MainWindow

        self.tmp_dir = Path(tempfile.mkdtemp(prefix="epub_explorer_ui_test_"))
        self.db = DatabaseManager(self.tmp_dir / "ui_test.db")
        if self.populated:
            lib = self.tmp_dir / "Bibliothèque fictive"
            generate_sample_library(lib)
            LibraryIndexer(self.db).scan_and_index(lib, volume_id="vol-ui")
        cm = ConfigManager(self.tmp_dir / "settings.json")
        self.win = MainWindow(self.db, cm.load(), cm)
        self.win.resize(1280, 820)
        self.win.show()
        _wait(lambda: self.win.isVisible() and self.ws.splitter.width() > 0)
        _app().processEvents()

    def tearDown(self) -> None:
        self.win.close()
        self.win.deleteLater()
        _app().processEvents()
        self.db.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    # ── utilitaires ──────────────────────────────────────────────────────────
    @property
    def ws(self):
        return self.win.workspace

    def assert_three_zones_visible(self) -> None:
        _app().processEvents()
        sizes = self.ws.sizes()
        self.assertIs(self.win.stack.currentWidget(), self.ws)
        for idx, pane in enumerate((self.win.library_view, self.win.search_view, self.win.reader_view)):
            self.assertTrue(pane.isVisible(), f"zone {idx} non visible")
            self.assertGreater(sizes[idx], 150, f"zone {idx} trop étroite : {sizes}")
        xs = [p.mapTo(self.ws, p.rect().topLeft()).x() for p in (self.win.library_view, self.win.search_view, self.win.reader_view)]
        self.assertEqual(xs, sorted(xs), "ordre attendu : Bibliothèque | Résultats | Lecteur")

    def run_search(self, query: str) -> list:
        sv = self.win.search_view
        sv.query_input.setText(query)
        sv.run_search(page=1)
        _app().processEvents()
        return [b for b in sv.results_container.findChildren(QPushButton) if b.text() == "Ouvrir le chapitre"]

    def wait_reader_loaded(self) -> None:
        rv = self.win.reader_view
        self.assertTrue(_wait(lambda: not rv._page_loading), "chargement du chapitre trop long")

    # 1. Présence simultanée des trois zones
    def test_three_zones_simultaneous(self) -> None:
        self.assert_three_zones_visible()
        self.assertEqual(self.win.width(), 1280, "la fenêtre ne doit pas s'élargir d'elle-même")
        self.assertLessEqual(sum(self.ws.sizes()), self.ws.splitter.width())

    # 2. Sélection d'un livre depuis la bibliothèque → ouverture à droite, sans changer d'écran
    def test_select_book_from_library_opens_reader_in_place(self) -> None:
        lv = self.win.library_view
        self.assertGreater(lv.table.rowCount(), 0)
        lv.table.selectRow(1)
        book_id = lv._selected_book_id()
        lv._open_selected()
        self.wait_reader_loaded()
        self.assertEqual(self.win.reader_view._book_id, book_id)
        self.assert_three_zones_visible()

    # 3 & 4. Recherche, résultats au centre, ouverture d'un résultat dans le lecteur
    def test_search_and_open_result_in_reader(self) -> None:
        buttons = self.run_search("lumiere")
        self.assertGreater(len(buttons), 0)
        self.assert_three_zones_visible()
        buttons[0].click()
        self.wait_reader_loaded()
        rv = self.win.reader_view
        self.assertIsNotNone(rv._book_id)
        self.assertEqual(rv._highlight_query, "lumiere")
        self.assertEqual(rv.search_input.text(), "lumiere")
        self.assertIsNone(rv._pending_reveal, "l'occurrence demandée doit avoir été affichée")
        self.assert_three_zones_visible()

    # 5. Conservation du contexte : résultats et lecture préservés de part et d'autre
    def test_context_preserved_between_results_and_reader(self) -> None:
        buttons = self.run_search("lumiere")
        n_results = len(buttons)
        summary = self.win.search_view.summary_label.text()
        buttons[0].click()
        self.wait_reader_loaded()
        rv = self.win.reader_view
        book_id, chapter_id = rv._book_id, rv._current_chapter_id
        # La lecture continue (chapitre suivant) sans toucher aux résultats
        rv._next_chapter()
        self.wait_reader_loaded()
        self.assertNotEqual(rv._current_chapter_id, chapter_id)
        self.assertEqual(self.win.search_view.query_input.text(), "lumiere")
        self.assertEqual(self.win.search_view.summary_label.text(), summary)
        self.assertEqual(len([b for b in self.win.search_view.results_container.findChildren(QPushButton) if b.text() == "Ouvrir le chapitre"]), n_results)
        # La position de lecture est enregistrée pour le chapitre réellement affiché
        rv._flush_reading_position(force=True)
        saved = self.db.get_reading_position(book_id)
        self.assertEqual(int(saved["chapter_id"]), int(rv._current_chapter_id))
        # Replier/déplier les autres zones ne change ni le livre ni le chapitre du lecteur
        current = rv._current_chapter_id
        self.ws.set_pane_visible(0, False)
        self.ws.set_pane_visible(1, False)
        self.ws.set_pane_visible(0, True)
        self.ws.set_pane_visible(1, True)
        self.assertEqual((rv._book_id, rv._current_chapter_id), (book_id, current))
        self.assertEqual(self.win.search_view.query_input.text(), "lumiere")

    # 6. Repli et réouverture de chaque panneau, maximisation temporaire du lecteur
    def test_fold_unfold_and_maximize(self) -> None:
        self.run_search("lumiere")
        before = self.ws.sizes()
        for idx in (0, 1):
            self.ws.set_pane_visible(idx, False)
            _app().processEvents()
            sizes = self.ws.sizes()
            self.assertFalse(self.ws.is_pane_visible(idx))
            self.assertEqual(sizes[idx], 0)
            self.assertGreater(sizes[2], before[2], "l'espace libéré revient au lecteur")
            self.assertFalse(self.ws.toggle_buttons[idx].isChecked())
            self.ws.toggle_buttons[idx].setChecked(True)  # réouverture par le bouton
            _app().processEvents()
            self.assertTrue(self.ws.is_pane_visible(idx))
            self.assertAlmostEqual(self.ws.sizes()[idx], before[idx], delta=12)
        # Le lecteur ne peut pas être replié (il reste toujours affiché)
        self.ws.set_pane_visible(2, False)
        self.assertTrue(self.ws.is_pane_visible(2))
        # Maximiser puis restaurer à l'identique, contenu des zones conservé
        self.ws.maximize_btn.setChecked(True)
        _app().processEvents()
        self.assertTrue(self.ws.is_reader_maximized())
        self.assertEqual(self.ws.sizes()[:2], [0, 0])
        self.ws.maximize_btn.setChecked(False)
        _app().processEvents()
        self.assert_three_zones_visible()
        self.assertEqual(self.win.search_view.query_input.text(), "lumiere")
        # Réinitialisation
        self.ws.set_pane_visible(0, False)
        self.ws.reset_layout()
        self.assert_three_zones_visible()

    def test_reader_fullscreen_maximizes_and_restores_layout(self) -> None:
        self.ws.set_pane_visible(0, False)
        self.win._on_fullscreen_toggle(True)
        _app().processEvents()
        self.assertTrue(self.ws.is_reader_maximized())
        self.assertFalse(self.ws.is_pane_visible(1))
        self.win._on_fullscreen_toggle(False)
        _app().processEvents()
        self.assertFalse(self.ws.is_pane_visible(0), "la zone repliée avant le plein écran reste repliée")
        self.assertTrue(self.ws.is_pane_visible(1))

    # 7. Redimensionnement des séparateurs et de la fenêtre
    def test_resizable_splitters_and_window(self) -> None:
        total = sum(self.ws.sizes())
        self.ws.splitter.setSizes([300, 300, total - 600])
        _app().processEvents()
        sizes = self.ws.sizes()
        self.assertAlmostEqual(sizes[0], 300, delta=30)
        self.assertAlmostEqual(sizes[1], 300, delta=30)
        handle = self.ws.splitter.handle(1)
        self.assertTrue(handle.isVisible())
        # Fenêtre réduite (écran 1024 × 700) : les trois zones restent accessibles.
        # Partir de la barre latérale complète (grand écran), comme sur la CI : la fenêtre
        # doit descendre à 1024 px d'un seul redimensionnement et passer en mode compact.
        self.win._set_sidebar_compact(False)
        _app().processEvents()
        self.win.resize(1024, 700)
        _app().processEvents()
        self.assertLessEqual(self.win.width(), 1024)
        self.assertTrue(self.win._sidebar_compact)
        self.assert_three_zones_visible()
        self.win.resize(1600, 900)
        _app().processEvents()
        self.assert_three_zones_visible()

    def test_library_compact_mode_keeps_all_filters_reachable(self) -> None:
        lv = self.win.library_view
        self.ws.splitter.setSizes([260, 380, sum(self.ws.sizes()) - 640])
        _app().processEvents()
        self.assertTrue(lv._compact)
        self.assertTrue(lv.table.isColumnHidden(2))
        self.assertFalse(lv._advanced_filters.isVisible())
        lv.filters_toggle_btn.setChecked(True)
        _app().processEvents()
        self.assertTrue(lv.volume_combo.isVisible() and lv.lang_combo.isVisible() and lv.duplicates_checkbox.isVisible())
        self.ws.set_pane_visible(1, False)
        self.ws.splitter.setSizes([700, 0, sum(self.ws.sizes()) - 700])
        _app().processEvents()
        self.assertFalse(lv._compact)
        self.assertFalse(lv.table.isColumnHidden(2))
        self.assertTrue(lv._advanced_filters.isVisible())

    # 8. Non-régression de la navigation latérale existante
    def test_sidebar_navigation_non_regression(self) -> None:
        nav = self.win.nav
        self.assertEqual(nav.count(), 7)
        nav.setCurrentRow(2)
        self.assertIs(self.win.stack.currentWidget(), self.win.scanner_view)
        nav.setCurrentRow(1)
        self.assert_three_zones_visible()
        self.ws.set_pane_visible(1, False)
        nav.setCurrentRow(0)  # « Recherche » rouvre la zone Résultats
        self.assert_three_zones_visible()
        nav.setCurrentRow(6)
        self.assertIs(self.win.stack.currentWidget(), self.win.settings_view)
        nav.setCurrentRow(5)
        self.assertIs(self.win.stack.currentWidget(), self.win.history_view)
        # Depuis Favoris : ouverture d'un passage → retour à l'espace de travail, zone Lecteur
        book_id = int(self.db.list_books()[0]["id"])
        chapter_id = int(self.db.get_book_by_id(book_id)["chapters"][0]["id"])
        nav.setCurrentRow(4)
        self.win.favorites_view.open_chapter_requested.emit(book_id, chapter_id)
        self.wait_reader_loaded()
        self.assertEqual(nav.currentRow(), 3)
        self.assertEqual(self.win.reader_view._book_id, book_id)
        self.assert_three_zones_visible()


    # 10. Thème Clair / Sombre appliqué sans redémarrage, et mémorisé
    def test_theme_switch_live_and_saved(self) -> None:
        from epub_explorer.ui import theme

        self.win.apply_ui_theme("dark")
        _app().processEvents()
        self.assertEqual(theme.current_mode(), "dark")
        self.assertIn(theme.DARK["BG"], _app().styleSheet())
        self.assertEqual(self.win.config_manager.load().ui_theme, "dark")
        self.assertEqual(theme.resolve_mode("light"), "light")
        self.assertIn(theme.resolve_mode("system"), {"light", "dark"})
        self.win.apply_ui_theme("light")
        self.assertEqual(theme.current_mode(), "light")
        self.assertIn(theme.LIGHT["BG"], _app().styleSheet())

    # 11. Disposition des zones mémorisée d'une session à l'autre
    def test_workspace_layout_state_round_trip(self) -> None:
        from epub_explorer.ui.main_window import MainWindow

        self.ws.set_pane_visible(0, False)
        _app().processEvents()
        state = self.ws.layout_state()
        self.assertEqual(state["visible"], [False, True])
        self.assertEqual(len(state["ratios"]), 3)
        self.win.close()
        saved = self.win.config_manager.load()
        self.assertEqual(saved.workspace_state.get("visible"), [False, True])
        other = MainWindow(self.db, saved, self.win.config_manager)
        try:
            other.resize(1280, 820)
            other.show()
            _wait(lambda: other.workspace.splitter.width() > 0)
            _app().processEvents()
            self.assertFalse(other.workspace.is_pane_visible(0))
            self.assertTrue(other.workspace.is_pane_visible(1))
        finally:
            other.close()
            other.deleteLater()

    # 12. Raccourcis : ←/→ changent de chapitre, Ctrl+F va à la recherche dans le livre
    def test_keyboard_chapter_navigation(self) -> None:
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent

        lv = self.win.library_view
        lv.table.selectRow(0)
        lv._open_selected()
        self.wait_reader_loaded()
        rv = self.win.reader_view
        if len(rv._chapters) < 2:
            self.skipTest("livre d'un seul chapitre")
        start = rv._active_chapter_index
        _app().sendEvent(self.win, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier))
        self.wait_reader_loaded()
        self.assertEqual(rv._active_chapter_index, start + 1)
        _app().sendEvent(self.win, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier))
        self.wait_reader_loaded()
        self.assertEqual(rv._active_chapter_index, start)
        self.win._shortcut_find_in_book()
        self.assertTrue(rv.search_input.hasFocus() or _app().focusWidget() in (rv.search_input, None))


@unittest.skipUnless(HAS_PYSIDE6, "PySide6 indisponible : tests d'interface native ignorés")
class TestThreeZoneWorkspaceEmpty(TestThreeZoneWorkspace):
    """9. Bibliothèque vide et résultats vides."""

    populated = False

    def test_empty_library_and_results(self) -> None:
        self.assert_three_zones_visible()
        self.assertEqual(self.win.library_view.table.rowCount(), 0)
        self.assertEqual(self.run_search("introuvable"), [])
        self.assertIn("0", self.win.search_view.summary_label.text())
        self.assertEqual(self.win.reader_view._book_id, None)
        self.win.library_view._open_selected()  # aucune sélection : sans effet ni erreur
        self.assert_three_zones_visible()

    # Les tests hérités qui exigent des livres sont sans objet sur une base vide
    def test_select_book_from_library_opens_reader_in_place(self) -> None:
        self.skipTest("base vide")

    def test_search_and_open_result_in_reader(self) -> None:
        self.skipTest("base vide")

    def test_context_preserved_between_results_and_reader(self) -> None:
        self.skipTest("base vide")

    def test_sidebar_navigation_non_regression(self) -> None:
        self.skipTest("base vide")

    def test_keyboard_chapter_navigation(self) -> None:
        self.skipTest("base vide")


if __name__ == "__main__":
    unittest.main()
