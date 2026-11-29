"""
Pages de l'écran principal : Patchbay (la page principale), Effets.

La page principale réunit ce qui était réparti sur le tableau de bord, le mixeur et la matrice : une ligne
de mixage par entrée (nom, VU-mètre, gain, Muet, Solo) posée à côté du patchbay qui la relie à ses sorties,
les réglages fins de l'entrée sélectionnée (envois, panoramique, compresseur, gate), les effets de chaque
entrée et le journal des actions.

Chaque page reçoit le contexte de la console (noms, sorties, capacités du moteur) quand les tranches
sont (re)créées, puis les paramètres et les niveaux des moteurs. Les actions de l'utilisateur
repartent vers `ctl` (la vue principale), qui les envoie au moteur et les écrit dans le journal.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from core import pulse_model as pm
from core.mixer_model import MixerLevels, MixerParams, StripParams
from ui import pulse_widgets as pw

PAGE_MARGIN = 16               # marge autour de chaque page
GAP = 12                       # espace entre deux cartes
CARD_PAD = 14                  # marge intérieure d'une carte
ROW_H = pm.PATCH_ROW_H - pm.PATCH_ROW_GAP     # hauteur d'une ligne de mixage : le port du patchbay est à son milieu
STRIPS_MIN_WIDTH = 300         # largeur des lignes de mixage (elles s'élargissent avec la fenêtre, jusqu'à…)
STRIPS_MAX_WIDTH = 440         # … cette largeur à côté du patchbay,
STRIPS_SOLO_WIDTH = 640        # … et celle-ci quand il n'y a pas de patchbay (mode autonome)
SIDE_WIDTH = 320               # colonne de droite : effets et journal
LOG_MIN_HEIGHT = 130


@dataclass
class PulseContext:
    """Ce que les pages savent de la console en cours."""

    names: list[str] = field(default_factory=list)
    virtual: list[bool] = field(default_factory=list)
    outputs: tuple[pm.Output, ...] = ()
    routing: bool = True          # le moteur a des bus (Voicemeeter) : Patchbay, envois
    pan: bool = True
    dynamics: bool = True
    fx: bool = True               # le moteur a une chaîne d'effets
    engine_title: str = "VOICEMEETER"
    master_title: str = "CASQUE"


def make_label(text: str = "", kind: str = "", dim: bool = False, center: bool = False) -> QLabel:
    label = QLabel(text)
    if kind:
        label.setProperty("kind", kind)
    if dim:
        label.setProperty("dim", True)
    if center:
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


def make_frame(kind: str) -> QFrame:
    frame = QFrame()
    frame.setProperty("kind", kind)
    return frame


def make_card(title: str = "", kind: str = "col") -> tuple[QFrame, QVBoxLayout]:
    """Une carte arrondie (titre facultatif) et sa disposition verticale, avec des marges régulières."""
    frame = make_frame(kind)
    box = QVBoxLayout(frame)
    box.setContentsMargins(CARD_PAD, CARD_PAD - 2, CARD_PAD, CARD_PAD)
    box.setSpacing(10)
    if title:
        box.addWidget(make_label(title, kind="caption"))
    return frame, box


def page_layout(page: QWidget) -> QVBoxLayout:
    layout = QVBoxLayout(page)
    layout.setContentsMargins(PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN)
    layout.setSpacing(GAP)
    return layout


def make_scroll(horizontal: bool = False) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    if not horizontal:
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return scroll


def replace_content(scroll: QScrollArea, widget: QWidget) -> None:
    """Remplace le contenu d'une zone défilante. L'ancien est détruit plus tard (`deleteLater`) :
    l'action qui a provoqué le remplacement est peut-être encore en cours dans l'un de ses boutons."""
    old = scroll.takeWidget()
    scroll.setWidget(widget)
    if old is not None:
        old.hide()
        old.deleteLater()


def set_property(widget: QWidget, name: str, value) -> None:
    """Change une propriété lue par la feuille de style (`[selected="true"]`) et fait redessiner le widget."""
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


# --------------------------------------------------------------------------- #
# Commandes d'une entrée
# --------------------------------------------------------------------------- #
class StripControls:
    """Les commandes d'une entrée : VU-mètre, curseur de gain, Muet et Solo (et un bouton par envoi si on
    le demande). Le conteneur les range ; cette classe les crée, les relie à `ctl` et les tient à jour."""

    def __init__(self, ctl, index: int, outputs: tuple[pm.Output, ...], routing: bool = True) -> None:
        self.index = index
        self.meter = pw.MeterBar(False)
        self.slider = pw.ResetSlider(Qt.Orientation.Horizontal, 0)
        self.slider.setRange(*pm.GAIN_SLIDER_RANGE)
        self.slider.setSingleStep(pm.GAIN_SLIDER_STEP)
        self.slider.setPageStep(pm.GAIN_SLIDER_STEP * 4)
        self.slider.setToolTip("Gain (double-clic : 0 dB)")
        self.db_label = make_label("0.0 dB", kind="num", center=True)
        self.mute = pw.toggle_button("M", tip="Muet", role="mute")
        self.solo = pw.toggle_button("S", tip="Solo", role="solo")
        self.routes: list[QPushButton] = []
        if routing:
            for output in outputs:
                button = pw.toggle_button(output.bus or output.label, tip=f"Envoi vers {output.title}",
                                          bus=output.kind)
                button.clicked.connect(lambda checked=False, j=output.index: ctl.set_route(index, j, checked))
                self.routes.append(button)
        self.slider.valueChanged.connect(lambda value: self._on_gain(ctl, value))
        self.mute.clicked.connect(lambda checked=False: ctl.set_mute(index, checked))
        self.solo.clicked.connect(lambda checked=False: ctl.set_solo(index, checked))

    def _on_gain(self, ctl, value: int) -> None:
        db = pm.slider_to_gain(value)
        self.db_label.setText(pm.format_db(db))
        ctl.set_gain(self.index, db)

    def apply(self, strip: StripParams, solo: bool) -> None:
        self.slider.set_quiet(pm.gain_to_slider(strip.gain))
        if not self.slider.isSliderDown():
            self.db_label.setText(pm.format_db(strip.gain))
        pw.set_checked(self.mute, strip.mute)
        pw.set_checked(self.solo, solo)
        for j, button in enumerate(self.routes):
            pw.set_checked(button, j < len(strip.routes) and bool(strip.routes[j]))

    def apply_levels(self, pair) -> None:
        self.meter.set_percent(pm.stereo_percent(pair))


class Page(QWidget):
    """Interface commune des pages (rien à faire par défaut)."""

    def rebuild(self, ctx: PulseContext) -> None:
        pass

    def apply_params(self, params: MixerParams, solos: list[bool]) -> None:
        pass

    def apply_levels(self, levels: MixerLevels) -> None:
        pass

    def apply_names(self, names: list[str]) -> None:
        pass


class _MasterCtl:
    """Le curseur du casque règle le gain du bus casque, pas celui d'une entrée."""

    def __init__(self, ctl) -> None:
        self._ctl = ctl

    def set_gain(self, _index: int, db: float) -> None:
        self._ctl.set_headphone(db)

    def set_mute(self, *_args) -> None:
        pass

    def set_solo(self, *_args) -> None:
        pass

    def set_route(self, *_args) -> None:
        pass


