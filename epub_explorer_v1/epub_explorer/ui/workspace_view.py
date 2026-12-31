"""Espace de travail à trois zones simultanées : Bibliothèque | Résultats | Lecteur.

Ce widget ne crée aucune vue : il reçoit les instances existantes de `LibraryView`, `SearchView`
et `ReaderWidget` et les place dans un `QSplitter` horizontal redimensionnable. Replier un panneau
le masque simplement (son contenu, ses filtres et ses résultats sont conservés), et la largeur
qu'il avait est restaurée à sa réouverture.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

PANE_LIBRARY = 0
PANE_RESULTS = 1
PANE_READER = 2
PANE_LABELS = {PANE_LIBRARY: "Bibliothèque", PANE_RESULTS: "Résultats", PANE_READER: "Lecteur"}

# Largeurs initiales proportionnelles (≈ 24 % / 32 % / 44 %) : aucune largeur fixe imposée.
_DEFAULT_RATIOS = (0.24, 0.32, 0.44)
_MIN_PANE_WIDTH = 220


class WorkspaceView(QWidget):
    """Disposition trois zones réutilisant les vues existantes (aucune duplication de logique)."""

    pane_visibility_changed = Signal(int, bool)
    reader_maximized_changed = Signal(bool)

    def __init__(
        self,
        library_view: QWidget,
        search_view: QWidget,
        reader_view: QWidget,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Workspace")
        self._panes: List[QWidget] = [library_view, search_view, reader_view]
        self._saved_widths: Dict[int, int] = {}
        self._maximized = False
        self._visibility_before_max: List[bool] = [True, True, True]

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Barre d'outils : repli / réouverture de chaque zone, maximisation du lecteur, réinitialisation
        bar = QFrame()
        bar.setObjectName("WorkspaceBar")
        bar.setStyleSheet(
            "#WorkspaceBar { background: #FFFFFF; border-bottom: 1px solid #E2E5E9; }"
            "#WorkspaceBar QPushButton { padding: 4px 10px; }"
            "#WorkspaceBar QPushButton:checked { background: #E6EEF1; color: #1F4E5F; font-weight: 600; }"
        )
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(12, 6, 12, 6)
        bar_layout.setSpacing(6)
        title = QLabel("Espace de travail")
        title.setStyleSheet("font-weight: 700; color: #181C22;")
        bar_layout.addWidget(title)
        bar_layout.addSpacing(8)

        self.toggle_buttons: Dict[int, QPushButton] = {}
        for pane in (PANE_LIBRARY, PANE_RESULTS):
            btn = QPushButton(PANE_LABELS[pane])
            btn.setCheckable(True)
            btn.setChecked(True)
            btn.setToolTip(f"Replier / déplier la zone {PANE_LABELS[pane]}")
            btn.toggled.connect(lambda checked, p=pane: self.set_pane_visible(p, checked))
            bar_layout.addWidget(btn)
            self.toggle_buttons[pane] = btn

        self.maximize_btn = QPushButton("Maximiser le lecteur")
        self.maximize_btn.setCheckable(True)
        self.maximize_btn.setToolTip("Replier temporairement Bibliothèque et Résultats (contenu conservé)")
        self.maximize_btn.toggled.connect(self.set_reader_maximized)
        bar_layout.addWidget(self.maximize_btn)

        self.reset_btn = QPushButton("Réinitialiser la disposition")
        self.reset_btn.clicked.connect(self.reset_layout)
        bar_layout.addWidget(self.reset_btn)
        bar_layout.addStretch(1)
        root.addWidget(bar)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("WorkspaceSplitter")
        self.splitter.setHandleWidth(6)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStyleSheet(
            "#WorkspaceSplitter::handle { background: #E2E5E9; }"
            "#WorkspaceSplitter::handle:hover { background: #1F4E5F; }"
        )
        for idx, pane in enumerate(self._panes):
            self.splitter.addWidget(pane)
            self.splitter.setStretchFactor(idx, 1 if idx < PANE_READER else 2)
        root.addWidget(self.splitter, 1)
        self._initial_sizes_applied = False

    # ── API publique ─────────────────────────────────────────────────────────

    def pane(self, index: int) -> QWidget:
        return self._panes[index]

    def is_pane_visible(self, index: int) -> bool:
        return not self._panes[index].isHidden()

    def sizes(self) -> List[int]:
        return self.splitter.sizes()

    def set_pane_visible(self, index: int, visible: bool) -> None:
        """Replie (masque) ou rouvre une zone sans détruire son contenu."""
        if index == PANE_READER and not visible:
            return  # le lecteur reste toujours affiché (il peut en revanche être maximisé)
        pane = self._panes[index]
        if visible == (not pane.isHidden()):
            self._sync_buttons()
            return
        if not visible:
            sizes = self.splitter.sizes()
            width = sizes[index]
            if width > 0:
                self._saved_widths[index] = width
            pane.hide()
            # L'espace libéré revient au lecteur (redistribution immédiate, sans zone vide)
            sizes[index] = 0
            sizes[PANE_READER] += width
            self.splitter.setSizes(sizes)
        else:
            pane.show()
            self._restore_width(index)
            if self._maximized and index != PANE_READER:
                self._maximized = False
        self._sync_buttons()
        self.pane_visibility_changed.emit(index, visible)

    def set_reader_maximized(self, maximized: bool) -> None:
        """Maximise temporairement le lecteur ; la disposition précédente est restaurée à l'identique."""
        if maximized == self._maximized:
            self._sync_buttons()
            return
        if maximized:
            self._visibility_before_max = [self.is_pane_visible(i) for i in range(3)]
            self._maximized = True
            for idx in (PANE_LIBRARY, PANE_RESULTS):
                self.set_pane_visible(idx, False)
            self._maximized = True
        else:
            self._maximized = False
            for idx in (PANE_LIBRARY, PANE_RESULTS):
                self.set_pane_visible(idx, self._visibility_before_max[idx])
        self._sync_buttons()
        self.reader_maximized_changed.emit(self._maximized)

    def is_reader_maximized(self) -> bool:
        return self._maximized

    def focus_pane(self, index: int) -> None:
        """Garantit qu'une zone est visible (sans replier les autres) et lui donne le focus clavier."""
        if self._maximized and index != PANE_READER:
            self.set_reader_maximized(False)
        self.set_pane_visible(index, True)
        target = self._panes[index]
        focus_target = getattr(target, "query_input", None) or getattr(target, "title_input", None) or target
        focus_target.setFocus(Qt.FocusReason.OtherFocusReason)

    def reset_layout(self) -> None:
        self._maximized = False
        for idx in range(3):
            self._panes[idx].show()
        self._saved_widths.clear()
        self._apply_default_sizes()
        self._sync_buttons()

    # ── Interne ──────────────────────────────────────────────────────────────

    def showEvent(self, event: object) -> None:  # type: ignore[override]
        super().showEvent(event)  # type: ignore[arg-type]
        if not self._initial_sizes_applied:
            self._initial_sizes_applied = True
            self._apply_default_sizes()

    def _apply_default_sizes(self) -> None:
        total = max(self.splitter.width(), 3 * _MIN_PANE_WIDTH)
        self.splitter.setSizes([int(total * r) for r in _DEFAULT_RATIOS])

    def _restore_width(self, index: int) -> None:
        sizes = self.splitter.sizes()
        wanted = self._saved_widths.pop(index, 0) or int(max(self.splitter.width(), 3 * _MIN_PANE_WIDTH) * _DEFAULT_RATIOS[index])
        wanted = max(_MIN_PANE_WIDTH, wanted)
        # Prendre la largeur sur le lecteur en priorité, sans descendre sous le minimum
        reader_w = sizes[PANE_READER]
        take = min(wanted, max(0, reader_w - _MIN_PANE_WIDTH))
        sizes[index] = wanted
        sizes[PANE_READER] = reader_w - take
        self.splitter.setSizes(sizes)

    def _sync_buttons(self) -> None:
        for idx, btn in self.toggle_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(self.is_pane_visible(idx))
            btn.blockSignals(False)
        self.maximize_btn.blockSignals(True)
        self.maximize_btn.setChecked(self._maximized)
        self.maximize_btn.blockSignals(False)
