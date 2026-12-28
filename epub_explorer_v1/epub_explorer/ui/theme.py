"""Feuille de style Qt sobre, lisible et haute densité éditoriale."""

APP_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #F6F7F8;
    color: #181C22;
    font-family: "Public Sans", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 13px;
}
#Sidebar {
    background-color: #FFFFFF;
    border-right: 1px solid #E2E5E9;
}
#SidebarTitle {
    font-size: 18px;
    font-weight: 700;
    color: #181C22;
    padding: 4px 2px;
}
QListWidget#NavList {
    background-color: transparent;
    border: none;
    outline: none;
}
QListWidget#NavList::item {
    padding: 9px 12px;
    border-radius: 6px;
    margin-bottom: 2px;
    color: #3D4550;
}
QListWidget#NavList::item:selected {
    background-color: #ECEFF3;
    color: #111827;
    font-weight: 600;
}
QListWidget#NavList::item:hover {
    background-color: #F2F4F7;
}
QPushButton {
    background-color: #FFFFFF;
    color: #181C22;
    border: 1px solid #CFD5DD;
    border-radius: 6px;
    padding: 6px 14px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #F0F2F5;
}
QPushButton#PrimaryButton {
    background-color: #1F4E5F;
    color: #FFFFFF;
    border: 1px solid #1F4E5F;
}
QPushButton#PrimaryButton:hover {
    background-color: #173C4A;
}
QPushButton#IconButton {
    padding: 4px 0px;
    min-width: 0px;
    font-size: 14px;
}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QListWidget, QTableWidget {
    background-color: #FFFFFF;
    border: 1px solid #D5DAE0;
    border-radius: 6px;
    padding: 6px 8px;
}
QTableWidget {
    gridline-color: #ECEFF2;
    selection-background-color: #E3EEF2;
    selection-color: #111827;
}
QHeaderView::section {
    background-color: #F2F4F6;
    color: #464E59;
    padding: 7px 8px;
    border: none;
    border-bottom: 1px solid #DCE0E5;
    font-weight: 600;
}
QProgressBar {
    border: 1px solid #D5DAE0;
    border-radius: 5px;
    background-color: #FFFFFF;
    text-align: center;
    height: 18px;
}
QProgressBar::chunk {
    background-color: #1F4E5F;
    border-radius: 4px;
}
QGroupBox {
    border: 1px solid #E2E5E9;
    border-radius: 8px;
    margin-top: 10px;
    padding-top: 14px;
    background-color: #FFFFFF;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 4px;
    color: #464E59;
    font-weight: 600;
}
"""