# --------------------------------------------------------------------------- #
# Page principale : lignes de mixage et patchbay
# --------------------------------------------------------------------------- #
class StripRow(QFrame):
    """Une entrée sur une ligne de mixage : nom, dB, Muet et Solo au-dessus, VU-mètre et curseur de gain
    dessous. Sa hauteur est fixe (`ROW_H`) : le port du patchbay est pile à son milieu. Un clic sur la
    ligne la sélectionne (ses réglages fins s'affichent sous le patchbay) ; le clic droit ouvre son menu.
    La ligne du casque n'a ni Muet ni Solo, et ne se sélectionne pas."""

    def __init__(self, ctl, index: int, name: str, *, virtual: bool = False, master: bool = False,
                 on_select: Callable[[int], None] | None = None) -> None:
        super().__init__()
        self.setProperty("kind", "row")
        self.setProperty("selected", False)
        self.setFixedHeight(ROW_H)
        self._ctl, self._index, self._master, self._on_select = ctl, index, master, on_select
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 7, 12, 7)
        box.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(5)
        self.name_label = make_label("", kind="title")
        self.name_label.setProperty("virtual", bool(virtual))      # entrée virtuelle : nom grisé, en italique
        self.name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.controls = StripControls(_MasterCtl(ctl) if master else ctl, index, (), routing=False)
        self.controls.db_label.setFixedWidth(58)
        self.controls.db_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.controls.slider.setFixedHeight(16)
        top.addWidget(self.name_label, 1)
        top.addWidget(self.controls.db_label)
        top.addSpacing(4)
        top.addWidget(self.controls.mute)
        top.addWidget(self.controls.solo)
        if master:
            self.controls.mute.hide()
            self.controls.solo.hide()
        box.addLayout(top)
        box.addWidget(self.controls.meter)
        box.addWidget(self.controls.slider)
        self.set_name(name)

    def set_name(self, name: str) -> None:
        self.name_label.setText(pw.elide(name, 150, 12, True))
        self.name_label.setToolTip(name)

    def set_selected(self, on: bool) -> None:
        set_property(self, "selected", bool(on))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._on_select is not None and not self._master and event.button() == Qt.MouseButton.LeftButton:
            self._on_select(self._index)
        super().mousePressEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if self._master:
            event.ignore()
            return
        self._ctl.strip_menu(self._index, event.globalPos())
        event.accept()


