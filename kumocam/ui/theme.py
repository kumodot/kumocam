"""KumoCam "tape deck" theme: dark hardware panels with thin outlines.

Colors carry meaning, so keep them consistent:
    accent (teal)    normal data and active controls
    hot (orange-red) the camera, D-Log and alerts
    new (yellow)     anything not imported yet, and the Import button

Applied app-wide; the variant is chosen in the Settings tab. Painted widgets
read the live palette through color()."""

from __future__ import annotations

import os

from PySide6.QtGui import QColor

_ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "assets").replace("\\", "/")

DISPLAY_FONT = "Kumo Signal"

DARK = {
    "bg":          "#17120f",   # window background
    "surface":     "#1e1814",   # panels
    "surface2":    "#261f1a",   # inputs, headers
    "border":      "#3a4d45",
    "text":        "#dbe6df",
    "text_dim":    "#8fa79d",
    "row_alt":     "#1e1814",
    "row_line":    "#29332e",
    "off":         "#33443d",   # unlit cells, switches that are off
    "selection":   "#2b4a42",
    "accent":      "#74bfae",
    "accent_hover": "#93d4c5",
    "accent_pressed": "#5aa594",
    "accent_text": "#17120f",
    "hot":         "#e65c35",
    "new":         "#efc21a",
    "new_hover":   "#f8d64f",
    "new_text":    "#efc21a",   # yellow used as text
    "on_new":      "#17120f",   # text over yellow
    "check_svg":   f"{_ASSETS}/check_dark.svg",
    "arrow_svg":   f"{_ASSETS}/arrow_dark.svg",
}

LIGHT = {
    "bg":          "#e4e3d6",
    "surface":     "#efeee4",
    "surface2":    "#dad9ca",
    "border":      "#9fada4",
    "text":        "#1a201d",
    "text_dim":    "#55625b",
    "row_alt":     "#efeee4",
    "row_line":    "#d5d6c8",
    "off":         "#c3c8bb",
    "selection":   "#b7d6cc",
    "accent":      "#1f6f60",
    "accent_hover": "#2a8573",
    "accent_pressed": "#185548",
    "accent_text": "#f4f3ea",
    "hot":         "#b8421a",
    "new":         "#efc21a",
    "new_hover":   "#f8d64f",
    "new_text":    "#7a5c00",
    "on_new":      "#1a201d",
    "check_svg":   f"{_ASSETS}/check_light.svg",
    "arrow_svg":   f"{_ASSETS}/arrow_light.svg",
}

_current = DARK


def color(name: str) -> QColor:
    """Color of the active variant, for painted widgets."""
    return QColor(_current[name])


