"""
Apparence de l'écran principal de VoiceConnector : thème sombre bleu nuit, accents bleu → turquoise
(les couleurs du logo), cartes arrondies, police Inter.

Les règles sont posées sur chaque conteneur de l'écran (en-tête, pages, journal), jamais sur la fenêtre
entière : la page « Console » (la console d'origine de VoiceConnector) garde son thème.

Tous les widgets sont transparents par défaut : seules les cartes (`kind="col" | "box" | "chan" | "row"`),
les champs de saisie et les menus ont un fond. Ça évite les rectangles de deux teintes à l'intérieur d'une
carte.

Les cartes, champs et boutons ont une opacité réglable (`stylesheet(opacity)`) : avec un fond d'écran, on
baisse l'opacité des panneaux pour voir l'image à travers (réglage « Opacité des panneaux »).

La couleur d'accent (bleu → turquoise par défaut) se change à chaud avec `set_accent` : les modules lisent
`style.TEAL`, `style.BLUE`… au moment de dessiner, et `stylesheet()` les relit à chaque appel.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFont

from core import config
from core import pulse_model as pm

# --- palette -----------------------------------------------------------------------------------
BG = "#0a111f"             # fond de la fenêtre
SURFACE = "#101a2e"        # cartes
SURFACE_2 = "#16233b"      # boutons, lignes dans une carte
SURFACE_3 = "#1d2f50"      # survol
TRACK = "#0b1424"          # fond des VU-mètres
LINE = "#22314d"           # bordures
LINE_HI = "#36496e"        # bordures actives
TEXT = "#e9f1fb"
DIM = "#8d9db8"
DISABLED = "#5b6b86"
BLUE = "#1f7fb5"           # bleu du logo
BLUE_SOFT = "#4aa3dc"
TEAL = "#2fc4d0"           # turquoise du logo
GREEN = "#34d399"
AMBER = "#f5b942"
RED = "#ef4444"
ON_ACCENT = "#04141f"      # texte posé sur un fond turquoise ou ambre

# Anciens noms, gardés pour les modules qui les importent encore
BLACK, WHITE, FAINT, HOVER_BG = BG, TEXT, LINE, SURFACE_3


def _gradient(horizontal: bool) -> str:
    axis = "x1:0, y1:0, x2:1, y2:0" if horizontal else "x1:0, y1:1, x2:0, y2:0"
    return f"qlineargradient({axis}, stop:0 {BLUE}, stop:1 {TEAL})"


GRADIENT = _gradient(True)
GRADIENT_UP = _gradient(False)


def set_accent(key: str) -> pm.Accent:
    """Change la couleur d'accent (clé de `pm.ACCENTS` ; une clé inconnue donne l'accent d'origine).
    Les feuilles de style déjà posées gardent l'ancienne : l'appelant les refait avec `stylesheet()`."""
    global BLUE, BLUE_SOFT, TEAL, GRADIENT, GRADIENT_UP
    accent = pm.accent_by_key(key)
    BLUE, BLUE_SOFT, TEAL = accent.blue, accent.soft, accent.teal
    GRADIENT, GRADIENT_UP = _gradient(True), _gradient(False)
    return accent


def brand_html() -> str:
    """Le nom « VOICECONNECTOR » aux couleurs de l'accent en cours."""
    return (f'<span style="color:{BLUE_SOFT}">VOICE</span>'
            f'<span style="color:{TEAL}; font-weight:500">CONNECTOR</span>')


# --- polices -----------------------------------------------------------------------------------
UI_FAMILIES = ("Inter", "Segoe UI", "DejaVu Sans")
UI_CSS = ", ".join(f'"{family}"' for family in UI_FAMILIES) + ", sans-serif"
MONO_FAMILIES = ("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Liberation Mono", "Courier New")
MONO_CSS = ", ".join(f'"{family}"' for family in MONO_FAMILIES) + ", monospace"


def ui_font(pixel_size: int = 12, bold: bool = False, italic: bool = False) -> QFont:
    font = QFont()
    font.setFamilies(list(UI_FAMILIES))
    font.setPixelSize(pixel_size)
    font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    font.setItalic(italic)
    return font


