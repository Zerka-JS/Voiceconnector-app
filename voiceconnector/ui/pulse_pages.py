"""
Pages de l'écran principal : Tableau de bord, Patchbay, Mixeur, Matrice, Effets.

Chaque page reçoit le contexte de la console (noms, sorties, capacités du moteur) quand les tranches
sont (re)créées, puis les paramètres et les niveaux des moteurs. Les actions de l'utilisateur
repartent vers `ctl` (la vue principale), qui les envoie au moteur et les écrit dans le journal.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from core import pulse_model as pm
from core.mixer_model import MixerLevels, MixerParams, StripParams
from ui import pulse_widgets as pw

CHANNEL_WIDTH = 104            # largeur minimale d'une tranche du mixeur (elles s'élargissent avec la fenêtre)
CHANNEL_MAX_WIDTH = 190
FADER_HEIGHT = 170
MATRIX_CELL = 96               # largeur d'une colonne de la matrice (une sortie)
MATRIX_MAX_WIDTH = 980         # au-delà, la matrice resterait trop éparpillée
CHANNEL_NAME_WIDTH = CHANNEL_WIDTH - 24
PAGE_MARGIN = 16               # marge autour de chaque page
GAP = 12                       # espace entre deux cartes
CARD_PAD = 14                  # marge intérieure d'une carte


@dataclass
class PulseContext:
    """Ce que les pages savent de la console en cours."""

    names: list[str] = field(default_factory=list)
    virtual: list[bool] = field(default_factory=list)
    outputs: tuple[pm.Output, ...] = ()
    routing: bool = True          # le moteur a des bus (Voicemeeter) : Patchbay, Matrice, envois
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


# --------------------------------------------------------------------------- #
# Commandes d'une entrée, communes au Mixeur et au Tableau de bord
# --------------------------------------------------------------------------- #
class StripControls:
    """Les commandes d'une entrée : VU-mètre, curseur de gain, Muet, Solo et un bouton par envoi.
    Le conteneur les range ; cette classe les crée, les relie à `ctl` et les tient à jour."""

    def __init__(self, ctl, index: int, outputs: tuple[pm.Output, ...], vertical: bool,
                 routing: bool = True) -> None:
        self.index = index
        orientation = Qt.Orientation.Vertical if vertical else Qt.Orientation.Horizontal
        self.meter = pw.MeterBar(vertical)
        self.slider = pw.ResetSlider(orientation, 0)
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


# --------------------------------------------------------------------------- #
# Mixeur
# --------------------------------------------------------------------------- #
class ChannelWidget(QFrame):
    """Une tranche verticale : nom, VU-mètre et curseur, dB, Muet / Solo, panoramique, compresseur, gate
    et un bouton par envoi. Le canal « casque » n'a que le curseur et le VU-mètre."""

    def __init__(self, ctl, index: int, name: str, outputs: tuple[pm.Output, ...], *, ctx: PulseContext,
                 master: bool = False) -> None:
        super().__init__()
        self._ctl, self._index, self._master, self._name = ctl, index, master, name
        self._ctx = ctx
        self._pan_shown = self._dyn_shown = False
        self.setProperty("kind", "chan")
        self.setMinimumWidth(CHANNEL_WIDTH)
        self.setMaximumWidth(CHANNEL_MAX_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        box = QVBoxLayout(self)
        box.setContentsMargins(8, 10, 8, 10)
        box.setSpacing(6)

        self.name_label = make_label("", kind="chname", center=True)
        self.name_label.setFixedHeight(18)
        box.addWidget(self.name_label)

        if master:
            self.controls = StripControls(_MasterCtl(ctl), index, (), True, routing=False)
        else:
            self.controls = StripControls(ctl, index, outputs, True, routing=ctx.routing)
        faders = QHBoxLayout()
        faders.setSpacing(10)
        faders.addStretch(1)
        faders.addWidget(self.controls.meter)
        faders.addWidget(self.controls.slider)
        faders.addStretch(1)
        self.controls.slider.setMinimumHeight(FADER_HEIGHT)
        box.addLayout(faders, 1)
        box.addWidget(self.controls.db_label)

        self.pan_slider = self.comp_slider = self.gate_slider = None
        self.pan_group = self.dyn_group = None
        if master:
            for button in (self.controls.mute, self.controls.solo):    # le casque n'a ni muet ni solo
                button.setParent(self)
                button.hide()
        else:
            buttons = QHBoxLayout()
            buttons.setSpacing(4)
            buttons.addStretch(1)
            buttons.addWidget(self.controls.mute)
            buttons.addWidget(self.controls.solo)
            buttons.addStretch(1)
            box.addLayout(buttons)
            self.pan_group, self.pan_slider = self._slider_group(
                "PAN", pm.PAN_SLIDER_RANGE, lambda v: ctl.set_pan(index, pm.slider_to_pan(v)), "Panoramique")
            self.dyn_group = QWidget()
            dyn = QVBoxLayout(self.dyn_group)
            dyn.setContentsMargins(0, 0, 0, 0)
            dyn.setSpacing(4)
            comp_group, self.comp_slider = self._slider_group(
                "COMP", pm.KNOB_SLIDER_RANGE, lambda v: ctl.set_comp(index, pm.slider_to_knob(v)), "Compresseur")
            gate_group, self.gate_slider = self._slider_group(
                "GATE", pm.KNOB_SLIDER_RANGE, lambda v: ctl.set_gate(index, pm.slider_to_knob(v)), "Gate")
            dyn.addWidget(comp_group)
            dyn.addWidget(gate_group)
            for group, supported in ((self.pan_group, ctx.pan), (self.dyn_group, ctx.dynamics)):
                policy = group.sizePolicy()
                policy.setRetainSizeWhenHidden(bool(supported))   # tranches de même hauteur, envois alignés
                group.setSizePolicy(policy)
                group.hide()
                box.addWidget(group)
            if self.controls.routes:
                routes = QGridLayout()
                routes.setSpacing(4)
                for position, button in enumerate(self.controls.routes):
                    routes.addWidget(button, position // 2, position % 2)
                box.addLayout(routes)
        self.set_name(name)

    @staticmethod
    def _slider_group(title: str, value_range: tuple[int, int], handler, tip: str):
        group = QWidget()
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(make_label(title, kind="caption", center=True))
        slider = pw.ResetSlider(Qt.Orientation.Horizontal, 0)
        slider.setRange(*value_range)
        slider.setToolTip(f"{tip} (double-clic : neutre)")
        slider.valueChanged.connect(handler)
        layout.addWidget(slider)
        return group, slider

    def set_name(self, name: str) -> None:
        self._name = name
        self.name_label.setText(pw.elide(name, CHANNEL_NAME_WIDTH, 11, True))
        self.name_label.setToolTip(name)

    def apply(self, strip: StripParams, solo: bool) -> None:
        self.controls.apply(strip, solo)
        pan = strip.pad("pan") if self._ctx.pan else None
        self._show_group(self.pan_group, "_pan_shown", pan is not None)
        if pan is not None and self.pan_slider is not None:
            self.pan_slider.set_quiet(pm.pan_to_slider(pan[0]))
        dynamics = strip.dynamics if self._ctx.dynamics else None
        self._show_group(self.dyn_group, "_dyn_shown", dynamics is not None)
        if dynamics is not None and self.comp_slider is not None and self.gate_slider is not None:
            self.comp_slider.set_quiet(pm.knob_to_slider(dynamics[0]))
            self.gate_slider.set_quiet(pm.knob_to_slider(dynamics[1]))

    def _show_group(self, group: QWidget | None, flag: str, shown: bool) -> None:
        if group is not None and getattr(self, flag) != shown:
            setattr(self, flag, shown)
            group.setVisible(shown)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if self._master:
            event.ignore()
            return
        self._ctl.strip_menu(self._index, event.globalPos())
        event.accept()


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


class MixerPage(Page):
    def __init__(self, ctl) -> None:
        super().__init__()
        self._ctl = ctl
        self._ctx = PulseContext()
        self.channels: list[ChannelWidget] = []
        self.master: ChannelWidget | None = None
        layout = page_layout(self)
        self.scroll = make_scroll(horizontal=True)
        layout.addWidget(self.scroll)

    def rebuild(self, ctx: PulseContext) -> None:
        self._ctx = ctx
        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 6)       # 6 px sous les cartes : la barre de défilement ne les mord pas
        box.setSpacing(GAP)
        self.channels = []
        for index, name in enumerate(ctx.names):
            channel = ChannelWidget(self._ctl, index, name, ctx.outputs, ctx=ctx)
            self.channels.append(channel)
            box.addWidget(channel, 1)
        separator = make_frame("rule")
        separator.setFixedWidth(1)
        box.addWidget(separator)
        self.master = ChannelWidget(self._ctl, len(ctx.names), ctx.master_title.capitalize(), (), ctx=ctx,
                                    master=True)
        box.addWidget(self.master, 1)
        box.addStretch(0)
        replace_content(self.scroll, row)

    def apply_params(self, params: MixerParams, solos: list[bool]) -> None:
        for index, (channel, strip) in enumerate(zip(self.channels, params.strips)):
            channel.apply(strip, solos[index] if index < len(solos) else False)
        if self.master is not None:
            self.master.controls.slider.set_quiet(pm.gain_to_slider(params.headphone_gain))
            if not self.master.controls.slider.isSliderDown():
                self.master.controls.db_label.setText(pm.format_db(params.headphone_gain))

    def apply_levels(self, levels: MixerLevels) -> None:
        for channel, pair in zip(self.channels, levels.strips):
            channel.controls.apply_levels(pair)
        if self.master is not None:
            self.master.controls.apply_levels(levels.master)

    def apply_names(self, names: list[str]) -> None:
        for channel, name in zip(self.channels, names):
            channel.set_name(name)


# --------------------------------------------------------------------------- #
# Matrice
# --------------------------------------------------------------------------- #
class MatrixPage(Page):
    """Une ligne par entrée, une colonne par sortie : une pastille pleine = câble posé. La matrice prend
    toute la largeur de la carte ; survoler une ligne la met en évidence."""

    def __init__(self, ctl) -> None:
        super().__init__()
        self._ctl = ctl
        self.dots: list[list[QPushButton]] = []
        self._name_labels: list[QLabel] = []
        layout = page_layout(self)
        card, box = make_card("MATRICE · QUELLE ENTRÉE VA VERS QUELLE SORTIE")
        self.scroll = make_scroll(horizontal=True)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)   # centrée si la fenêtre est large
        box.addWidget(self.scroll, 1)
        hint = make_label("Clique sur une pastille pour poser ou couper un câble. Pastille pleine : bus A (matériel) · "
                          "tirets : bus B (virtuel) · pointillés orange : risque de boucle. "
                          "Clic droit sur une entrée ou une sortie : plus d'options.", dim=True)
        hint.setWordWrap(True)
        box.addWidget(hint)
        layout.addWidget(card, 1)

    @staticmethod
    def _cell(widget: QWidget, align=Qt.AlignmentFlag.AlignCenter) -> QWidget:
        """Une colonne de largeur fixe : tous les en-têtes et toutes les pastilles tombent pile l'un sous l'autre."""
        cell = QWidget()
        cell.setFixedWidth(MATRIX_CELL)
        box = QVBoxLayout(cell)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(2)
        box.addWidget(widget, 0, align)
        return cell

    def rebuild(self, ctx: PulseContext) -> None:
        container = QWidget()
        container.setMaximumWidth(MATRIX_MAX_WIDTH)
        column = QVBoxLayout(container)
        column.setContentsMargins(0, 0, 4, 6)
        column.setSpacing(8)
        self.dots, self._name_labels = [], []
        if not ctx.outputs:
            column.addWidget(make_label("Ce moteur n'a pas de sorties à router.", dim=True))
            column.addStretch(1)
            replace_content(self.scroll, container)
            return

        head = QHBoxLayout()
        head.setContentsMargins(14, 0, 14, 0)
        head.setSpacing(0)
        head.addStretch(1)
        for j, output in enumerate(ctx.outputs):
            titles = QWidget()
            lines = QVBoxLayout(titles)
            lines.setContentsMargins(0, 0, 0, 0)
            lines.setSpacing(0)
            bus = make_label(output.bus or output.label, kind="heading", center=True)
            name = make_label(pw.elide(output.label, MATRIX_CELL - 8, 10) if output.bus else "", dim=True,
                              center=True)
            lines.addWidget(bus)
            lines.addWidget(name)
            titles.setToolTip(output.title + "\nClic droit : couper tous les câbles vers cette sortie")
            titles.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            titles.customContextMenuRequested.connect(
                lambda pos, j=j, titles=titles: self._ctl.output_menu(j, titles.mapToGlobal(pos)))
            cell = QWidget()
            cell.setFixedWidth(MATRIX_CELL)
            inner = QVBoxLayout(cell)
            inner.setContentsMargins(0, 0, 0, 0)
            inner.addWidget(titles)
            head.addWidget(cell)
        column.addLayout(head)

        for i, name in enumerate(ctx.names):
            row = make_frame("row")
            line = QHBoxLayout(row)
            line.setContentsMargins(14, 8, 14, 8)
            line.setSpacing(0)
            label = make_label(name, kind="title")
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.setToolTip(name)
            self._name_labels.append(label)
            line.addWidget(label, 1)
            dots = []
            for j, output in enumerate(ctx.outputs):
                dot = pw.toggle_button("", kind="dot", tip=f"{name} → {output.title}", bus=output.kind)
                if pm.is_loop_risk(i < len(ctx.virtual) and ctx.virtual[i], output):
                    dot.setProperty("warn", True)
                    dot.setToolTip(f"{name} → {output.title}\nRisque de boucle si le moteur d'effets "
                                   "renvoie ce bus vers une entrée virtuelle.")
                dot.clicked.connect(lambda checked=False, i=i, j=j: self._ctl.set_route(i, j, checked))
                dot.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                dot.customContextMenuRequested.connect(
                    lambda pos, i=i, dot=dot: self._ctl.strip_menu(i, dot.mapToGlobal(pos)))
                dots.append(dot)
                line.addWidget(self._cell(dot))
            self.dots.append(dots)
            row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            row.customContextMenuRequested.connect(
                lambda pos, i=i, row=row: self._ctl.strip_menu(i, row.mapToGlobal(pos)))
            column.addWidget(row)
        column.addStretch(1)
        replace_content(self.scroll, container)

    def apply_params(self, params: MixerParams, solos: list[bool]) -> None:
        for strip, row in zip(params.strips, self.dots):
            for j, dot in enumerate(row):
                pw.set_checked(dot, j < len(strip.routes) and bool(strip.routes[j]))

    def apply_names(self, names: list[str]) -> None:
        for label, name in zip(self._name_labels, names):
            label.setText(name)


