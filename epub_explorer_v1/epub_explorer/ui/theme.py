"""Thème visuel de l'interface PySide6 : style Fusion, palette et feuille de style.

Jetons de design (couleurs, rayons, hauteurs) centralisés ici ; les vues n'utilisent que des
`objectName` et des propriétés dynamiques (`role`, `tone`), jamais de couleurs en dur.
"""

from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette

from .icons import stylesheet_icon_dir

# ── Jetons ────────────────────────────────────────────────────────────────────
LIGHT: Dict[str, str] = {
    "BG": "#F3F4F6",            # fond de l'application
    "SURFACE": "#FFFFFF",       # cartes, champs, panneaux
    "SURFACE_ALT": "#F8F9FB",   # en-têtes de tableau, survols discrets
    "SIDEBAR": "#FAFAFB",
    "BORDER": "#E4E7EC",
    "BORDER_STRONG": "#D0D5DD",
    "BORDER_HOVER": "#B9C0CA",
    "TEXT": "#101828",
    "TEXT_2": "#344054",
    "MUTED": "#667085",
    "SUBTLE": "#98A2B3",
    "ACCENT": "#1F5C70",        # bleu canard du logo, un ton plus vif
    "ACCENT_HOVER": "#184A5B",
    "ACCENT_PRESSED": "#123A47",
    "ACCENT_FG": "#1F5C70",     # accent utilisé comme couleur de texte ou d'icône
    "ACCENT_SOFT": "#E8F1F4",
    "ACCENT_SOFT_2": "#D3E5EB",
    "ON_ACCENT": "#FFFFFF",
    "FOCUS": "#7FB1C2",
    "DANGER": "#B42318",
    "HIGHLIGHT": "#FDF0A6",     # phrase lue
    "HOVER": "#EEF0F3",
    "TOOL_HOVER": "#F0F2F5",
    "PRIMARY_DISABLED": "#A9C3CC",
    "PRIMARY_DISABLED_TEXT": "#F4F8FA",
    "SENTENCE_BG": "#FDFCFA",
    "ALT_ROW": "#FAFBFC",
    "ROW_LINE": "#F0F2F5",
    "PROGRESS_BG": "#E9ECF0",
    "SCROLL": "#CDD2D9",
    "SCROLL_HOVER": "#A9B1BC",
    "TOOLTIP_BG": "#101828",
    "TOOLTIP_FG": "#FFFFFF",
    "ICON": "#344054",
    "ICON_MUTED": "#667085",
    "ICON_DISABLED": "#B5BCC6",
    "CHEVRON": "#667085",
    "CHEVRON_DISABLED": "#C4CAD3",
}

DARK: Dict[str, str] = {
    "BG": "#0E1217",
    "SURFACE": "#161B22",
    "SURFACE_ALT": "#1C222B",
    "SIDEBAR": "#11161C",
    "BORDER": "#272E38",
    "BORDER_STRONG": "#363F4B",
    "BORDER_HOVER": "#4A5462",
    "TEXT": "#E6EAF0",
    "TEXT_2": "#C5CDD7",
    "MUTED": "#8D98A6",
    "SUBTLE": "#667180",
    "ACCENT": "#2B7C95",        # assez sombre pour un texte blanc lisible sur les boutons
    "ACCENT_HOVER": "#338CA7",
    "ACCENT_PRESSED": "#246A80",
    "ACCENT_FG": "#6FC3DB",     # assez clair pour un texte lisible sur fond sombre
    "ACCENT_SOFT": "#15303A",
    "ACCENT_SOFT_2": "#1E4554",
    "ON_ACCENT": "#FFFFFF",
    "FOCUS": "#4FA3BD",
    "DANGER": "#F97066",
    "HIGHLIGHT": "#5C4B0E",
    "HOVER": "#222A34",
    "TOOL_HOVER": "#222A34",
    "PRIMARY_DISABLED": "#2A4852",
    "PRIMARY_DISABLED_TEXT": "#8FA9B2",
    "SENTENCE_BG": "#12171D",
    "ALT_ROW": "#181E26",
    "ROW_LINE": "#222933",
    "PROGRESS_BG": "#252C36",
    "SCROLL": "#3A434F",
    "SCROLL_HOVER": "#4D5866",
    "TOOLTIP_BG": "#E6EAF0",
    "TOOLTIP_FG": "#0E1217",
    "ICON": "#C5CDD7",
    "ICON_MUTED": "#8D98A6",
    "ICON_DISABLED": "#4F5966",
    "CHEVRON": "#8D98A6",
    "CHEVRON_DISABLED": "#4A5462",
}