class _Knob:
    """Un curseur nommé, avec sa valeur écrite à droite (panoramique, compresseur, gate). Le double-clic
    le remet à zéro (neutre) ; `show_value` range une valeur venue du moteur sans rien lui renvoyer."""

    def __init__(self, title: str, value_range: tuple[int, int], tip: str, to_slider: Callable[[float], int],
                 from_slider: Callable[[int], float], fmt: Callable[[float], str],
                 send: Callable[[float], None]) -> None:
        self._to_slider, self._from_slider, self._fmt, self._send = to_slider, from_slider, fmt, send
        self.group = QWidget()
        row = QHBoxLayout(self.group)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        caption = make_label(title, kind="caption")
        caption.setFixedWidth(38)
        self.slider = pw.ResetSlider(Qt.Orientation.Horizontal, 0)
        self.slider.setRange(*value_range)
        self.slider.setToolTip(f"{tip} (double-clic : neutre)")
        self.value = make_label(fmt(from_slider(0)), kind="num")
        self.value.setFixedWidth(46)
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.slider.valueChanged.connect(self._changed)
        row.addWidget(caption)
        row.addWidget(self.slider, 1)
        row.addWidget(self.value)

    def _changed(self, number: int) -> None:
        value = self._from_slider(number)
        self.value.setText(self._fmt(value))
        self._send(value)

    def show_value(self, value: float) -> None:
        self.slider.set_quiet(self._to_slider(value))
        if not self.slider.isSliderDown():
            self.value.setText(self._fmt(value))


