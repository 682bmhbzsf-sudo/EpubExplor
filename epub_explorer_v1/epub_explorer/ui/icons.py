"""Icônes vectorielles au trait (style Lucide, 24×24) teintées à la volée, et logo de l'application.

Les tracés sont embarqués ici : aucune dépendance à un thème d'icônes système, rendu net
à toutes les densités d'écran (rendu SVG à 2× puis réduit par Qt).
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Dict

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap

try:  # QtSvg est fourni par PySide6 ; repli sur le chargeur d'images si absent
    from PySide6.QtSvg import QSvgRenderer
except Exception:  # pragma: no cover - dépend de l'installation
    QSvgRenderer = None  # type: ignore[assignment]

APP_ICON_PATH = Path(__file__).resolve().parent / "assets" / "epub-explorer.svg"

# Contenu intérieur des SVG (stroke = currentColor, remplacé par la teinte demandée)
_PATHS: Dict[str, str] = {
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "library": '<path d="m16 6 4 14"/><path d="M12 6v14"/><path d="M8 8v12"/><path d="M4 4v16"/>',
    "drive": '<path d="M22 12H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/><path d="M6 16h.01"/><path d="M10 16h.01"/>',
    "book-open": '<path d="M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2z"/><path d="M22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z"/>',
    "star": '<path d="M12 2.5l2.9 6 6.6.9-4.8 4.6 1.2 6.5L12 17.4l-5.9 3.1 1.2-6.5L2.5 9.4l6.6-.9z"/>',
    "history": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
    "settings": '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
    "chevron-left": '<path d="m15 18-6-6 6-6"/>',
    "chevron-right": '<path d="m9 18 6-6-6-6"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "chevron-up": '<path d="m18 15-6-6-6 6"/>',
    "minus": '<path d="M5 12h14"/>',
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "maximize": '<path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M21 8V5a2 2 0 0 0-2-2h-3"/><path d="M3 16v3a2 2 0 0 0 2 2h3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/>',
    "minimize": '<path d="M8 3v3a2 2 0 0 1-2 2H3"/><path d="M21 8h-3a2 2 0 0 1-2-2V3"/><path d="M3 16h3a2 2 0 0 1 2 2v3"/><path d="M16 21v-3a2 2 0 0 1 2-2h3"/>',
    "bookmark-plus": '<path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/><path d="M12 7v6"/><path d="M9 10h6"/>',
    "skip-back": '<path d="M19 20 9 12l10-8z" fill="currentColor"/><path d="M5 19V5"/>',
    "skip-forward": '<path d="m5 4 10 8-10 8z" fill="currentColor"/><path d="M19 5v14"/>',
    "play": '<path d="M7 4.5v15l12-7.5z" fill="currentColor"/>',
    "pause": '<rect x="6" y="4.5" width="4" height="15" rx="1" fill="currentColor"/><rect x="14" y="4.5" width="4" height="15" rx="1" fill="currentColor"/>',
    "stop": '<rect x="5.5" y="5.5" width="13" height="13" rx="2" fill="currentColor"/>',
    "refresh": '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
    "list-text": '<path d="M3 6h18"/><path d="M3 12h12"/><path d="M3 18h16"/>',
    "layout": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/><path d="M15 3v18"/>',
    "panel-left": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/>',
    "rotate-ccw": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    "folder": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "trash": '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    "download": '<path d="M12 15V3"/><path d="m7 10 5 5 5-5"/><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>',
    "export": '<path d="M12 3v12"/><path d="m17 8-5-5-5 5"/><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>',
    "filter": '<path d="M22 3H2l8 9.46V19l4 2v-8.54z"/>',
    "note": '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
}


def svg_markup(name: str, color: str, stroke_width: float = 2.0) -> str:
    body = _PATHS[name].replace("currentColor", color)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke_width}" stroke-linecap="round" stroke-linejoin="round">'
        f"{body}</svg>"
    )


def _render(markup: str, size: int) -> QPixmap:
    data = QByteArray(markup.encode("utf-8"))
    if QSvgRenderer is not None:
        renderer = QSvgRenderer(data)
        pix = QPixmap(QSize(size, size))
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        return pix
    pix = QPixmap()
    pix.loadFromData(data, "SVG")
    return pix


def _with_gap(pix: QPixmap, gap: int) -> QPixmap:
    if gap <= 0:
        return pix
    wide = QPixmap(QSize(pix.width() + gap, pix.height()))
    wide.fill(Qt.GlobalColor.transparent)
    painter = QPainter(wide)
    painter.drawPixmap(0, 0, pix)
    painter.end()
    return wide


@lru_cache(maxsize=256)
def icon_with_gap(name: str, color: str = "#344054", active_color: str = "", disabled_color: str = "#B5BCC6") -> QIcon:
    """Icône 16 px suivie d'une marge de 6 px, pour un bouton icône + texte (taille d'icône 22×16)."""
    result = QIcon()
    pix = _with_gap(_render(svg_markup(name, color), 32), 12)
    result.addPixmap(pix, QIcon.Mode.Normal, QIcon.State.Off)
    result.addPixmap(_with_gap(_render(svg_markup(name, disabled_color), 32), 12), QIcon.Mode.Disabled, QIcon.State.Off)
    if active_color:
        active = _with_gap(_render(svg_markup(name, active_color), 32), 12)
        result.addPixmap(active, QIcon.Mode.Normal, QIcon.State.On)
        result.addPixmap(active, QIcon.Mode.Selected, QIcon.State.Off)
    return result


@lru_cache(maxsize=256)
def icon(name: str, color: str = "#344054", disabled_color: str = "#B5BCC6", active_color: str = "") -> QIcon:
    """Icône teintée ; états désactivé et actif (bouton coché / survolé) gérés par QIcon."""
    result = QIcon()
    for size in (16, 20, 24, 32, 48):
        result.addPixmap(_render(svg_markup(name, color), size * 2), QIcon.Mode.Normal, QIcon.State.Off)
        result.addPixmap(_render(svg_markup(name, disabled_color), size * 2), QIcon.Mode.Disabled, QIcon.State.Off)
        if active_color:
            active = _render(svg_markup(name, active_color), size * 2)
            result.addPixmap(active, QIcon.Mode.Normal, QIcon.State.On)
            result.addPixmap(active, QIcon.Mode.Selected, QIcon.State.Off)
    return result


def app_icon() -> QIcon:
    """Logo de l'application : thème d'icônes système (paquet .deb) puis fichier embarqué."""
    embedded = QIcon(str(APP_ICON_PATH)) if APP_ICON_PATH.exists() else QIcon()
    return QIcon.fromTheme("epub-explorer", embedded)


def stylesheet_icon_dir(chevron: str = "#667085", chevron_disabled: str = "#C4CAD3", mode: str = "light") -> Path:
    """
    Écrit les petites flèches utilisées par la feuille de style (listes déroulantes, compteurs,
    cases à cocher) dans le cache utilisateur : Qt Style Sheets n'accepte que des chemins de fichiers.
    """
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "epub-explorer" / "qss-icons"
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError:
        import tempfile

        base = Path(tempfile.gettempdir()) / "epub-explorer-qss-icons"
        base.mkdir(parents=True, exist_ok=True)
    # Un dossier par thème : Qt met les images en cache par chemin
    base = base / (mode if mode in {"light", "dark"} else "light")
    base.mkdir(parents=True, exist_ok=True)
    wanted = {
        "chevron-down.svg": svg_markup("chevron-down", chevron, 2.25),
        "chevron-down-disabled.svg": svg_markup("chevron-down", chevron_disabled, 2.25),
        "chevron-up.svg": svg_markup("chevron-up", chevron, 2.25),
        "check.svg": svg_markup("check", "#FFFFFF", 3.0),
    }
    for filename, markup in wanted.items():
        target = base / filename
        try:
            if not target.exists() or target.read_text(encoding="utf-8") != markup:
                target.write_text(markup, encoding="utf-8")
        except OSError:
            pass
    return base
