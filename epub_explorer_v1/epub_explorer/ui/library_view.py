"""Vue Bibliothèque : liste filtrable, triable, réindexation individuelle."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..database import DatabaseManager
from ..indexer import LibraryIndexer
from .flow_layout import FlowLayout, flow_widget
from .widgets import set_button_icon, tool_button, tool_group

# Colonnes secondaires masquées automatiquement quand la zone Bibliothèque est étroite
_SECONDARY_COLUMNS = (2, 3, 4, 5)
_COMPACT_WIDTH = 560


class LibraryView(QWidget):
    open_book_requested = Signal(int)
    library_changed = Signal()

    def __init__(self, db: DatabaseManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.db = db
        self._books = []
        self._page = 1
        self._page_size = 50
        self._total_books = 0
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        header = QLabel("Bibliothèque")
        header.setProperty("role", "h1")
        layout.addWidget(header)

        filters = FlowLayout()
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Filtrer par titre…")
        self.title_input.textChanged.connect(self.refresh)
        filters.addWidget(self.title_input)

        self.author_input = QLineEdit()
        self.author_input.setPlaceholderText("Filtrer par auteur…")
        self.author_input.textChanged.connect(self.refresh)
        filters.addWidget(self.author_input)

        # Bouton visible uniquement en zone étroite : affiche / masque les filtres secondaires
        self.filters_toggle_btn = QPushButton("Filtres")
        set_button_icon(self.filters_toggle_btn, "filter")
        self.filters_toggle_btn.setCheckable(True)
        self.filters_toggle_btn.setToolTip("Afficher les filtres langue, étagère, tri, volume, dossier et doublons")
        self.filters_toggle_btn.toggled.connect(self._apply_filters_visibility)
        self.filters_toggle_btn.setVisible(False)
        filters.addWidget(self.filters_toggle_btn)
        layout.addWidget(flow_widget(filters))

        # Filtres secondaires (langue, étagère, tri, volume, dossier, doublons)
        loc_filters = FlowLayout()
        self.lang_combo = QComboBox()
        self.lang_combo.addItem("Toutes les langues", "")
        self.lang_combo.currentIndexChanged.connect(self.refresh)
        loc_filters.addWidget(self.lang_combo)

        self.publisher_combo = QComboBox()
        self.publisher_combo.addItem("Tous les éditeurs", "")
        self.publisher_combo.setToolTip("Éditeur (métadonnée dc:publisher)")
        self.publisher_combo.currentIndexChanged.connect(self._reset_page_and_refresh)
        loc_filters.addWidget(self.publisher_combo)

        self.period_combo = QComboBox()
        self.period_combo.addItem("Toutes les années", (0, 0))
        self.period_combo.setToolTip("Année de publication (métadonnée dc:date)")
        self.period_combo.currentIndexChanged.connect(self._reset_page_and_refresh)
        loc_filters.addWidget(self.period_combo)

        self.shelf_combo = QComboBox()
        self.shelf_combo.addItem("Tous", "all")
        self.shelf_combo.addItem("Récents", "recent_opened")
        self.shelf_combo.addItem("En cours", "in_progress")
        self.shelf_combo.addItem("Terminés", "finished")
        self.shelf_combo.addItem("Favoris", "favorites")
        self.shelf_combo.addItem("Non lus", "unread")
        self.shelf_combo.addItem("Ajoutés récemment", "recently_added")
        self.shelf_combo.currentIndexChanged.connect(self._reset_page_and_refresh)
        loc_filters.addWidget(self.shelf_combo)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Tri : Titre", "title")
        self.sort_combo.addItem("Tri : Auteur", "authors")
        self.sort_combo.addItem("Tri : Mots", "word_count")
        self.sort_combo.addItem("Tri : Date de publication", "publication_date")
        self.sort_combo.addItem("Tri : Indexé récemment", "last_indexed")
        self.sort_combo.currentIndexChanged.connect(self._reset_page_and_refresh)
        loc_filters.addWidget(self.sort_combo)

        self.volume_combo = QComboBox()
        self.volume_combo.addItem("Tous les disques / volumes", "")
        self.volume_combo.currentIndexChanged.connect(self._reset_page_and_refresh)
        loc_filters.addWidget(self.volume_combo)

        self.folder_combo = QComboBox()
        self.folder_combo.addItem("Tous les dossiers", "")
        self.folder_combo.currentIndexChanged.connect(self._reset_page_and_refresh)
        loc_filters.addWidget(self.folder_combo, 1)

        self.duplicates_checkbox = QCheckBox("Doublons uniquement")
        self.duplicates_checkbox.toggled.connect(self._reset_page_and_refresh)
        loc_filters.addWidget(self.duplicates_checkbox)
        self._advanced_filters = flow_widget(loc_filters)
        layout.addWidget(self._advanced_filters)
        for combo in (self.volume_combo, self.folder_combo, self.publisher_combo):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(18)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Titre", "Auteur(s)", "Langue", "Chapitres", "Mots", "Emplacements"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.doubleClicked.connect(self._open_selected)
        layout.addWidget(self.table, 1)

        actions = FlowLayout()
        open_btn = QPushButton("Ouvrir dans le lecteur")
        set_button_icon(open_btn, "book-open", primary=True)
        self._action_labels = []  # (bouton, libellé complet, libellé compact)
        self._action_labels.append((open_btn, "Ouvrir dans le lecteur", "Ouvrir"))
        open_btn.setObjectName("PrimaryButton")
        open_btn.clicked.connect(self._open_selected)
        actions.addWidget(open_btn)

        finish_btn = QPushButton("Marquer terminé / En cours")
        finish_btn.setToolTip("Marquer terminé / En cours")
        self._action_labels.append((finish_btn, "Marquer terminé / En cours", "Terminé / En cours"))
        finish_btn.clicked.connect(self._toggle_finished_selected)
        actions.addWidget(finish_btn)

        reindex_btn = QPushButton("Réindexer ce livre")
        self._action_labels.append((reindex_btn, "Réindexer ce livre", "Réindexer"))
        reindex_btn.clicked.connect(self._reindex_selected)
        actions.addWidget(reindex_btn)

        remove_btn = QPushButton("Retirer de la base")
        remove_btn.setToolTip("Retirer de la base")
        self._action_labels.append((remove_btn, "Retirer de la base", "Retirer"))
        remove_btn.clicked.connect(self._remove_selected)
        actions.addWidget(remove_btn)
        self.missing_btn = QPushButton("Fichiers introuvables")
        set_button_icon(self.missing_btn, "link")
        self.missing_btn.setToolTip("Livres déplacés ou supprimés : les relocaliser ou les retirer")
        self.missing_btn.clicked.connect(self._open_missing_dialog)
        actions.addWidget(self.missing_btn)
        layout.addWidget(flow_widget(actions))

        self.prev_btn = tool_button("chevron-left", "Page précédente")
        self.prev_btn.clicked.connect(lambda: self._change_page(-1))
        self.page_label = QLabel("Page 1 / 1")
        self.next_btn = tool_button("chevron-right", "Page suivante")
        self.next_btn.clicked.connect(lambda: self._change_page(1))
        pager = QHBoxLayout()
        pager.addStretch(1)
        pager.addWidget(tool_group(self.prev_btn, self.page_label, self.next_btn))
        layout.addLayout(pager)
        self._compact = False

    def resizeEvent(self, event: object) -> None:  # type: ignore[override]
        super().resizeEvent(event)  # type: ignore[arg-type]
        compact = self.width() < _COMPACT_WIDTH
        if compact != self._compact:
            self._compact = compact
            for col in _SECONDARY_COLUMNS:
                self.table.setColumnHidden(col, compact)
            # Zone étroite : Titre et Auteur(s) se partagent la largeur, numéros de ligne masqués
            self.table.horizontalHeader().setSectionResizeMode(
                1, QHeaderView.ResizeMode.Stretch if compact else QHeaderView.ResizeMode.ResizeToContents
            )
            self.table.verticalHeader().setVisible(not compact)
            for btn, full, short in self._action_labels:
                btn.setText(short if compact else full)
            self.filters_toggle_btn.setVisible(compact)
            margin = 10 if compact else 20
            self.layout().setContentsMargins(margin, margin, margin, margin)
            self._apply_filters_visibility()

    def _apply_filters_visibility(self, *_args: object) -> None:
        # En zone large, les filtres secondaires sont toujours affichés (comportement d'origine)
        self._advanced_filters.setVisible(not self._compact or self.filters_toggle_btn.isChecked())
        set_button_icon(self.filters_toggle_btn, "chevron-up" if self.filters_toggle_btn.isChecked() else "filter")

    def _reset_page_and_refresh(self) -> None:
        self._page = 1
        self.refresh()

    def _change_page(self, delta: int) -> None:
        total_pages = max(1, (self._total_books + self._page_size - 1) // self._page_size)
        self._page = max(1, min(total_pages, self._page + delta))
        self.refresh()

    def refresh(self) -> None:
        self._update_missing_button()
        current_lang = str(self.lang_combo.currentData() or "")
        self.lang_combo.blockSignals(True)
        self.lang_combo.clear()
        self.lang_combo.addItem("Toutes les langues", "")
        for lang in self.db.list_languages():
            self.lang_combo.addItem(lang, lang)
        idx = self.lang_combo.findData(current_lang)
        if idx >= 0:
            self.lang_combo.setCurrentIndex(idx)
        self.lang_combo.blockSignals(False)
        self._refill_publisher_and_period()

        counts = self.db.get_library_shelf_counts()
        shelf_labels = {
            "all": "Tous",
            "recent_opened": "Récents",
            "in_progress": "En cours",
            "finished": "Terminés",
            "favorites": "Favoris",
            "unread": "Non lus",
            "recently_added": "Ajoutés récemment",
        }
        self.shelf_combo.blockSignals(True)
        for i in range(self.shelf_combo.count()):
            key = str(self.shelf_combo.itemData(i))
            if key in counts:
                self.shelf_combo.setItemText(i, f"{shelf_labels[key]} ({counts[key]})")
        self.shelf_combo.blockSignals(False)

        current_vol = str(self.volume_combo.currentData() or "")
        self.volume_combo.blockSignals(True)
        self.volume_combo.clear()
        self.volume_combo.addItem("Tous les disques / volumes", "")
        for vol in self.db.list_indexed_volumes():
            self.volume_combo.addItem(vol, vol)
        vidx = self.volume_combo.findData(current_vol)
        if vidx >= 0:
            self.volume_combo.setCurrentIndex(vidx)
        self.volume_combo.blockSignals(False)

        current_folder = str(self.folder_combo.currentData() or "")
        self.folder_combo.blockSignals(True)
        self.folder_combo.clear()
        self.folder_combo.addItem("Tous les dossiers", "")
        for folder in self.db.list_indexed_folders():
            self.folder_combo.addItem(folder, folder)
        fidx = self.folder_combo.findData(current_folder)
        if fidx >= 0:
            self.folder_combo.setCurrentIndex(fidx)
        self.folder_combo.blockSignals(False)

        sort_by = str(self.sort_combo.currentData() or "title")
        sort_dir = "desc" if sort_by in {"word_count", "last_indexed", "publication_date"} else "asc"
        year_from, year_to = self.period_combo.currentData() or (0, 0)
        paged = self.db.list_books_paginated(
            title_filter=self.title_input.text(),
            author_filter=self.author_input.text(),
            language_filter=str(self.lang_combo.currentData() or ""),
            folder_filter=str(self.folder_combo.currentData() or ""),
            volume_filter=str(self.volume_combo.currentData() or ""),
            publisher_filter=str(self.publisher_combo.currentData() or ""),
            year_from=int(year_from),
            year_to=int(year_to),
            shelf=str(self.shelf_combo.currentData() or "all"),
            duplicates_only=self.duplicates_checkbox.isChecked(),
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=self._page,
            page_size=self._page_size,
        )
        rows = paged["books"]
        total = int(paged["total"])
        self._books = rows
        self._total_books = total
        total_pages = max(1, (total + self._page_size - 1) // self._page_size)
        self.page_label.setText(f"Page {self._page} / {total_pages} ({total})")
        self.prev_btn.setEnabled(self._page > 1)
        self.next_btn.setEnabled(self._page < total_pages)

        self.table.setRowCount(len(self._books))
        for row_idx, book in enumerate(self._books):
            title_text = str(book["title"])
            if book["is_finished"]:
                title_text += " [Terminé]"
            self.table.setItem(row_idx, 0, QTableWidgetItem(title_text))
            self.table.setItem(row_idx, 1, QTableWidgetItem(str(book["authors"] or "—")))
            self.table.setItem(row_idx, 2, QTableWidgetItem(str(book["language"] or "—")))
            self.table.setItem(row_idx, 3, QTableWidgetItem(str(book["chapter_count"])))
            self.table.setItem(row_idx, 4, QTableWidgetItem(str(book["word_count"])))
            loc_count = int(book["location_count"])
            loc_text = f"{loc_count} ({book['location_status']})"
            if loc_count > 1:
                loc_text += " [Doublon]"
            self.table.setItem(row_idx, 5, QTableWidgetItem(loc_text))
            self.table.item(row_idx, 0).setData(Qt.ItemDataRole.UserRole, book["id"])

    def _selected_book_id(self) -> Optional[int]:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._books):
            return None
        return int(self._books[row]["id"])

    def _open_selected(self) -> None:
        book_id = self._selected_book_id()
        if book_id is not None:
            self.open_book_requested.emit(book_id)

    def _toggle_finished_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._books):
            return
        book = self._books[row]
        next_state = not bool(book["is_finished"])
        self.db.set_book_finished(int(book["id"]), next_state)
        self.refresh()
        self.library_changed.emit()

    def _reindex_selected(self) -> None:
        book_id = self._selected_book_id()
        if book_id is None:
            return
        outcome = LibraryIndexer(self.db).reindex_book(book_id)
        QMessageBox.information(self, "Réindexation", f"Résultat : {outcome}")
        self.refresh()
        self.library_changed.emit()

    def _refill_publisher_and_period(self) -> None:
        """Éditeurs et périodes présents dans la base (décennies, puis années de la décennie choisie)."""
        current_pub = str(self.publisher_combo.currentData() or "")
        self.publisher_combo.blockSignals(True)
        self.publisher_combo.clear()
        self.publisher_combo.addItem("Tous les éditeurs", "")
        for pub in self.db.list_publishers():
            self.publisher_combo.addItem(pub, pub)
        idx = self.publisher_combo.findData(current_pub)
        self.publisher_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.publisher_combo.setVisible(self.publisher_combo.count() > 1)
        self.publisher_combo.blockSignals(False)

        current_period = tuple(self.period_combo.currentData() or (0, 0))
        years = self.db.list_publication_years()
        self.period_combo.blockSignals(True)
        self.period_combo.clear()
        self.period_combo.addItem("Toutes les années", (0, 0))
        decades = sorted({y // 10 * 10 for y in years}, reverse=True)
        for decade in decades:
            self.period_combo.addItem(f"Années {decade} ({decade}–{decade + 9})", (decade, decade + 9))
            for year in [y for y in years if y // 10 * 10 == decade]:
                self.period_combo.addItem(f"    {year}", (year, year))
        idx = next(
            (i for i in range(self.period_combo.count()) if tuple(self.period_combo.itemData(i)) == current_period), 0
        )
        self.period_combo.setCurrentIndex(idx)
        self.period_combo.setVisible(bool(years))
        self.period_combo.blockSignals(False)

    def _open_missing_dialog(self) -> None:
        from .missing_files_dialog import MissingFilesDialog

        dialog = MissingFilesDialog(self.db, self)
        dialog.exec()
        if dialog.changed:
            self.refresh()
            self.library_changed.emit()

    def _update_missing_button(self) -> None:
        count = len(self.db.list_missing_books())
        self.missing_btn.setVisible(count > 0)
        self.missing_btn.setText(f"Fichiers introuvables ({count})")

    def _remove_selected(self) -> None:
        book_id = self._selected_book_id()
        if book_id is None:
            return
        confirm = QMessageBox.question(
            self,
            "Confirmer la suppression",
            "Retirer ce livre de l'index SQLite ? Le fichier EPUB sur disque ne sera pas supprimé.",
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.db.remove_book(book_id)
            self.refresh()
            self.library_changed.emit()