class StripInspector(QFrame):
    """Les réglages fins de l'entrée sélectionnée : envois vers les sorties, panoramique, compresseur et
    gate. C'est ce que montrait l'ancien Mixeur, et les envois remplacent les pastilles de la Matrice."""

    def __init__(self, ctl) -> None:
        super().__init__()
        self.setProperty("kind", "box")
        self._ctl = ctl
        self._ctx = PulseContext()
        self._index = 0
        self._routes: list[QPushButton] = []
        box = QVBoxLayout(self)
        box.setContentsMargins(CARD_PAD, 10, CARD_PAD, 12)
        box.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(make_label("ENTRÉE SÉLECTIONNÉE", kind="caption"))
        self.title = make_label("", kind="heading")
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head.addWidget(self.title, 1)
        self.routes_caption = make_label("ENVOIS", kind="caption")
        head.addWidget(self.routes_caption)
        self._routes_box = QHBoxLayout()
        self._routes_box.setSpacing(4)
        head.addLayout(self._routes_box)
        box.addLayout(head)

        self.sliders = QWidget()
        row = QHBoxLayout(self.sliders)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(22)
        self.pan = _Knob("PAN", pm.PAN_SLIDER_RANGE, "Panoramique", pm.pan_to_slider, pm.slider_to_pan,
                         lambda x: f"{x:+.2f}", lambda value: ctl.set_pan(self._index, value))
        self.comp = _Knob("COMP", pm.KNOB_SLIDER_RANGE, "Compresseur", pm.knob_to_slider, pm.slider_to_knob,
                          lambda x: f"{x:.1f}", lambda value: ctl.set_comp(self._index, value))
        self.gate = _Knob("GATE", pm.KNOB_SLIDER_RANGE, "Gate", pm.knob_to_slider, pm.slider_to_knob,
                          lambda x: f"{x:.1f}", lambda value: ctl.set_gate(self._index, value))
        for knob in (self.pan, self.comp, self.gate):
            row.addWidget(knob.group, 1)
        box.addWidget(self.sliders)

    def rebuild(self, ctx: PulseContext) -> None:
        """Un bouton d'envoi par sortie (A1, B1…), refaits quand les sorties changent."""
        self._ctx = ctx
        while self._routes_box.count():
            item = self._routes_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._routes = []
        if ctx.routing:
            for output in ctx.outputs:
                button = pw.toggle_button(output.bus or output.label, tip=f"Envoi vers {output.title}",
                                          bus=output.kind)
                button.clicked.connect(
                    lambda checked=False, j=output.index: self._ctl.set_route(self._index, j, checked))
                self._routes.append(button)
                self._routes_box.addWidget(button)
        self.routes_caption.setVisible(bool(self._routes))

    def show_strip(self, index: int, name: str, strip: StripParams | None) -> None:
        self._index = index
        self.title.setText(name)
        if strip is None:                         # le moteur n'a encore rien envoyé
            self.sliders.setVisible(False)
            return
        for j, button in enumerate(self._routes):
            pw.set_checked(button, j < len(strip.routes) and bool(strip.routes[j]))
        pan = strip.pad("pan") if self._ctx.pan else None
        dynamics = strip.dynamics if self._ctx.dynamics else None
        self.pan.group.setVisible(pan is not None)
        self.comp.group.setVisible(dynamics is not None)
        self.gate.group.setVisible(dynamics is not None)
        self.sliders.setVisible(pan is not None or dynamics is not None)
        if pan is not None:
            self.pan.show_value(pan[0])
        if dynamics is not None:
            self.comp.show_value(dynamics[0])
            self.gate.show_value(dynamics[1])