# --------------------------------------------------------------------------- #
# Patchbay
# --------------------------------------------------------------------------- #
class PatchbayPage(Page):
    def __init__(self, ctl) -> None:
        super().__init__()
        layout = page_layout(self)
        card, box = make_card("PATCHBAY · TIRE UN CÂBLE D'UNE ENTRÉE VERS UNE SORTIE")
        self.scroll = make_scroll(horizontal=True)
        self.patch = pw.PatchbayWidget(ctl)
        holder = QWidget()                      # le patchbay a une taille fixe : on le centre dans la carte
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(self.patch, 0, Qt.AlignmentFlag.AlignTop)
        row.addStretch(1)
        self.scroll.setWidget(holder)
        box.addWidget(self.scroll, 1)
        layout.addWidget(card, 1)
        hint = make_label("Glisse d'un point d'entrée (gauche) vers une sortie (droite) pour créer un câble. "
                          "Clique sur un câble pour le couper. Trait plein : bus A. Tirets : bus B. "
                          "Pointillés : entrée virtuelle → bus B (risque de boucle).", dim=True)
        hint.setWordWrap(True)
        box.addWidget(hint)

    def rebuild(self, ctx: PulseContext) -> None:
        self.patch.configure(ctx.names, ctx.virtual, ctx.outputs)

    def apply_params(self, params: MixerParams, solos: list[bool]) -> None:
        self.patch.set_state(pm.routes_on(params, self.patch.geo.outputs),
                             frozenset(i for i, strip in enumerate(params.strips) if strip.mute))

    def apply_names(self, names: list[str]) -> None:
        self.patch.set_names(names)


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


