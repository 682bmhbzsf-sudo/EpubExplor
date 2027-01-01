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

from .widgets import set_button_icon

PANE_LIBRARY = 0
PANE_RESULTS = 1
PANE_READER = 2
PANE_LABELS = {PANE_LIBRARY: "Bibliothèque", PANE_RESULTS: "Résultats", PANE_READER: "Lecteur"}
_PANE_ICONS = {PANE_LIBRARY: "library", PANE_RESULTS: "search", PANE_READER: "book-open"}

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
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(16, 8, 16, 8)
        bar_layout.setSpacing(6)
        title = QLabel("Espace de travail")
        bar_layout.addWidget(title)
        bar_layout.addSpacing(10)

        self.toggle_buttons: Dict[int, QPushButton] = {}
        for pane in (PANE_LIBRARY, PANE_RESULTS):
            btn = QPushButton(PANE_LABELS[pane])
            set_button_icon(btn, _PANE_ICONS[pane])
            btn.setCheckable(True)
            btn.setChecked(True)
            btn.setToolTip(f"Replier / déplier la zone {PANE_LABELS[pane]}")
            btn.toggled.connect(lambda checked, p=pane: self.set_pane_visible(p, checked))
            bar_layout.addWidget(btn)
            self.toggle_buttons[pane] = btn

        bar_layout.addStretch(1)
        self.maximize_btn = QPushButton("Maximiser le lecteur")
        set_button_icon(self.maximize_btn, "maximize")
        self.maximize_btn.setCheckable(True)
        self.maximize_btn.setToolTip("Replier temporairement Bibliothèque et Résultats (contenu conservé)")
        self.maximize_btn.toggled.connect(self.set_reader_maximized)
        bar_layout.addWidget(self.maximize_btn)

        self.reset_btn = QPushButton("Réinitialiser la disposition")
        set_button_icon(self.reset_btn, "rotate-ccw")
        self.reset_btn.clicked.connect(self.reset_layout)
        bar_layout.addWidget(self.reset_btn)
        root.addWidget(bar)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("WorkspaceSplitter")
        self.splitter.setHandleWidth(6)
        self.splitter.setChildrenCollapsible(False)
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

    def layout_state(self) -> Dict[str, object]:
        """Largeurs relatives et zones affichées, pour les retrouver au prochain démarrage."""
        sizes = self.splitter.sizes()
        total = sum(sizes)
        if total <= 0:
            return {}
        ratios = [round(s / total, 4) for s in sizes]
        for idx, width in self._saved_widths.items():  # zone repliée : sa dernière largeur
            ratios[idx] = round(width / max(total, 1), 4)
        visible = self._visibility_before_max if self._maximized else [self.is_pane_visible(i) for i in range(3)]
        return {"ratios": ratios, "visible": [bool(v) for v in visible[:2]]}

    def restore_layout_state(self, state: object) -> None:
        """Prépare la disposition enregistrée ; appliquée au premier affichage (largeur connue)."""
        if not isinstance(state, dict):
            return
        ratios = state.get("ratios")
        visible = state.get("visible")
        if (
            isinstance(ratios, list) and len(ratios) == 3
            and all(isinstance(r, (int, float)) and 0 < r < 1 for r in ratios)
        ):
            self._pending_ratios = tuple(float(r) for r in ratios)
        if isinstance(visible, list) and len(visible) == 2:
            self._pending_visible = [bool(v) for v in visible]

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
            ratios = getattr(self, "_pending_ratios", None)
            if ratios:
                total = max(self.splitter.width(), 3 * _MIN_PANE_WIDTH)
                widths = [max(_MIN_PANE_WIDTH, int(total * r / sum(ratios))) for r in ratios]
                self.splitter.setSizes(widths)
            for idx, shown in enumerate(getattr(self, "_pending_visible", None) or []):
                if not shown:
                    self.set_pane_visible(idx, False)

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