class PatchbayPage(Page):
    """La page principale. À gauche, dans une carte : les lignes de mixage des entrées, le patchbay qui les
    relie aux sorties (chaque point d'entrée est à la hauteur de sa ligne) et, dessous, les réglages de
    l'entrée sélectionnée. À droite : les effets de chaque entrée et le journal des actions.

    Sans routage (mode autonome) il n'y a ni patchbay ni envois : il reste les lignes de mixage."""

    def __init__(self, ctl) -> None:
        super().__init__()
        self._ctl = ctl
        self._ctx = PulseContext()
        self._params: MixerParams | None = None
        self._selected = 0
        self._side_shown = (True, True)           # (effets, journal) : réglage « Affichage » des paramètres
        self.rows: list[StripRow] = []
        self.master: StripRow | None = None
        self._left: QWidget | None = None

        root = QHBoxLayout(self)
        root.setContentsMargins(PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN)
        root.setSpacing(GAP)

        card, box = make_card()
        head = QHBoxLayout()
        self.engine_title = make_label("VOICEMEETER", kind="caption")
        self.tip_label = make_label("Tire un câble d'une entrée vers une sortie · clic sur un câble : le couper",
                                    dim=True)
        head.addWidget(self.engine_title)
        head.addStretch(1)
        head.addWidget(self.tip_label)
        box.addLayout(head)

        self.board = QWidget()                    # les lignes de mixage (à gauche) et le patchbay (à droite)
        self._board = QHBoxLayout(self.board)
        self._board.setContentsMargins(0, 0, 4, 6)
        self._board.setSpacing(0)
        self.patch = pw.PatchbayWidget(ctl)
        self._board.addWidget(self.patch, 3, Qt.AlignmentFlag.AlignTop)
        self._board.addStretch(0)
        self.scroll = make_scroll(horizontal=True)
        self.scroll.setWidget(self.board)
        box.addWidget(self.scroll, 1)

        self.inspector = StripInspector(ctl)
        box.addWidget(self.inspector)
        self.legend = make_label("Trait plein : bus A (matériel) · tirets : bus B (virtuel) · pointillés orange : "
                                 "entrée virtuelle vers un bus B (risque de boucle).", dim=True)
        self.legend.setWordWrap(True)
        box.addWidget(self.legend)
        root.addWidget(card, 1)

        self.side = QWidget()
        self.side.setFixedWidth(SIDE_WIDTH)
        side_box = QVBoxLayout(self.side)
        side_box.setContentsMargins(0, 0, 0, 0)
        side_box.setSpacing(GAP)
        self.fx_card, fx_box = make_card("EFFETS · PAR ENTRÉE")
        self.effects = EffectsPanel(ctl, columns=1)
        fx_box.addWidget(self.effects, 1)
        self.log_card, log_box = make_card()
        log_head = QHBoxLayout()
        log_head.addWidget(make_label("JOURNAL DES ACTIONS", kind="caption"))
        log_head.addStretch(1)
        clear = QPushButton("VIDER")
        clear.setProperty("kind", "ghost")
        clear.clicked.connect(lambda _checked=False: ctl.clear_log())
        log_head.addWidget(clear)
        log_box.addLayout(log_head)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        log_box.addWidget(self.log_view, 1)
        self.log_card.setMinimumHeight(LOG_MIN_HEIGHT)
        side_box.addWidget(self.fx_card, 3)
        side_box.addWidget(self.log_card, 1)
        root.addWidget(self.side)

    # ------------------------------------------------------------ construction
    def _build_strips(self, ctx: PulseContext, routing: bool) -> QWidget:
        """La colonne des lignes de mixage. L'espacement et le titre sont calculés pour que la ligne `i`
        commence à `PATCH_HEAD_H + i × PATCH_ROW_H` : c'est là que le patchbay place son port."""
        left = QWidget()
        left.setMinimumWidth(STRIPS_MIN_WIDTH)
        left.setMaximumWidth(STRIPS_MAX_WIDTH if routing else STRIPS_SOLO_WIDTH)
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(pm.PATCH_ROW_GAP)
        header = make_label("ENTRÉES", kind="caption")
        header.setFixedHeight(pm.PATCH_HEAD_H - pm.PATCH_ROW_GAP)
        header.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        column.addWidget(header)
        self.rows = []
        for index, name in enumerate(ctx.names):
            virtual = index < len(ctx.virtual) and bool(ctx.virtual[index])
            row = StripRow(self._ctl, index, name, virtual=virtual, on_select=self.select)
            row.set_selected(index == self._selected)
            self.rows.append(row)
            column.addWidget(row)
        rule = make_frame("rule")
        rule.setFixedHeight(1)
        column.addWidget(rule)
        self.master = StripRow(self._ctl, len(ctx.names), ctx.master_title.capitalize(), master=True)
        column.addWidget(self.master)
        column.addStretch(1)
        return left

    def rebuild(self, ctx: PulseContext) -> None:
        self._ctx = ctx
        routing = bool(ctx.routing and ctx.outputs)
        self.engine_title.setText(ctx.engine_title)
        for widget in (self.tip_label, self.legend, self.patch):
            widget.setVisible(routing)
        self.patch.configure(ctx.names, ctx.virtual, ctx.outputs if routing else ())
        self.inspector.rebuild(ctx)
        self._selected = min(self._selected, max(len(ctx.names) - 1, 0))
        if self._left is not None:                # l'ancienne colonne part d'abord : les indices du layout restent fixes
            self._board.removeWidget(self._left)
            self._left.hide()
            self._left.deleteLater()
        self._left = self._build_strips(ctx, routing)
        self._board.insertWidget(0, self._left, 2, Qt.AlignmentFlag.AlignTop)       # [lignes, patchbay, ressort]
        self._board.setStretch(2, 0 if routing else 1)
        self._update_side()
        self._show_selected()

    # ------------------------------------------------------- colonne de droite
    def set_side(self, effects: bool, log: bool) -> None:
        """Affiche ou cache les effets et le journal (réglage « Affichage » des paramètres)."""
        self._side_shown = (bool(effects), bool(log))
        self._update_side()

    def _update_side(self) -> None:
        effects, log = self._side_shown
        show_effects = effects and self._ctx.fx
        self.fx_card.setVisible(show_effects)
        self.log_card.setVisible(log)
        self.side.setVisible(show_effects or log)

    def show_log(self, text: str) -> None:
        self.log_view.setPlainText(text)

    # ------------------------------------------------------------- sélection
    def selected(self) -> int:
        return self._selected

    def select(self, index: int) -> None:
        """Choisit l'entrée dont les réglages fins s'affichent sous le patchbay."""
        if not 0 <= index < len(self.rows):
            return
        self._selected = index
        for position, row in enumerate(self.rows):
            row.set_selected(position == index)
        self._show_selected()

    def _show_selected(self) -> None:
        names, index = self._ctx.names, self._selected
        if not 0 <= index < len(names):
            self.inspector.setVisible(False)
            return
        strips = self._params.strips if self._params is not None else []
        self.inspector.setVisible(True)
        self.inspector.show_strip(index, names[index], strips[index] if index < len(strips) else None)

    # --------------------------------------------- interface commune des pages
    def apply_params(self, params: MixerParams, solos: list[bool]) -> None:
        self._params = params
        for index, (row, strip) in enumerate(zip(self.rows, params.strips)):
            row.controls.apply(strip, solos[index] if index < len(solos) else False)
        if self.master is not None:
            slider = self.master.controls.slider
            slider.set_quiet(pm.gain_to_slider(params.headphone_gain))
            if not slider.isSliderDown():
                self.master.controls.db_label.setText(pm.format_db(params.headphone_gain))
        self.patch.set_state(pm.routes_on(params, len(self._ctx.outputs)),
                             frozenset(i for i, strip in enumerate(params.strips) if strip.mute))
        self._show_selected()

    def apply_levels(self, levels: MixerLevels) -> None:
        for row, pair in zip(self.rows, levels.strips):
            row.controls.apply_levels(pair)
        if self.master is not None:
            self.master.controls.apply_levels(levels.master)

    def apply_names(self, names: list[str]) -> None:
        for row, name in zip(self.rows, names):
            row.set_name(name)
        self.patch.set_names(names)
        self._show_selected()


