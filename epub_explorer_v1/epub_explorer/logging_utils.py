"""Journalisation rotative locale pour EPUB Explorer."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_CONFIGURED = False


def configure_logging(log_dir: str | Path, level: int = logging.INFO) -> logging.Logger:
    global _CONFIGURED
    logger = logging.getLogger("epub_explorer")
    if _CONFIGURED:
        return logger

    target_dir = Path(log_dir).expanduser()
    target_dir.mkdir(parents=True, exist_ok=True)
    log_file = target_dir / "epub_explorer.log"

    logger.setLevel(level)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    _CONFIGURED = True
    return logger


def get_logger(name: str = "epub_explorer") -> logging.Logger:
    return logging.getLogger(name)