# --------------------------------------------------------------------------- #
# Tableau de bord
# --------------------------------------------------------------------------- #
class DashRow(QFrame):
    """Une entrée sur une mini-carte : nom, dB, Muet, Solo et envois sur la première ligne ;
    VU-mètre et curseur de gain pleine largeur dessous. Deux lignes plutôt qu'une seule : la carte
    reste lisible dans une colonne étroite au lieu de déborder."""

    def __init__(self, ctl, index: int, name: str, outputs: tuple[pm.Output, ...], routing: bool) -> None:
        super().__init__()
        self.setProperty("kind", "row")
        self._ctl, self._index = ctl, index
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 9, 12, 10)
        box.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(5)
        self.name_label = make_label("", kind="title")
        self.name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.controls = StripControls(ctl, index, outputs, False, routing=routing)
        self.controls.db_label.setFixedWidth(58)
        self.controls.db_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.name_label, 1)
        top.addWidget(self.controls.db_label)
        top.addSpacing(4)
        top.addWidget(self.controls.mute)
        top.addWidget(self.controls.solo)
        for button in self.controls.routes:
            top.addWidget(button)
        box.addLayout(top)
        box.addWidget(self.controls.meter)
        box.addWidget(self.controls.slider)
        self.set_name(name)

    def set_name(self, name: str) -> None:
        self.name_label.setText(pw.elide(name, 150, 12, True))
        self.name_label.setToolTip(name)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        self._ctl.strip_menu(self._index, event.globalPos())
        event.accept()


