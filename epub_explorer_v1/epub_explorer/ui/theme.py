"""Thème visuel de l'interface PySide6 : style Fusion, palette et feuille de style.

Jetons de design (couleurs, rayons, hauteurs) centralisés ici ; les vues n'utilisent que des
`objectName` et des propriétés dynamiques (`role`, `tone`), jamais de couleurs en dur.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

from .icons import stylesheet_icon_dir

# ── Jetons ────────────────────────────────────────────────────────────────────
BG = "#F3F4F6"            # fond de l'application
SURFACE = "#FFFFFF"       # cartes, champs, panneaux
SURFACE_ALT = "#F8F9FB"   # en-têtes de tableau, survols discrets
SIDEBAR = "#FAFAFB"
BORDER = "#E4E7EC"
BORDER_STRONG = "#D0D5DD"
TEXT = "#101828"
TEXT_2 = "#344054"
MUTED = "#667085"
SUBTLE = "#98A2B3"
ACCENT = "#1F5C70"        # bleu canard du logo, un ton plus vif
ACCENT_HOVER = "#184A5B"
ACCENT_PRESSED = "#123A47"
ACCENT_SOFT = "#E8F1F4"
ACCENT_SOFT_2 = "#D3E5EB"
FOCUS = "#7FB1C2"
DANGER = "#B42318"
HIGHLIGHT = "#FDF0A6"     # phrase lue

RADIUS = 8
CONTROL_H = 32

ICON_COLOR = TEXT_2
ICON_MUTED = MUTED


def build_stylesheet() -> str:
    icons = stylesheet_icon_dir().as_posix()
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
    background-color: {TEXT};
    color: #FFFFFF;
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
QListWidget#NavList::item:hover {{ background-color: #EEF0F3; }}
QListWidget#NavList::item:selected {{
    background-color: {ACCENT_SOFT};
    color: {ACCENT};
    font-weight: 600;
}}

/* ── Titres et textes ─────────────────────────────────────────── */
QLabel[role="h1"] {{ font-size: 19px; font-weight: 700; color: {TEXT}; }}
QLabel[role="h2"] {{ font-size: 15px; font-weight: 650; color: {TEXT}; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="caption"] {{ color: {MUTED}; font-size: 12px; }}
QLabel[role="accent"] {{ color: {ACCENT}; font-size: 12px; font-weight: 600; }}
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
QPushButton:hover, QToolButton:hover {{ background-color: {SURFACE_ALT}; border-color: #C3C9D2; color: {TEXT}; }}
QPushButton:pressed, QToolButton:pressed {{ background-color: #EEF0F3; }}
QPushButton:focus, QToolButton:focus {{ border-color: {FOCUS}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {SUBTLE}; background-color: {SURFACE_ALT}; border-color: {BORDER}; }}
QPushButton:checked, QToolButton:checked {{
    background-color: {ACCENT_SOFT};
    border-color: {ACCENT_SOFT_2};
    color: {ACCENT};
}}
QPushButton#PrimaryButton {{
    background-color: {ACCENT};
    color: #FFFFFF;
    border: 1px solid {ACCENT};
    font-weight: 600;
    padding: 0 14px;
}}
QPushButton#PrimaryButton:hover {{ background-color: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#PrimaryButton:pressed {{ background-color: {ACCENT_PRESSED}; }}
QPushButton#PrimaryButton:disabled {{ background-color: #A9C3CC; border-color: #A9C3CC; color: #F4F8FA; }}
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
#ToolGroup QPushButton:hover, #ToolGroup QToolButton:hover {{ background-color: #F0F2F5; }}
#ToolGroup QPushButton:checked, #ToolGroup QToolButton:checked {{ background-color: {ACCENT_SOFT}; color: {ACCENT}; }}
#ToolGroup QPushButton#PrimaryButton {{
    background-color: {ACCENT};
    color: #FFFFFF;
    border-color: {ACCENT};
}}
#ToolGroup QPushButton#PrimaryButton:hover {{ background-color: {ACCENT_HOVER}; }}
#ToolGroup QPushButton#PrimaryButton:disabled {{ background-color: #A9C3CC; border-color: #A9C3CC; }}
#ToolGroup QComboBox, #ToolGroup QSpinBox {{
    border-color: transparent;
    background: transparent;
    min-height: {CONTROL_H - 4}px;
}}
#ToolGroup QComboBox:hover, #ToolGroup QSpinBox:hover {{ background-color: #F0F2F5; }}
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
QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{ border-color: #B9C0CA; }}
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
    selection-color: {ACCENT};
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
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background-color: #EEF0F3; border-radius: 4px; }}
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
QListWidget::item:selected {{ background-color: {ACCENT_SOFT}; color: {ACCENT}; font-weight: 600; }}
QListWidget#TocList::item {{ padding: 6px 10px; margin: 1px 0; }}
QListWidget#SentenceList {{ background-color: #FDFCFA; padding: 6px; }}
QListWidget#SentenceList::item {{ padding: 8px 12px; margin-bottom: 2px; color: {TEXT_2}; line-height: 1.5; }}
QListWidget#SentenceList::item:selected {{ background-color: {HIGHLIGHT}; color: {TEXT}; font-weight: 600; }}
QTableWidget, QTableView {{
    gridline-color: transparent;
    padding: 0;
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
    alternate-background-color: #FAFBFC;
}}
QTableWidget::item, QTableView::item {{ padding: 4px 8px; border-bottom: 1px solid #F0F2F5; }}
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
    background-color: #E9ECF0;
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
QScrollBar::handle:vertical {{ background: #CDD2D9; border-radius: 3px; min-height: 32px; margin: 0 1px; }}
QScrollBar::handle:horizontal {{ background: #CDD2D9; border-radius: 3px; min-width: 32px; margin: 1px 0; }}
QScrollBar::handle:hover {{ background: #A9B1BC; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
"""


APP_STYLESHEET = build_stylesheet()


def build_palette() -> QPalette:
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: BG,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: SURFACE,
        QPalette.ColorRole.AlternateBase: SURFACE_ALT,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: SURFACE,
        QPalette.ColorRole.ButtonText: TEXT_2,
        QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: "#FFFFFF",
        QPalette.ColorRole.ToolTipBase: TEXT,
        QPalette.ColorRole.ToolTipText: "#FFFFFF",
        QPalette.ColorRole.PlaceholderText: SUBTLE,
        QPalette.ColorRole.Link: ACCENT,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(SUBTLE))
    return pal


def apply_theme(app) -> None:
    """Fusion comme base (rendu identique quel que soit le bureau), puis palette et feuille de style."""
    app.setStyle("Fusion")
    app.setPalette(build_palette())
    app.setStyleSheet(APP_STYLESHEET)