RADIUS = 8
CONTROL_H = 32

_current: Dict[str, str] = dict(LIGHT)
_current_mode = "light"


def token(name: str) -> str:
    """Couleur du thème actif (les vues l'appellent au moment de créer une icône ou un style)."""
    return _current[name]


def current_mode() -> str:
    return _current_mode


# Compatibilité : valeurs du thème clair, pour les modules qui importent un nom fixe
BG = LIGHT["BG"]
SURFACE = LIGHT["SURFACE"]
TEXT = LIGHT["TEXT"]
ACCENT = LIGHT["ACCENT"]
HIGHLIGHT = LIGHT["HIGHLIGHT"]
ICON_COLOR = LIGHT["ICON"]
ICON_MUTED = LIGHT["ICON_MUTED"]


def build_stylesheet(tokens: Optional[Dict[str, str]] = None, mode: str = "") -> str:
    T = tokens or _current
    mode = mode or _current_mode
    icons = stylesheet_icon_dir(T["CHEVRON"], T["CHEVRON_DISABLED"], mode).as_posix()
    BG, SURFACE, SURFACE_ALT, SIDEBAR = T["BG"], T["SURFACE"], T["SURFACE_ALT"], T["SIDEBAR"]
    BORDER, BORDER_STRONG, BORDER_HOVER = T["BORDER"], T["BORDER_STRONG"], T["BORDER_HOVER"]
    TEXT, TEXT_2, MUTED, SUBTLE = T["TEXT"], T["TEXT_2"], T["MUTED"], T["SUBTLE"]
    ACCENT, ACCENT_HOVER, ACCENT_PRESSED, ACCENT_FG = T["ACCENT"], T["ACCENT_HOVER"], T["ACCENT_PRESSED"], T["ACCENT_FG"]
    ACCENT_SOFT, ACCENT_SOFT_2, ON_ACCENT = T["ACCENT_SOFT"], T["ACCENT_SOFT_2"], T["ON_ACCENT"]
    FOCUS, DANGER, HIGHLIGHT, HOVER, TOOL_HOVER = T["FOCUS"], T["DANGER"], T["HIGHLIGHT"], T["HOVER"], T["TOOL_HOVER"]
    PRIMARY_DISABLED, PRIMARY_DISABLED_TEXT = T["PRIMARY_DISABLED"], T["PRIMARY_DISABLED_TEXT"]
    SENTENCE_BG, ALT_ROW, ROW_LINE, PROGRESS_BG = T["SENTENCE_BG"], T["ALT_ROW"], T["ROW_LINE"], T["PROGRESS_BG"]
    SCROLL, SCROLL_HOVER, TOOLTIP_BG, TOOLTIP_FG = T["SCROLL"], T["SCROLL_HOVER"], T["TOOLTIP_BG"], T["TOOLTIP_FG"]
    return f"""
* {{
    font-family: "Inter", "Public Sans", "Noto Sans", "Cantarell", "DejaVu Sans", sans-serif;
    font-size: 13px;
}}
/* Seuls les conteneurs de premier niveau peignent le fond : les conteneurs intérieurs restent
   transparents et laissent voir la carte ou le groupe qui les porte. */
QMainWindow, QDialog, QStackedWidget, #Workspace, #WorkspacePane {{
    background-color: {BG};
}}
QWidget {{ color: {TEXT}; }}
QToolTip {{
    background-color: {TOOLTIP_BG};
    color: {TOOLTIP_FG};
    border: none;
    border-radius: 6px;
    padding: 6px 8px;
}}
QLabel {{ background: transparent; }}

/* ── Barre latérale ───────────────────────────────────────────── */
#Sidebar {{
    background-color: {SIDEBAR};
    border-right: 1px solid {BORDER};
}}
#Sidebar QWidget {{ background: transparent; }}
#SidebarTitle {{
    font-size: 15px;
    font-weight: 700;
    color: {TEXT};
}}
#SidebarSubtitle {{ color: {MUTED}; font-size: 12px; }}
#SidebarFooter {{ color: {SUBTLE}; font-size: 11px; }}
QListWidget#NavList {{
    background: transparent;
    border: none;
    outline: none;
    padding: 0;
}}
QListWidget#NavList::item {{
    padding: 8px 10px;
    border-radius: {RADIUS}px;
    margin: 1px 0;
    color: {TEXT_2};
    border: none;
}}
QListWidget#NavList::item:hover {{ background-color: {HOVER}; }}
QListWidget#NavList::item:selected {{
    background-color: {ACCENT_SOFT};
    color: {ACCENT_FG};
    font-weight: 600;
}}

/* ── Titres et textes ─────────────────────────────────────────── */
QLabel[role="h1"] {{ font-size: 19px; font-weight: 700; color: {TEXT}; }}
QLabel[role="h2"] {{ font-size: 15px; font-weight: 650; color: {TEXT}; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="caption"] {{ color: {MUTED}; font-size: 12px; }}
QLabel[role="accent"] {{ color: {ACCENT_FG}; font-size: 12px; font-weight: 600; }}
QLabel[role="danger"] {{ color: {DANGER}; }}
QLabel[role="empty"] {{ color: {MUTED}; padding: 24px; }}

/* ── Boutons ──────────────────────────────────────────────────── */
QPushButton, QToolButton {{
    background-color: {SURFACE};
    color: {TEXT_2};
    border: 1px solid {BORDER_STRONG};
    border-radius: {RADIUS}px;
    padding: 0 12px;
    min-height: {CONTROL_H - 2}px;
    font-weight: 500;
}}
QPushButton:hover, QToolButton:hover {{ background-color: {SURFACE_ALT}; border-color: {BORDER_HOVER}; color: {TEXT}; }}
QPushButton:pressed, QToolButton:pressed {{ background-color: {HOVER}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {FOCUS}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {SUBTLE}; background-color: {SURFACE_ALT}; border-color: {BORDER}; }}
QPushButton:checked, QToolButton:checked {{
    background-color: {ACCENT_SOFT};
    border-color: {ACCENT_SOFT_2};
    color: {ACCENT_FG};
}}
QPushButton#PrimaryButton {{
    background-color: {ACCENT};
    color: {ON_ACCENT};
    border: 1px solid {ACCENT};
    font-weight: 600;
    padding: 0 14px;
}}
QPushButton#PrimaryButton:hover {{ background-color: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#PrimaryButton:pressed {{ background-color: {ACCENT_PRESSED}; }}
QPushButton#PrimaryButton:disabled {{ background-color: {PRIMARY_DISABLED}; border-color: {PRIMARY_DISABLED}; color: {PRIMARY_DISABLED_TEXT}; }}
QPushButton#IconButton, QToolButton#IconButton {{
    padding: 0;
    min-width: {CONTROL_H}px;
    max-width: {CONTROL_H}px;
}}
/* Boutons d'une barre d'outils groupée : plats, la bordure est portée par le groupe */
#ToolGroup {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: {RADIUS + 2}px;
}}
#ToolGroup QPushButton, #ToolGroup QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {RADIUS - 2}px;
    min-height: {CONTROL_H - 4}px;
}}
#ToolGroup QPushButton:hover, #ToolGroup QToolButton:hover {{ background-color: {TOOL_HOVER}; }}
#ToolGroup QPushButton:checked, #ToolGroup QToolButton:checked {{ background-color: {ACCENT_SOFT}; color: {ACCENT_FG}; }}
#ToolGroup QPushButton#PrimaryButton {{
    background-color: {ACCENT};
    color: {ON_ACCENT};
    border-color: {ACCENT};
}}
#ToolGroup QPushButton#PrimaryButton:hover {{ background-color: {ACCENT_HOVER}; }}
#ToolGroup QPushButton#PrimaryButton:disabled {{ background-color: {PRIMARY_DISABLED}; border-color: {PRIMARY_DISABLED}; }}
#ToolGroup QComboBox, #ToolGroup QSpinBox {{
    border-color: transparent;
    background: transparent;
    min-height: {CONTROL_H - 4}px;
}}
#ToolGroup QComboBox:hover, #ToolGroup QSpinBox:hover {{ background-color: {TOOL_HOVER}; }}
#ToolGroup QLabel {{ color: {MUTED}; font-size: 12px; padding: 0 2px 0 6px; }}
#ToolSeparator {{ background-color: {BORDER}; min-width: 1px; max-width: 1px; margin: 6px 2px; }}

/* ── Champs ───────────────────────────────────────────────────── */
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{
    background-color: {SURFACE};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    border-radius: {RADIUS}px;
    padding: 0 10px;
    min-height: {CONTROL_H - 2}px;
    selection-background-color: {ACCENT_SOFT_2};
    selection-color: {TEXT};
}}
QPlainTextEdit, QTextEdit {{ padding: 6px 10px; }}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{ border-color: {BORDER_HOVER}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: {SUBTLE}; background-color: {SURFACE_ALT}; }}
QLineEdit[clearButtonEnabled="true"] {{ padding-right: 4px; }}
QComboBox {{ padding-right: 4px; }}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 26px;
    border: none;
    background: transparent;
}}
QComboBox::down-arrow {{ image: url({icons}/chevron-down.svg); width: 14px; height: 14px; }}
QComboBox::down-arrow:disabled {{ image: url({icons}/chevron-down-disabled.svg); }}
QComboBox QAbstractItemView {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: {RADIUS}px;
    padding: 4px;
    outline: none;
    selection-background-color: {ACCENT_SOFT};
    selection-color: {ACCENT_FG};
}}
QComboBox QAbstractItemView::item {{ min-height: 28px; padding: 0 8px; border-radius: 6px; }}
QSpinBox {{ padding-right: 22px; }}
QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border;
    width: 20px;
    border: none;
    background: transparent;
}}
QSpinBox::up-button {{ subcontrol-position: top right; margin-top: 3px; margin-right: 3px; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; margin-bottom: 3px; margin-right: 3px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background-color: {HOVER}; border-radius: 4px; }}
QSpinBox::up-arrow {{ image: url({icons}/chevron-up.svg); width: 11px; height: 11px; }}
QSpinBox::down-arrow {{ image: url({icons}/chevron-down.svg); width: 11px; height: 11px; }}

QCheckBox {{ spacing: 8px; color: {TEXT_2}; background: transparent; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {BORDER_STRONG};
    border-radius: 5px;
    background-color: {SURFACE};
}}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    image: url({icons}/check.svg);
}}

/* ── Listes et tableaux ───────────────────────────────────────── */
QListWidget, QTableWidget, QTableView, QTreeView {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: {RADIUS + 2}px;
    outline: none;
    padding: 4px;
}}
QListWidget::item {{ padding: 7px 10px; border-radius: 6px; color: {TEXT_2}; }}
QListWidget::item:hover {{ background-color: {SURFACE_ALT}; }}
QListWidget::item:selected {{ background-color: {ACCENT_SOFT}; color: {ACCENT_FG}; font-weight: 600; }}
QListWidget#TocList::item {{ padding: 6px 10px; margin: 1px 0; }}
QListWidget#SentenceList {{ background-color: {SENTENCE_BG}; padding: 6px; }}
QListWidget#SentenceList::item {{ padding: 8px 12px; margin-bottom: 2px; color: {TEXT_2}; line-height: 1.5; }}
QListWidget#SentenceList::item:selected {{ background-color: {HIGHLIGHT}; color: {TEXT}; font-weight: 600; }}
QTableWidget, QTableView {{
    gridline-color: transparent;
    padding: 0;
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
    alternate-background-color: {ALT_ROW};
}}
QTableWidget::item, QTableView::item {{ padding: 4px 8px; border-bottom: 1px solid {ROW_LINE}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background-color: {SURFACE_ALT};
    color: {MUTED};
    padding: 8px 8px;
    border: none;
    border-bottom: 1px solid {BORDER};
    font-size: 12px;
    font-weight: 600;
}}
QHeaderView::section:first {{ border-top-left-radius: {RADIUS + 2}px; }}
QHeaderView::section:last {{ border-top-right-radius: {RADIUS + 2}px; }}
QTableCornerButton::section {{ background: {SURFACE_ALT}; border: none; }}

/* ── Conteneurs ───────────────────────────────────────────────── */
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
#Card, #HitCard {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: {RADIUS + 4}px;
}}
#HitCard:hover {{ border-color: {ACCENT_SOFT_2}; }}
#HitCard QLabel {{ background: transparent; }}
QGroupBox {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: {RADIUS + 4}px;
    margin-top: 0;
    padding: 38px 14px 14px 14px;
    font-weight: 650;
}}
QGroupBox::title {{
    subcontrol-origin: padding;
    subcontrol-position: top left;
    left: 16px;
    top: 14px;
    color: {TEXT};
    background: transparent;
}}
QGroupBox QLabel {{ font-weight: 400; }}
QProgressBar {{
    border: none;
    border-radius: 9px;
    background-color: {PROGRESS_BG};
    text-align: center;
    color: {TEXT_2};
    font-size: 11px;
    min-height: 18px;
    max-height: 18px;
}}
QProgressBar::chunk {{ background-color: {ACCENT}; border-radius: 9px; }}

/* ── Espace de travail ────────────────────────────────────────── */
#WorkspaceBar {{
    background-color: {SURFACE};
    border-bottom: 1px solid {BORDER};
}}
#WorkspaceBar QLabel {{ font-weight: 700; color: {TEXT}; }}
#WorkspacePane {{ background-color: {BG}; }}
QSplitter::handle {{ background-color: transparent; }}
QSplitter::handle:horizontal {{ width: 7px; image: none; }}
QSplitter::handle:vertical {{ height: 7px; }}
QSplitter::handle:hover {{ background-color: {ACCENT_SOFT_2}; }}
#WorkspaceSplitter::handle:horizontal {{
    background-color: {BG};
    border-left: 1px solid {BORDER};
    width: 6px;
}}
#WorkspaceSplitter::handle:hover {{ background-color: {ACCENT_SOFT_2}; }}

/* ── Lecteur ──────────────────────────────────────────────────── */
#ReaderTitle {{ font-size: 15px; font-weight: 650; color: {TEXT}; }}
#ReaderFrame {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: {RADIUS + 2}px;
}}
#StatusLine {{ color: {MUTED}; font-size: 11px; }}

/* ── Barres de défilement fines ───────────────────────────────── */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {SCROLL}; border-radius: 3px; min-height: 32px; margin: 0 1px; }}
QScrollBar::handle:horizontal {{ background: {SCROLL}; border-radius: 3px; min-width: 32px; margin: 1px 0; }}
QScrollBar::handle:hover {{ background: {SCROLL_HOVER}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
"""