def mono_font(pixel_size: int = 12, bold: bool = False, italic: bool = False) -> QFont:
    font = QFont()
    font.setFamilies(list(MONO_FAMILIES))
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPixelSize(pixel_size)
    font.setBold(bold)
    font.setItalic(italic)
    return font


def rgba(color: str, alpha: float) -> str:
    """« #101a2e » + 0,8 → « rgba(16, 26, 46, 204) » : la forme que comprennent les feuilles de style Qt."""
    color = color.lstrip("#")
    red, green, blue = (int(color[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({red}, {green}, {blue}, {round(max(0.0, min(1.0, alpha)) * 255)})"


def _chevron() -> str:
    """Flèche des listes déroulantes (image livrée dans assets/) ; « none » si le fichier manque."""
    for path in (config.resource_path("assets/ui_chevron.png"),
                 Path(__file__).resolve().parent.parent / "assets" / "ui_chevron.png"):
        if Path(path).is_file():
            return f'url("{Path(path).as_posix()}")'
    return "none"


def stylesheet(opacity: float = 1.0) -> str:
    """La feuille de style de l'écran principal. `opacity` (0,4 … 1) est celle des cartes ; les boutons,
    champs et menus restent un peu plus pleins pour rester lisibles sur une image."""
    opacity = max(0.0, min(1.0, float(opacity)))
    firm = min(1.0, opacity + 0.15)
    CARD, ROW = rgba(SURFACE, opacity), rgba(SURFACE_2, opacity)
    BTN, FIELD, LOG = rgba(SURFACE_2, firm), rgba(SURFACE, firm), rgba(TRACK, min(1.0, opacity + 0.1))
    return f"""
QWidget {{
    background: transparent; color: {TEXT};
    font-family: {UI_CSS}; font-size: 12px;
}}
QLabel {{ background: transparent; }}
QLabel[dim="true"] {{ color: {DIM}; }}
QLabel[kind="title"] {{ font-weight: 600; }}
QLabel[kind="title"][virtual="true"] {{ color: {DIM}; font-style: italic; }}
QLabel[kind="h1"] {{ font-weight: 700; font-size: 18px; color: {TEXT}; }}
QLabel[kind="heading"] {{ font-weight: 600; font-size: 13px; color: {TEXT}; }}
QLabel[kind="caption"] {{ color: {DIM}; font-size: 11px; font-weight: 600; }}
QLabel[kind="brand"] {{ font-size: 21px; font-weight: 700; }}
QLabel[kind="num"] {{ font-family: {MONO_CSS}; font-size: 11px; color: {DIM}; }}
QLabel[kind="chname"] {{ font-weight: 600; font-size: 11px; }}
QLabel[kind="stats"] {{ color: {DIM}; font-size: 11px; }}
QLabel[kind="value"] {{ font-family: {MONO_CSS}; font-size: 12px; font-weight: 600; color: {TEXT}; }}

/* ---- cartes ------------------------------------------------------------------------------ */
QFrame[kind="col"], QFrame[kind="box"], QFrame[kind="chan"] {{
    background: {CARD}; border: 1px solid {LINE}; border-radius: 14px;
}}
QFrame[kind="col"] QLabel, QFrame[kind="box"] QLabel, QFrame[kind="chan"] QLabel {{ border: none; }}
QFrame[kind="col"] QLabel[kind="preview"], QFrame[kind="box"] QLabel[kind="preview"] {{
    background: {TRACK}; border: 1px solid {LINE_HI}; border-radius: 10px; color: {DIM}; font-size: 11px;
}}
QFrame[kind="row"] {{ background: {ROW}; border: 1px solid transparent; border-radius: 10px; }}
QFrame[kind="row"]:hover {{ background: {SURFACE_3}; }}
QFrame[kind="row"][selected="true"] {{ border: 1px solid {TEAL}; }}
QFrame[kind="row"] QLabel {{ border: none; }}
QFrame[kind="seg"] {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 14px; }}
QFrame[kind="pill"] {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 17px; }}
QFrame[kind="pill"] QLabel {{ border: none; }}
QFrame[kind="dock"] {{ background: {CARD}; border: none; border-top: 1px solid {LINE}; }}
QFrame[kind="dock"] QLabel {{ border: none; }}
QFrame[kind="rule"] {{ background: {LINE}; border: none; }}

/* ---- boutons ----------------------------------------------------------------------------- */
QPushButton {{
    background: {BTN}; color: {TEXT}; border: 1px solid {LINE}; border-radius: 9px;
    padding: 7px 14px; font-weight: 600;
}}
QPushButton:hover {{ border-color: {TEAL}; background: {SURFACE_3}; }}
QPushButton:pressed {{ background: {LINE}; }}
QPushButton:disabled {{ color: {DISABLED}; background: {CARD}; border-color: {LINE}; }}
QPushButton:checked {{ background: {GRADIENT}; color: #ffffff; border-color: {TEAL}; }}

QPushButton[kind="tab"] {{
    background: transparent; border: none; border-radius: 10px; padding: 8px 18px;
    color: {DIM}; font-size: 11px; font-weight: 600;
}}
QPushButton[kind="tab"]:hover {{ color: {TEXT}; background: {SURFACE_2}; }}
QPushButton[kind="tab"]:checked {{ background: {GRADIENT}; color: #ffffff; }}

QPushButton[kind="nav"] {{
    background: transparent; border: none; border-radius: 9px; padding: 9px 12px; text-align: left;
    color: {DIM}; font-size: 12px; font-weight: 600;
}}
QPushButton[kind="nav"]:hover {{ color: {TEXT}; background: {SURFACE_2}; }}
QPushButton[kind="nav"]:checked {{ background: {GRADIENT}; color: #ffffff; }}
QPushButton[kind="nav"][dim="true"] {{ color: {DISABLED}; }}

QPushButton[kind="tiny"] {{
    min-width: 18px; min-height: 20px; max-height: 20px; padding: 0 6px; font-size: 11px; border-radius: 6px;
}}
QPushButton[kind="tiny"][bus="B"] {{ border-style: dashed; }}
QPushButton[kind="tiny"]:checked {{ background: {TEAL}; color: {ON_ACCENT}; border-color: {TEAL}; }}
QPushButton[kind="tiny"][bus="B"]:checked {{ background: {BLUE_SOFT}; border-color: {BLUE_SOFT}; }}
QPushButton[role="mute"]:checked {{ background: {RED}; color: #ffffff; border-color: {RED}; }}
QPushButton[role="solo"]:checked {{ background: {AMBER}; color: {ON_ACCENT}; border-color: {AMBER}; }}

QPushButton[kind="red"] {{
    background: rgba(239, 68, 68, 38); color: #ff9a9a; border: 1px solid {RED}; font-weight: 700;
}}
QPushButton[kind="red"]:hover {{ background: {RED}; color: #ffffff; border-color: {RED}; }}
QPushButton[kind="red"]:disabled {{ background: {CARD}; color: {DISABLED}; border-color: {LINE}; }}

QPushButton[kind="dot"] {{
    min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px;
    border-radius: 13px; padding: 0; background: {FIELD}; border: 2px solid {LINE_HI};
}}
QPushButton[kind="dot"]:hover {{ border-color: {TEAL}; }}
QPushButton[kind="dot"]:checked {{ background: {TEAL}; border-color: {TEAL}; }}
QPushButton[kind="dot"][bus="B"] {{ border-style: dashed; }}
QPushButton[kind="dot"][bus="B"]:checked {{ background: {BLUE_SOFT}; border-color: {BLUE_SOFT}; }}
QPushButton[kind="dot"][warn="true"] {{ border-style: dotted; border-color: {AMBER}; }}

QPushButton[kind="ghost"] {{
    background: transparent; border: none; color: {DIM}; font-size: 11px; padding: 4px 8px;
}}
QPushButton[kind="ghost"]:hover {{ color: {TEAL}; background: transparent; }}

QPushButton[kind="link"] {{
    background: transparent; border: none; text-align: left; font-weight: 600; padding: 2px 0; color: {TEXT};
}}
QPushButton[kind="link"]:hover {{ color: {TEAL}; background: transparent; }}
QPushButton[kind="link"]:disabled {{ background: transparent; color: {DIM}; }}
QPushButton[kind="fxrow"] {{
    background: {SURFACE_2}; border: none; border-radius: 7px; text-align: left; padding: 5px 9px;
    font-weight: 500;
}}
QPushButton[kind="fxrow"]:hover {{ background: {SURFACE_3}; color: {TEAL}; }}
QPushButton[kind="fxrow"][off="true"] {{ color: {DISABLED}; }}
QPushButton[kind="add"] {{
    background: transparent; border: 1px dashed {LINE_HI}; color: {DIM}; padding: 5px 9px;
}}
QPushButton[kind="add"]:hover {{ color: {TEAL}; border-color: {TEAL}; background: transparent; }}

QCheckBox {{ spacing: 8px; font-weight: 600; }}
QCheckBox::indicator {{
    width: 18px; height: 18px; border-radius: 6px; border: 1px solid {LINE_HI}; background: {FIELD};
}}
QCheckBox::indicator:hover {{ border-color: {TEAL}; }}
QCheckBox::indicator:checked {{ background: {GRADIENT}; border-color: {TEAL}; }}
QCheckBox:disabled {{ color: {DISABLED}; }}
QCheckBox::indicator:disabled {{ background: {CARD}; border-color: {LINE}; }}

/* ---- champs ------------------------------------------------------------------------------ */
QLineEdit {{
    background: {FIELD}; color: {TEXT}; border: 1px solid {LINE}; border-radius: 9px; padding: 7px 10px;
    selection-background-color: {TEAL}; selection-color: {ON_ACCENT};
}}
QLineEdit:focus {{ border-color: {TEAL}; }}
QComboBox {{
    background: {FIELD}; color: {TEXT}; border: 1px solid {LINE}; border-radius: 9px;
    padding: 7px 28px 7px 10px; min-width: 7em;
}}
QComboBox:hover, QComboBox:on {{ border-color: {TEAL}; }}
QComboBox::drop-down {{ border: none; width: 26px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: {_chevron()}; width: 12px; height: 8px; }}
QComboBox QFrame {{ background: {SURFACE_2}; border: 1px solid {LINE_HI}; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; color: {TEXT}; border: none; padding: 4px; outline: 0;
    selection-background-color: {BLUE}; selection-color: #ffffff;
}}
QPlainTextEdit {{
    background: {LOG}; color: {DIM}; border: 1px solid {LINE}; border-radius: 10px; padding: 6px 8px;
    font-family: {MONO_CSS}; font-size: 11px;
    selection-background-color: {TEAL}; selection-color: {ON_ACCENT};
}}

/* ---- curseurs ---------------------------------------------------------------------------- */
QSlider::groove:horizontal {{ height: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {GRADIENT}; height: 4px; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {TEXT}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{ background: {TEAL}; }}
QSlider::groove:vertical {{ width: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::add-page:vertical {{ background: {GRADIENT_UP}; width: 4px; border-radius: 2px; }}
QSlider::handle:vertical {{
    background: {TEXT}; width: 14px; height: 14px; margin: 0 -5px; border-radius: 7px;
}}
QSlider::handle:vertical:hover {{ background: {TEAL}; }}

/* ---- défilement -------------------------------------------------------------------------- */
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {LINE_HI}; min-height: 28px; border-radius: 3px; }}
QScrollBar::handle:vertical:hover {{ background: {TEAL}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {LINE_HI}; min-width: 28px; border-radius: 3px; }}
QScrollBar::handle:horizontal:hover {{ background: {TEAL}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---- menus et bulles --------------------------------------------------------------------- */
QMenu {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {LINE_HI}; padding: 5px 0; }}
QMenu::item {{ padding: 6px 22px 6px 14px; background: transparent; }}
QMenu::item:selected {{ background: {BLUE}; color: #ffffff; }}
QMenu::item:disabled {{ color: {DIM}; background: transparent; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {LINE_HI}; padding: 4px 6px; }}
"""