# --------------------------------------------------------------------------- #
# Effets
# --------------------------------------------------------------------------- #
class EffectsPanel(QWidget):
    """Les plugins de chaque entrée (REAPER, Equalizer APO…) : un clic ouvre la fenêtre du plugin, un
    clic droit propose bypass et suppression ; le titre de l'entrée active ou bypasse toute la chaîne."""

    def __init__(self, ctl, columns: int = 1) -> None:
        super().__init__()
        self._ctl = ctl
        self._columns = max(1, columns)
        self._tracks: list = []
        self._names: list[str] = []
        self._reaper_ok = True
        self._signature: tuple | None = None
        self._project_text, self._project_tip = "…", ""
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.project_button = QPushButton(self._project_text)
        self.project_button.clicked.connect(lambda _checked=False: ctl.project_clicked())
        refresh = QPushButton("↻")
        refresh.setFixedWidth(36)
        refresh.setToolTip("Relire les effets")
        refresh.clicked.connect(lambda _checked=False: self.refresh(force=True))
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("filtrer les plugins…")
        self.filter.textChanged.connect(lambda _text: self.refresh())
        top.addWidget(self.project_button)
        top.addWidget(refresh)
        top.addWidget(self.filter, 1)
        box.addLayout(top)
        self.summary = make_label("", dim=True)
        box.addWidget(self.summary)
        self.scroll = make_scroll()
        box.addWidget(self.scroll, 1)

    def set_project(self, text: str, tip: str = "") -> None:
        self._project_text, self._project_tip = text, tip
        self.project_button.setText(pw.elide(text, 220))
        self.project_button.setToolTip(tip or text)

    def set_tracks(self, tracks: list, names: list[str], reaper_ok: bool) -> None:
        self._tracks, self._names, self._reaper_ok = list(tracks), list(names), bool(reaper_ok)
        self.refresh()

    def refresh(self, force: bool = False) -> None:
        host, ctx = self._ctl.host, self._ctl.ctx
        query = self.filter.text()
        signature = (pm.fx_signature(self._tracks), tuple(self._names), self._reaper_ok, query,
                     ctx.fx, getattr(host, "manages_fx", False), getattr(host, "kind", ""))
        if not force and signature == self._signature:
            return
        self._signature = signature
        plugins, tracks = pm.fx_totals(self._tracks)
        container = QWidget()
        grid = QGridLayout(container)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(GAP)
        if not ctx.fx:
            self.summary.setText("")
            grid.addWidget(make_label("Pas d'effets dans ce mode (les volumes de Windows seulement).", dim=True),
                           0, 0)
        elif not getattr(host, "manages_fx", False):
            self.summary.setText("")
            what = ("Pas de moteur d'effets : Voicemeeter seul." if getattr(host, "kind", "") == "none"
                    else f"Les effets se règlent dans {getattr(host, 'label', 'le moteur')} : "
                         "le bouton ci-dessus l'ouvre.")
            grid.addWidget(make_label(what, dim=True), 0, 0)
        else:
            self.summary.setText(f"{plugins} plugin{'s' if plugins > 1 else ''} · "
                                 f"{tracks} entrée{'s' if tracks > 1 else ''} avec effets")
            shown = 0
            for index, name in enumerate(self._names):
                track = self._tracks[index] if index < len(self._tracks) else None
                box = self._track_box(index, name, track, query)
                if box is None:
                    continue
                grid.addWidget(box, shown // self._columns, shown % self._columns)
                shown += 1
            if not shown:
                grid.addWidget(make_label("Aucun plugin ne correspond.", dim=True), 0, 0)
        for column in range(self._columns):
            grid.setColumnStretch(column, 1)
        grid.setRowStretch(grid.rowCount(), 1)
        replace_content(self.scroll, container)

    def _track_box(self, index: int, name: str, track, query: str) -> QFrame | None:
        host = self._ctl.host
        latency = getattr(host, "fx_latency_ms", None)
        rows = pm.fx_rows(track, (lambda k, i=index: latency(i, k)) if callable(latency) else None)
        visible = [row for row in rows if pm.fx_matches(query, name, row)]
        if query.strip() and not visible:
            return None
        box = make_frame("box")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(5)
        suffix = f"  ({len(rows)})" if rows else ""
        if track is not None and not getattr(track, "fx_enabled", True):
            suffix += "  [CHAÎNE EN BYPASS]"
        title = QPushButton(f"{index + 1}. {name}{suffix}")
        title.setProperty("kind", "link")
        title.setEnabled(track is not None and self._reaper_ok)
        title.setToolTip("Clic : activer ou bypasser toute la chaîne d'effets de cette entrée")
        title.clicked.connect(lambda _checked=False, i=index: self._ctl.chain_toggle(i))
        layout.addWidget(title)
        if not rows:
            layout.addWidget(make_label("— aucun plugin —", dim=True))
        for row in visible:
            button = QPushButton(row.text)
            button.setProperty("kind", "fxrow")
            button.setProperty("off", not row.enabled)
            button.setEnabled(self._reaper_ok)
            button.setToolTip("Clic : ouvrir ou fermer la fenêtre du plugin · clic droit : options")
            button.clicked.connect(lambda _checked=False, i=index, k=row.index: self._ctl.fx_open(i, k))
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda pos, i=index, k=row.index, b=button: self._ctl.fx_menu(i, k, b.mapToGlobal(pos)))
            layout.addWidget(button)
        add = QPushButton(getattr(host, "add_label", "+ Ajouter un effet"))
        add.setProperty("kind", "add")
        add.setEnabled(self._reaper_ok)
        add.clicked.connect(lambda _checked=False, i=index: self._ctl.fx_add(i))
        layout.addWidget(add)
        return box


class EffectsPage(Page):
    def __init__(self, ctl) -> None:
        super().__init__()
        layout = page_layout(self)
        layout.addWidget(make_label("EFFETS · TRAITEMENT PAR ENTRÉE", kind="caption"))
        self.panel = EffectsPanel(ctl, columns=3)
        layout.addWidget(self.panel, 1)


def logo_pixmap(path: str, height: int) -> QPixmap | None:
    pixmap = QPixmap(path)
    if pixmap.isNull():
        return None
    return pixmap.scaledToHeight(height, Qt.TransformationMode.SmoothTransformation)

