"""Point d'entrée de l'application desktop PySide6 EPUB Explorer."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from . import __app_name__, __version__
from .config import ConfigManager
from .database import DatabaseManager
from .logging_utils import configure_logging
from .ui.main_window import MainWindow
from .ui.reader_widget import register_epub_url_scheme
from .ui.theme import APP_STYLESHEET


def main() -> int:
    # Doit être enregistré avant la création de QApplication pour Qt WebEngine
    register_epub_url_scheme()

    config_manager = ConfigManager()
    config = config_manager.load()
    config.ensure_directories()
    configure_logging(config.log_dir)

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setStyleSheet(APP_STYLESHEET)

    db = DatabaseManager(config.db_path)
    window = MainWindow(db=db, config=config, config_manager=config_manager)
    window.show()

    exit_code = app.exec()
    db.close()
    return int(exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
