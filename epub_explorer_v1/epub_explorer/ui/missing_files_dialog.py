"""Livres dont le fichier a disparu : les relocaliser (même empreinte SHA-256) ou les retirer."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..database import DatabaseManager
from ..epub_detector import compute_sha256, safe_stat
from .widgets import set_button_icon


def volume_id_for_path(path: str) -> str:
    """Volume (point de montage le plus long qui contient le fichier), comme lors d'un scan."""
    try:
        from ..volume_scanner import VolumeScanner

        volumes = VolumeScanner().detect_volumes(include_root=True)
    except Exception:
        volumes = []
    real = os.path.realpath(path)
    best = None
    for vol in volumes:
        mount = os.path.realpath(vol.mount_point)
        if real == mount or real.startswith(mount.rstrip(os.sep) + os.sep):
            if best is None or len(mount) > len(os.path.realpath(best.mount_point)):
                best = vol
    return best.volume_id if best is not None else "relink"


def relink_book_file(db: DatabaseManager, book: Dict, new_path: str) -> Optional[str]:
    """
    Associe un nouveau fichier au livre si son contenu est identique (SHA-256).
    Renvoie un message d'erreur, ou None si la relocalisation a réussi.
    """
    try:
        size, mtime = safe_stat(new_path)
        digest = compute_sha256(new_path)
    except OSError as exc:
        return f"Lecture impossible : {exc}"
    if digest != book["sha256"]:
        return (
            "Ce fichier n'est pas le même livre (empreinte SHA-256 différente). "
            "Pour un autre fichier, lancez plutôt un scan de son dossier."
        )
    db.relink_book(
        int(book["id"]),
        os.path.normpath(os.path.abspath(new_path)),
        volume_id_for_path(new_path),
        size,
        mtime,
    )
    return None


class MissingFilesDialog(QDialog):
    """Liste des livres introuvables, avec Localiser… et Retirer de la base."""

    def __init__(self, db: DatabaseManager, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.changed = False
        self._books: List[Dict] = []
        self.setWindowTitle("Fichiers introuvables")
        self.resize(760, 420)

        layout = QVBoxLayout(self)
        title = QLabel("Fichiers introuvables")
        title.setProperty("role", "h2")
        layout.addWidget(title)
        intro = QLabel(
            "Ces livres sont toujours indexés (recherche et lecture du texte restent possibles), "
            "mais leur fichier EPUB n'a pas été retrouvé au dernier scan : il a été déplacé, renommé "
            "ou supprimé. Indiquez son nouvel emplacement, ou retirez le livre de la base. "
            "Un disque débranché n'apparaît pas ici."
        )
        intro.setWordWrap(True)
        intro.setProperty("role", "muted")
        layout.addWidget(intro)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Titre", "Auteur(s)", "Dernier emplacement connu"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._sync_buttons)
        layout.addWidget(self.table, 1)

        self.status = QLabel("")
        self.status.setProperty("role", "caption")
        layout.addWidget(self.status)

        row = QHBoxLayout()
        self.locate_btn = QPushButton("Localiser…")
        set_button_icon(self.locate_btn, "folder")
        self.locate_btn.setToolTip("Choisir le fichier déplacé (son contenu doit être identique)")
        self.locate_btn.clicked.connect(self._locate_selected)
        row.addWidget(self.locate_btn)
        self.remove_btn = QPushButton("Retirer de la base")
        set_button_icon(self.remove_btn, "trash")
        self.remove_btn.clicked.connect(self._remove_selected)
        row.addWidget(self.remove_btn)
        row.addStretch(1)
        close_btn = QPushButton("Fermer")
        close_btn.clicked.connect(self.accept)
        row.addWidget(close_btn)
        layout.addLayout(row)
        self.reload()

    def reload(self) -> None:
        self._books = self.db.list_missing_books()
        self.table.setRowCount(len(self._books))
        for r, book in enumerate(self._books):
            for c, text in enumerate((book["title"], book["authors"], book.get("last_path") or "")):
                item = QTableWidgetItem(str(text or "—"))
                item.setToolTip(str(text or ""))
                self.table.setItem(r, c, item)
        count = len(self._books)
        self.status.setText(
            "Aucun fichier introuvable." if count == 0 else f"{count} livre(s) sans fichier disponible."
        )
        self._sync_buttons()

    def _selected(self) -> List[Dict]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self._books[r] for r in rows if 0 <= r < len(self._books)]

    def _sync_buttons(self) -> None:
        selected = self._selected()
        self.locate_btn.setEnabled(len(selected) == 1)
        self.remove_btn.setEnabled(bool(selected))

    def _locate_selected(self) -> None:
        selected = self._selected()
        if len(selected) != 1:
            return
        book = selected[0]
        last = book.get("last_path") or ""
        start_dir = str(Path(last).parent) if last and Path(last).parent.is_dir() else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self, f"Nouvel emplacement de « {book['title']} »", start_dir, "Livres EPUB (*.epub);;Tous les fichiers (*)"
        )
        if not path:
            return
        error = relink_book_file(self.db, book, path)
        if error:
            QMessageBox.warning(self, "Relocalisation impossible", error)
            return
        self.changed = True
        self.reload()
        self.status.setText(f"« {book['title']} » relocalisé : {path}")

    def _remove_selected(self) -> None:
        selected = self._selected()
        if not selected:
            return
        names = "\n".join(f"• {b['title']}" for b in selected[:8])
        more = f"\n… et {len(selected) - 8} autre(s)" if len(selected) > 8 else ""
        confirm = QMessageBox.question(
            self,
            "Retirer de la base",
            f"Retirer {len(selected)} livre(s) de l'index ?\n\n{names}{more}\n\n"
            "Leurs favoris, annotations et positions de lecture seront aussi effacés.",
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        for book in selected:
            self.db.remove_book(int(book["id"]))
        self.changed = True
        self.reload()