class DashboardPage(Page):
    """Trois cartes : le journal des actions, la console audio, les effets par entrée."""

    def __init__(self, ctl) -> None:
        super().__init__()
        self._ctl = ctl
        self.rows: list[DashRow] = []
        self.master: DashRow | None = None
        root = QHBoxLayout(self)
        root.setContentsMargins(PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN, PAGE_MARGIN)
        root.setSpacing(GAP)

        left, left_box = make_card()
        left.setMinimumWidth(180)
        head = QHBoxLayout()
        head.addWidget(make_label("CONSOLE · ACTIONS", kind="caption"))
        head.addStretch(1)
        clear = QPushButton("VIDER")
        clear.setProperty("kind", "ghost")
        clear.clicked.connect(lambda _checked=False: ctl.clear_log())
        head.addWidget(clear)
        left_box.addLayout(head)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        left_box.addWidget(self.log_view, 1)

        middle, middle_box = make_card()
        middle.setMinimumWidth(380)
        self.engine_title = make_label("VOICEMEETER", kind="caption")
        middle_box.addWidget(self.engine_title)
        self.scroll = make_scroll()
        middle_box.addWidget(self.scroll, 1)

        right, right_box = make_card("EFFETS · PAR ENTRÉE")
        right.setMinimumWidth(240)
        self.effects = EffectsPanel(ctl, columns=1)
        right_box.addWidget(self.effects, 1)

        root.addWidget(left, 2)
        root.addWidget(middle, 5)
        root.addWidget(right, 3)

    def show_log(self, text: str) -> None:
        self.log_view.setPlainText(text)

    def rebuild(self, ctx: PulseContext) -> None:
        self.engine_title.setText(ctx.engine_title)
        container = QWidget()
        box = QVBoxLayout(container)
        box.setContentsMargins(0, 0, 4, 0)
        box.setSpacing(8)
        self.rows = []
        for index, name in enumerate(ctx.names):
            row = DashRow(self._ctl, index, name, ctx.outputs, ctx.routing)
            self.rows.append(row)
            box.addWidget(row)
        rule = make_frame("rule")
        rule.setFixedHeight(1)
        box.addSpacing(2)
        box.addWidget(rule)
        box.addSpacing(2)
        self.master = DashRow(_MasterCtl(self._ctl), len(ctx.names), ctx.master_title.capitalize(), (), False)
        self.master.controls.mute.hide()
        self.master.controls.solo.hide()
        box.addWidget(self.master)
        box.addStretch(1)
        replace_content(self.scroll, container)

    def apply_params(self, params: MixerParams, solos: list[bool]) -> None:
        for index, (row, strip) in enumerate(zip(self.rows, params.strips)):
            row.controls.apply(strip, solos[index] if index < len(solos) else False)
        if self.master is not None:
            self.master.controls.slider.set_quiet(pm.gain_to_slider(params.headphone_gain))
            if not self.master.controls.slider.isSliderDown():
                self.master.controls.db_label.setText(pm.format_db(params.headphone_gain))

    def apply_levels(self, levels: MixerLevels) -> None:
        for row, pair in zip(self.rows, levels.strips):
            row.controls.apply_levels(pair)
        if self.master is not None:
            self.master.controls.apply_levels(levels.master)

    def apply_names(self, names: list[str]) -> None:
        for row, name in zip(self.rows, names):
            row.set_name(name)


def logo_pixmap(path: str, height: int) -> QPixmap | None:
    pixmap = QPixmap(path)
    if pixmap.isNull():
        return None
    return pixmap.scaledToHeight(height, Qt.TransformationMode.SmoothTransformation)

