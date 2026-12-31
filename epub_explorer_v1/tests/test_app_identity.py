"""Le bureau doit rattacher la fenêtre à epub-explorer.desktop (logo de l'application, pas celui de Python)."""

from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication

    HAS_PYSIDE6 = True
except Exception:  # pragma: no cover - dépend de l'environnement
    HAS_PYSIDE6 = False

PROJECT_DIR = Path(__file__).resolve().parents[1]


@unittest.skipUnless(HAS_PYSIDE6, "PySide6 indisponible")
class AppIdentityTests(unittest.TestCase):
    def test_desktop_id_and_window_icon(self) -> None:
        from epub_explorer.main import DESKTOP_ID, configure_application

        app = QApplication.instance() or QApplication([])
        configure_application(app)
        self.assertEqual(app.desktopFileName(), DESKTOP_ID)
        self.assertFalse(app.windowIcon().isNull())

    @unittest.skipUnless(
        (PROJECT_DIR / "build_deb.sh").exists(), "fichiers d'empaquetage absents (code installé depuis le paquet)"
    )
    def test_desktop_entries_declare_icon_and_window_class(self) -> None:
        template = (PROJECT_DIR / "epub-explorer.desktop").read_text(encoding="utf-8")
        self.assertIn("Icon=", template)
        self.assertIn("StartupWMClass=epub-explorer", template)
        build_script = (PROJECT_DIR / "build_deb.sh").read_text(encoding="utf-8")
        self.assertIn("StartupWMClass=epub-explorer", build_script)
        self.assertTrue((PROJECT_DIR / "epub_explorer" / "ui" / "assets" / "epub-explorer.svg").exists())


if __name__ == "__main__":
    unittest.main()
