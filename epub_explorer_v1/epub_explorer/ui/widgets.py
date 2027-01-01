"""Petits composants partagés : boutons à icône et groupes de barre d'outils."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QPushButton, QWidget

from .icons import icon, icon_with_gap
from .theme import CONTROL_H, token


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


def set_button_icon(btn: QAbstractButton, icon_name: str, primary: bool = False) -> None:
    """Icône du bouton, aux couleurs du thème actif ; avec un libellé, une marge la sépare du texte."""
    color = token("ON_ACCENT") if primary else token("ICON")
    active = "" if primary else token("ACCENT_FG")
    disabled = token("PRIMARY_DISABLED_TEXT") if primary else token("ICON_DISABLED")
    btn.setProperty("ee_icon", icon_name)
    btn.setProperty("ee_icon_primary", bool(primary))
    if btn.text():
        btn.setIcon(icon_with_gap(icon_name, color, active, disabled))
        btn.setIconSize(QSize(22, 16))
    else:
        btn.setIcon(icon(icon_name, color, disabled_color=disabled, active_color=active))
        btn.setIconSize(QSize(16, 16))


def refresh_icons(root: QWidget) -> None:
    """Recolore les icônes des boutons après un changement de thème."""
    for btn in root.findChildren(QAbstractButton):
        name = btn.property("ee_icon")
        if name:
            set_button_icon(btn, str(name), primary=bool(btn.property("ee_icon_primary")))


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
