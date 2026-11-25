"""
Apparence de l'interface Pulse : noir et blanc, police à chasse fixe, angles droits.

Les règles sont posées sur chaque conteneur Pulse (en-tête, pages, journal), jamais sur la fenêtre
entière : la page « Console » (la console d'origine de VoiceConnector) garde son thème.
"""

from __future__ import annotations

from PySide6.QtGui import QFont

BLACK = "#000000"
WHITE = "#ffffff"
LINE = "#555555"
DIM = "#aaaaaa"
GOLD = "#e0bd72"           # la marque « PULSE »
HOVER_BG = "#222222"
FAINT = "#333333"

MONO_FAMILIES = ("Consolas", "Cascadia Mono", "DejaVu Sans Mono", "Liberation Mono", "Courier New")
MONO_CSS = ", ".join(f'"{family}"' for family in MONO_FAMILIES) + ", monospace"
BRAND_FAMILIES = ("Bahnschrift", "Segoe UI", "DejaVu Sans")


def mono_font(pixel_size: int = 12, bold: bool = False, italic: bool = False) -> QFont:
    font = QFont()
    font.setFamilies(list(MONO_FAMILIES))
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPixelSize(pixel_size)
    font.setBold(bold)
    font.setItalic(italic)
    return font


STYLESHEET = f"""
QWidget {{
    background: {BLACK}; color: {WHITE};
    font-family: {MONO_CSS}; font-size: 12px;
}}
QLabel {{ background: transparent; }}
QLabel[dim="true"] {{ color: {DIM}; }}
QLabel[kind="title"] {{ font-weight: bold; }}
QLabel[kind="brand"] {{ color: {GOLD}; font-size: 16px; font-weight: bold; }}
QLabel[kind="chname"] {{ font-weight: bold; font-size: 11px; }}
QFrame[kind="col"], QFrame[kind="box"], QFrame[kind="chan"] {{ border: 1px solid {LINE}; }}
QFrame[kind="col"] QLabel, QFrame[kind="box"] QLabel, QFrame[kind="chan"] QLabel {{ border: none; }}

QPushButton {{
    background: {BLACK}; color: {WHITE}; border: 1px solid {LINE};
    padding: 3px 10px; border-radius: 0;
}}
QPushButton:hover {{ border-color: {WHITE}; }}
QPushButton:disabled {{ color: #666666; border-color: {FAINT}; }}
QPushButton:checked {{ background: {WHITE}; color: {BLACK}; border-color: {WHITE}; }}
QPushButton[kind="tab"] {{ padding: 5px 14px; font-weight: bold; }}
QPushButton[kind="tiny"] {{ padding: 1px 5px; font-size: 11px; }}
QPushButton[kind="tiny"][bus="B"] {{ border-style: dashed; }}
QPushButton[kind="red"] {{ background: {WHITE}; color: {BLACK}; font-weight: bold; border-color: {WHITE}; }}
QPushButton[kind="red"]:disabled {{ background: {FAINT}; color: #666666; }}
QPushButton[kind="dot"] {{
    min-width: 24px; max-width: 24px; min-height: 24px; max-height: 24px;
    border-radius: 12px; padding: 0;
}}
QPushButton[kind="dot"][bus="B"] {{ border-style: dashed; }}
QPushButton[kind="dot"][warn="true"] {{ border-style: dotted; }}
QPushButton[kind="link"] {{ border: none; text-align: left; font-weight: bold; padding: 2px 0; }}
QPushButton[kind="link"]:hover {{ text-decoration: underline; }}
QPushButton[kind="fxrow"] {{ border: none; text-align: left; padding: 2px 6px; }}
QPushButton[kind="fxrow"]:hover {{ background: {HOVER_BG}; }}
QPushButton[kind="fxrow"][off="true"] {{ color: {DIM}; }}

QLineEdit {{
    background: {BLACK}; color: {WHITE}; border: 1px solid {LINE}; padding: 3px 6px;
    selection-background-color: {WHITE}; selection-color: {BLACK};
}}
QLineEdit:focus {{ border-color: {WHITE}; }}
QComboBox {{ background: {BLACK}; color: {WHITE}; border: 1px solid {LINE}; padding: 3px 6px; min-width: 7em; }}
QComboBox:hover {{ border-color: {WHITE}; }}
QComboBox::drop-down {{ border: none; width: 16px; }}
QComboBox QAbstractItemView {{
    background: {BLACK}; color: {WHITE}; border: 1px solid {WHITE};
    selection-background-color: {WHITE}; selection-color: {BLACK};
}}
QPlainTextEdit {{ background: {BLACK}; color: {DIM}; border: none; }}

QSlider::groove:horizontal {{ height: 2px; background: {LINE}; }}
QSlider::sub-page:horizontal {{ background: {WHITE}; height: 2px; }}
QSlider::handle:horizontal {{ background: {WHITE}; width: 10px; margin: -5px 0; }}
QSlider::groove:vertical {{ width: 2px; background: {LINE}; }}
QSlider::add-page:vertical {{ background: {WHITE}; width: 2px; }}
QSlider::handle:vertical {{ background: {WHITE}; height: 10px; margin: 0 -5px; }}

QScrollArea {{ border: none; background: {BLACK}; }}
QScrollBar:vertical {{ background: {BLACK}; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {LINE}; min-height: 24px; }}
QScrollBar:horizontal {{ background: {BLACK}; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {LINE}; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: {BLACK}; }}

QMenu {{ background: {BLACK}; color: {WHITE}; border: 1px solid {WHITE}; padding: 3px 0; }}
QMenu::item {{ padding: 4px 18px 4px 12px; background: {BLACK}; }}
QMenu::item:selected {{ background: {WHITE}; color: {BLACK}; }}
QMenu::item:disabled {{ color: {DIM}; background: {BLACK}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 3px 0; }}
QToolTip {{ background: {BLACK}; color: {WHITE}; border: 1px solid {WHITE}; padding: 2px 4px; }}
"""
