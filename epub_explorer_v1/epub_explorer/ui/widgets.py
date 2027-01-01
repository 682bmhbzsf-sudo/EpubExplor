"""Petits composants partagés : boutons à icône et groupes de barre d'outils."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QWidget

from .icons import icon, icon_with_gap
from .theme import ACCENT, CONTROL_H, ICON_COLOR


def tool_button(
    icon_name: str,
    tooltip: str,
    text: str = "",
    checkable: bool = False,
    primary: bool = False,
    parent: Optional[QWidget] = None,
) -> QPushButton:
    """Bouton à icône (texte facultatif) ; sans texte, il est carré et décrit par son infobulle."""
    btn = QPushButton(text, parent)
    set_button_icon(btn, icon_name, primary=primary)
    btn.setToolTip(tooltip)
    btn.setAccessibleName(tooltip)
    btn.setCheckable(checkable)
    if primary:
        btn.setObjectName("PrimaryButton")
    elif not text:
        btn.setObjectName("IconButton")
        btn.setFixedSize(CONTROL_H - 2, CONTROL_H - 4)
    return btn


def set_button_icon(btn: QPushButton, icon_name: str, primary: bool = False) -> None:
    """Icône du bouton ; avec un libellé, une marge la sépare du texte."""
    color = "#FFFFFF" if primary else ICON_COLOR
    active = "" if primary else ACCENT
    if btn.text():
        btn.setIcon(icon_with_gap(icon_name, color, active))
        btn.setIconSize(QSize(22, 16))
    else:
        btn.setIcon(icon(icon_name, color, active_color=active))
        btn.setIconSize(QSize(16, 16))


def tool_separator() -> QFrame:
    sep = QFrame()
    sep.setObjectName("ToolSeparator")
    sep.setFixedWidth(1)
    return sep


def tool_group(*widgets: Optional[QWidget]) -> QFrame:
    """Regroupe des contrôles dans une même pastille ; `None` insère un séparateur vertical."""
    frame = QFrame()
    frame.setObjectName("ToolGroup")
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(3, 2, 3, 2)
    layout.setSpacing(2)
    for widget in widgets:
        layout.addWidget(tool_separator() if widget is None else widget)
    return frame