# Feuille de style du thème clair (compatibilité : modules et tests qui l'importent directement)
APP_STYLESHEET = build_stylesheet(LIGHT, "light")


def build_palette(tokens: Optional[Dict[str, str]] = None) -> QPalette:
    T = tokens or _current
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: T["BG"],
        QPalette.ColorRole.WindowText: T["TEXT"],
        QPalette.ColorRole.Base: T["SURFACE"],
        QPalette.ColorRole.AlternateBase: T["SURFACE_ALT"],
        QPalette.ColorRole.Text: T["TEXT"],
        QPalette.ColorRole.Button: T["SURFACE"],
        QPalette.ColorRole.ButtonText: T["TEXT_2"],
        QPalette.ColorRole.Highlight: T["ACCENT"],
        QPalette.ColorRole.HighlightedText: T["ON_ACCENT"],
        QPalette.ColorRole.ToolTipBase: T["TOOLTIP_BG"],
        QPalette.ColorRole.ToolTipText: T["TOOLTIP_FG"],
        QPalette.ColorRole.PlaceholderText: T["SUBTLE"],
        QPalette.ColorRole.Link: T["ACCENT_FG"],
        QPalette.ColorRole.Mid: T["BORDER_STRONG"],
        QPalette.ColorRole.Light: T["SURFACE"],
        QPalette.ColorRole.Dark: T["BORDER_STRONG"],
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(T["SUBTLE"]))
    return pal


def system_prefers_dark() -> bool:
    """Préférence Clair / Sombre du bureau (GNOME, KDE…), si Qt la connaît."""
    app = QGuiApplication.instance()
    if app is None:
        return False
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:  # Qt < 6.5
        return False


def resolve_mode(setting: str) -> str:
    """« system » | « light » | « dark » → thème effectif (« light » ou « dark »)."""
    if setting == "dark":
        return "dark"
    if setting == "light":
        return "light"
    return "dark" if system_prefers_dark() else "light"


def apply_theme(app, setting: str = "light") -> str:
    """
    Fusion comme base (rendu identique quel que soit le bureau), puis palette et feuille de style
    du thème demandé. Renvoie le thème effectif. Les icônes déjà créées se recolorent avec
    `widgets.refresh_icons`.
    """
    global _current, _current_mode
    mode = resolve_mode(setting)
    _current = dict(DARK if mode == "dark" else LIGHT)
    _current_mode = mode
    app.setStyle("Fusion")
    app.setPalette(build_palette())
    app.setStyleSheet(build_stylesheet())
    return mode
