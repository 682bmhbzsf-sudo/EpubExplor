"""Disposition « flux » : les widgets s'alignent sur une ligne et passent à la ligne si la place manque.

Adaptation de l'exemple officiel Qt « Flow Layout ». Utilisée pour que les barres de filtres et
d'actions existantes restent lisibles dans les zones étroites de l'espace de travail à trois zones,
sans changer leur apparence lorsque la place suffit (une seule ligne).

`addStretch` / `addSpacing` sont acceptés (sans effet) pour remplacer un `QHBoxLayout` sans
réécrire le code appelant.
"""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QMargins, QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QSizePolicy, QWidget


class FlowLayout(QLayout):
    def __init__(self, parent: Optional[QWidget] = None, spacing: int = 6) -> None:
        super().__init__(parent)
        self._items: List[QLayoutItem] = []
        self._spacing = spacing
        self.setContentsMargins(QMargins(0, 0, 0, 0))

    # ── Compatibilité QHBoxLayout ────────────────────────────────────────────
    def addWidget(self, widget: QWidget, stretch: int = 0, alignment: object = None) -> None:  # type: ignore[override]
        super().addWidget(widget)

    def addStretch(self, stretch: int = 0) -> None:
        return None

    def addSpacing(self, size: int) -> None:
        return None

    def setSpacing(self, spacing: int) -> None:  # type: ignore[override]
        self._spacing = spacing

    def spacing(self) -> int:  # type: ignore[override]
        return self._spacing

    # ── API QLayout ──────────────────────────────────────────────────────────
    def addItem(self, item: QLayoutItem) -> None:  # type: ignore[override]
        self._items.append(item)

    def count(self) -> int:  # type: ignore[override]
        return len(self._items)

    def itemAt(self, index: int) -> Optional[QLayoutItem]:  # type: ignore[override]
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> Optional[QLayoutItem]:  # type: ignore[override]
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:  # type: ignore[override]
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # type: ignore[override]
        return True

    def heightForWidth(self, width: int) -> int:  # type: ignore[override]
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # type: ignore[override]
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # type: ignore[override]
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        effective = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0
        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            hint = item.sizeHint()
            width = min(hint.width(), effective.width()) if effective.width() > 0 else hint.width()
            next_x = x + width + self._spacing
            if next_x - self._spacing > effective.right() + 1 and line_height > 0:
                x = effective.x()
                y = y + line_height + self._spacing
                next_x = x + width + self._spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), QSize(width, hint.height())))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + m.bottom()


def flow_container(parent_layout: object, spacing: int = 6) -> FlowLayout:
    """Crée un QWidget porteur d'une FlowLayout et l'ajoute à `parent_layout` (QVBoxLayout)."""
    holder = QWidget()
    holder.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    flow = FlowLayout(holder, spacing=spacing)
    parent_layout.addWidget(holder)  # type: ignore[attr-defined]
    return flow


def flow_widget(flow: FlowLayout) -> QWidget:
    """Enveloppe une FlowLayout déjà remplie dans un QWidget (hauteur adaptée à la largeur)."""
    holder = QWidget()
    holder.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    holder.setLayout(flow)
    return holder