def build_qss(palette: dict) -> str:
    p = palette
    return f"""
* {{
    outline: none;
}}
QWidget {{
    background: {p['bg']};
    color: {p['text']};
    font-family: "Archivo", "Inter", "Segoe UI", sans-serif;
    font-size: 13px;
}}
QMainWindow, QDialog {{
    background: {p['bg']};
}}
QDialog#deckDialog {{
    background: {p['surface']};
    border: 1px solid {p['hot']};
}}

/* ---------- Group boxes as cards ---------- */
QGroupBox {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 0px;
    margin-top: 22px;   /* room for the title fully ABOVE the border */
    padding: 10px 8px 8px 8px;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 2px;
    top: 1px;
    padding: 0 2px;
    color: {p['text_dim']};
    background: transparent;
    font-size: 12px;
}}

/* ---------- Buttons ---------- */
QPushButton {{
    background: {p['surface2']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 0px;
    padding: 7px 16px;
}}
QPushButton:hover {{
    border-color: {p['accent']};
    color: {p['accent']};
}}
QPushButton:pressed {{
    background: {p['border']};
}}
QPushButton:disabled {{
    color: {p['text_dim']};
    border-color: {p['border']};
    background: transparent;
}}
QPushButton[accent="true"] {{
    background: {p['accent']};
    color: {p['accent_text']};
    border: none;
    font-weight: 700;
    padding: 8px 26px;
}}
QPushButton[accent="true"]:hover {{
    background: {p['accent_hover']};
    color: {p['accent_text']};
}}
QPushButton[accent="true"]:pressed {{
    background: {p['accent_pressed']};
}}
QPushButton[accent="true"]:disabled {{
    background: {p['surface2']};
    color: {p['text_dim']};
}}
QPushButton:flat {{
    background: transparent;
    border: none;
    color: {p['text_dim']};
}}
QPushButton:flat:hover {{
    color: {p['accent']};
}}

QPushButton[role="new"] {{
    background: {p['new']};
    color: {p['on_new']};
    border: none;
    font-weight: 700;
    font-size: 17px;
    padding: 8px 10px;
}}
QPushButton[role="new"]:hover {{
    background: {p['new_hover']};
    color: {p['on_new']};
}}
QPushButton[role="new"]:disabled {{
    background: {p['surface2']};
    color: {p['text_dim']};
}}
QPushButton[role="new_line"] {{
    background: transparent;
    color: {p['new_text']};
    border: 1px solid {p['new']};
    font-weight: 700;
    font-size: 15px;
    padding: 8px 10px;
}}
QPushButton[role="new_line"]:hover {{
    background: {p['new']};
    color: {p['on_new']};
}}
QPushButton[role="new_line"]:disabled {{
    color: {p['text_dim']};
    border-color: {p['border']};
}}
QPushButton[role="hot"] {{
    background: transparent;
    color: {p['hot']};
    border: 1px solid {p['hot']};
}}
QPushButton[role="hot"]:hover {{
    background: {p['hot']};
    color: {p['bg']};
}}
QPushButton[role="hot"]:disabled {{
    background: transparent;
    color: {p['text_dim']};
    border-color: {p['border']};
}}
QPushButton[role="tool"] {{
    background: transparent;
    border: none;
    padding: 4px;
}}
QPushButton[role="tool"]:hover {{
    background: {p['surface2']};
}}
QPushButton[role="page"] {{
    background: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    color: {p['text_dim']};
    padding: 2px 0 5px 0;
    margin-right: 16px;
    font-weight: 600;
}}
QPushButton[role="page"]:hover {{
    color: {p['text']};
}}
QPushButton[role="page"]:disabled {{
    color: {p['off']};
}}
QPushButton[role="page"]:checked {{
    color: {p['text']};
    border-bottom: 2px solid {p['accent']};
}}

/* ---------- Navigation bar ---------- */
QFrame#navBar {{
    background: {p['bg']};
    border: 1px solid {p['hot']};
}}
QLabel#navLogo {{
    background: {p['hot']};
    color: {p['bg']};
    font-family: "Kumo Signal";
    font-size: 25px;
    padding: 0 16px;
}}
QLabel#navVersion {{
    color: {p['hot']};
    font-weight: 600;
    padding: 0 8px;
}}
QPushButton[role="nav"] {{
    background: transparent;
    color: {p['accent']};
    border: none;
    border-right: 1px solid {p['border']};
    padding: 0 20px;
    font-weight: 600;
    font-size: 14px;
}}
QPushButton[role="nav"]:hover {{
    background: {p['surface2']};
}}
QPushButton[role="nav"]:checked {{
    background: {p['accent']};
    color: {p['accent_text']};
}}

/* ---------- Panels ---------- */
QFrame[panel="true"] {{
    background: {p['surface']};
    border: 1px solid {p['border']};
}}
QFrame[panel="camera"] {{
    background: {p['surface']};
    border: 1px solid {p['hot']};
}}
QFrame[panel="true"] QListWidget, QFrame[panel="camera"] QListWidget {{
    background: transparent;
    border: none;
    padding: 0;
}}
QLabel[kind="title"] {{
    font-family: "Kumo Signal";
    font-size: 26px;
    color: {p['accent']};
}}
QLabel[kind="count"] {{
    font-family: "Kumo Signal";
    font-size: 74px;
    color: {p['new_text']};
}}
QLabel[kind="head"] {{
    font-weight: 600;
}}
QLabel[kind="hot"] {{
    font-weight: 600;
    color: {p['hot']};
}}
QLabel[kind="dim"] {{
    font-weight: 600;
    color: {p['text_dim']};
}}
QLabel[kind="stat"] {{
    font-size: 23px;
    font-weight: 600;
}}
QFrame[line="h"] {{
    background: {p['border']};
    border: none;
    max-height: 1px;
}}
QFrame[line="v"] {{
    background: {p['border']};
    border: none;
    max-width: 1px;
}}
QLabel#dropZone {{
    border: 2px dashed {p['border']};
    background: {p['surface']};
    color: {p['accent']};
    font-size: 16px;
    font-weight: 600;
}}
QLabel#dropZone[active="true"] {{
    border: 2px solid {p['new']};
    color: {p['new_text']};
}}
QScrollArea {{
    border: none;
}}

/* ---------- Inputs ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {p['surface2']};
    border: 1px solid {p['border']};
    border-radius: 0px;
    padding: 6px 10px;
    selection-background-color: {p['selection']};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {p['accent']};
}}
QComboBox::drop-down {{
    border: none;
    width: 26px;
}}
QComboBox::down-arrow {{
    image: url("{p['arrow_svg']}");
    width: 12px;
    height: 12px;
}}
QComboBox QAbstractItemView {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    selection-background-color: {p['selection']};
    selection-color: {p['text']};
}}

/* ---------- Labels ---------- */
QLabel {{
    background: transparent;
}}

/* ---------- Checkboxes / radios ---------- */
QCheckBox, QRadioButton {{
    spacing: 7px;
    background: transparent;
}}
QCheckBox::indicator, QRadioButton::indicator, QTableView::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {p['border']};
    background: {p['surface2']};
}}
QCheckBox::indicator {{
    border-radius: 0px;
}}
QRadioButton::indicator {{
    border-radius: 9px;
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: {p['accent']};
}}
QCheckBox::indicator:checked, QRadioButton::indicator:checked, QTableView::indicator:checked {{
    background: {p['accent']};
    border-color: {p['accent']};
}}
QCheckBox::indicator:checked, QTableView::indicator:checked {{
    image: url("{p['check_svg']}");
}}

/* ---------- Tables ---------- */
QTableWidget {{
    background: {p['surface']};
    alternate-background-color: {p['row_alt']};
    border: 1px solid {p['border']};
    border-radius: 0px;
    gridline-color: transparent;
    selection-background-color: {p['selection']};
    selection-color: {p['text']};
}}
/* NOTE: never add 'border' (even 'border: none') to ::item - any border
   property here makes Qt take over item painting and silently discard the
   per-cell setBackground() used for the red/orange size warnings. */
QTableWidget::item {{
    padding: 4px 6px;
}}
QTableWidget::item:selected {{
    background: {p['selection']};
    color: {p['text']};
}}
QTableWidget::item:selected:!active {{
    background: {p['selection']};
    color: {p['text']};
}}
QHeaderView {{
    background: {p['surface2']};
}}
QHeaderView::section {{
    text-align: left;
    background: {p['surface2']};
    color: {p['text_dim']};
    border: none;
    border-bottom: 1px solid {p['border']};
    border-right: 1px solid {p['border']};
    padding: 7px 8px;
    font-weight: 600;
    font-size: 12px;
}}
QTableCornerButton::section {{
    background: {p['surface2']};
    border: none;
}}

/* ---------- Lists / logs ---------- */
QListWidget, QPlainTextEdit {{
    background: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 0px;
    padding: 4px;
}}

/* ---------- Progress bar ---------- */
QProgressBar {{
    background: {p['surface2']};
    border: none;
    border-radius: 0px;
    min-height: 18px;
    text-align: center;
    color: {p['text_dim']};
    font-size: 10px;
}}
QProgressBar#importProgress {{
    min-height: 34px;   /* same as ROW_HEIGHT in import_tab.py */
}}
QProgressBar::chunk {{
    background: {p['new']};
    width: 7px;
    margin: 0 1px;
}}

/* ---------- Scrollbars ---------- */
QScrollBar:vertical {{
    background: transparent;
    width: 12px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p['border']};
    border-radius: 0px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p['accent']};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 12px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {p['border']};
    border-radius: 0px;
    min-width: 30px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {p['accent']};
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0; height: 0;
}}

/* ---------- Splitter ---------- */
QSplitter::handle {{
    background: {p['border']};
    height: 2px;
}}

QToolTip {{
    font-family: "Archivo", "Inter", "Segoe UI", sans-serif;
    background: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['accent']};
    border-radius: 0px;
    padding: 5px 8px;
}}
"""


def get_qss(variant: str) -> str:
    """variant: 'dark' | 'light'. Also makes it the live palette."""
    global _current
    _current = DARK if variant == "dark" else LIGHT
    return build_qss(_current)
