"""Point d'entrée de l'application desktop PySide6 EPUB Explorer."""

from __future__ import annotations

import os
import sys

from PySide6.QtWidgets import QApplication

from . import __app_name__, __version__
from .config import ConfigManager
from .database import DatabaseManager
from .logging_utils import configure_logging
from .ui.main_window import MainWindow
from .ui.reader_widget import register_epub_url_scheme
from .ui.icons import app_icon
from .ui.theme import apply_theme

# Identifiant de l'entrée de bureau (epub-explorer.desktop) : le bureau s'en sert pour
# rattacher la fenêtre à son lanceur et afficher le bon logo au lieu de celui de Python.
DESKTOP_ID = "epub-explorer"


def configure_application(app: QApplication) -> None:
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(DESKTOP_ID)  # app_id Wayland
    app.setWindowIcon(app_icon())
    apply_theme(app)


def main() -> int:
    # Doit être enregistré avant la création de QApplication pour Qt WebEngine
    register_epub_url_scheme()
    # Nom d'instance WM_CLASS sous X11 (sinon « python3 »), assorti à StartupWMClass
    os.environ.setdefault("RESOURCE_NAME", DESKTOP_ID)

    config_manager = ConfigManager()
    config = config_manager.load()
    config.ensure_directories()
    configure_logging(config.log_dir)

    app = QApplication(sys.argv)
    configure_application(app)

    db = DatabaseManager(config.db_path)
    window = MainWindow(db=db, config=config, config_manager=config_manager)
    window.show()

    exit_code = app.exec()
    db.close()
    return int(exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
