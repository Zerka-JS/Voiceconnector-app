"""
Vue Pulse : l'interface de l'application Pulse, branchée sur les moteurs de VoiceConnector.

Elle remplace la console comme écran principal : en-tête (marque, état, redémarrage du moteur, réglages,
MUTE TOUT), onglets (Tableau de bord, Patchbay, Mixeur, Matrice, Effets), barre d'état avec les presets,
journal des actions. L'onglet « Console » montre la console d'origine de VoiceConnector, inchangée.

La vue ne garde aucune logique de mixage : chaque action part vers le moteur (`vm`) ou vers la fenêtre
principale (solo, muet global, effets), et l'état affiché vient des paramètres et niveaux que les moteurs
renvoient. Elle est installée par `MainWindow` quand `ui.view` vaut « pulse » (réglage par défaut).
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from core import config
from core import pulse_model as pm
from core.mixer_model import MixerLevels, MixerParams, clamp_gain
from core.process_manager import is_blank_project
from core.voicemeeter_ctrl import DEFAULT_ROUTING
from ui import pulse_pages as pages
from ui import pulse_style as style
from ui import pulse_widgets as pw

log = logging.getLogger(__name__)

LOG_REFRESH_MS = 60            # le journal se redessine au plus tous les 60 ms
FOOTER_LOG_LINES = 40
FOOTER_HEIGHT = 84
LOGO_HEIGHT = 34


def _logo_file() -> str:
    """Chemin du logo Pulse (dans l'exécutable comme en développement) ; chaîne vide s'il manque."""
    for path in (config.resource_path("assets/pulse_logo.png"),
                 Path(__file__).resolve().parent.parent / "assets" / "pulse_logo.png"):
        if Path(path).is_file():
            return str(path)
    return ""


class PulseView(QWidget):
    """Écran principal Pulse (widget central de la fenêtre)."""

    def __init__(self, window) -> None:
        super().__init__(window)
        self.setObjectName("pulseView")
        self.setStyleSheet(f"#pulseView {{ background: {style.BLACK}; }}")
        self._w = window
        self._vm = window._vm
        self.host = window._reaper
        self._cfg = window._cfg
        self.ctx = pages.PulseContext()
        self.log_model = pm.PulseLog()
        self.presets = pm.PresetStore(self._cfg)
        self._params: MixerParams | None = None
        self._tracks: list = []
        self._tab = pm.DEFAULT_TAB
        self._project = ("…", "")
        self._log_timer = QTimer(self)
        self._log_timer.setSingleShot(True)
        self._log_timer.setInterval(LOG_REFRESH_MS)
        self._log_timer.timeout.connect(self._show_log)
        self.log_model.subscribe(self._log_timer.start)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())
        root.addWidget(self._build_bar())

        self.dash = pages.DashboardPage(self)
        self.patch = pages.PatchbayPage(self)
        self.mixer = pages.MixerPage(self)
        self.matrix = pages.MatrixPage(self)
        self.effects = pages.EffectsPage(self)
        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {
            pm.TAB_DASH: self.dash, pm.TAB_PATCH: self.patch, pm.TAB_MIX: self.mixer,
            pm.TAB_MATRIX: self.matrix, pm.TAB_FX: self.effects,
            pm.TAB_CONSOLE: window.background}                 # la console d'origine
        for tab, page in self.pages.items():
            if tab != pm.TAB_CONSOLE:
                self._skin(page)
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)
        root.addWidget(self._build_footer())
        self._panels: list[pages.Page] = [self.dash, self.patch, self.mixer, self.matrix, self.effects]

        saved = self._section().get("tab")
        self.show_tab(saved if isinstance(saved, str) else pm.DEFAULT_TAB, remember=False)
        self._refresh_presets()
        self.log("Interface Pulse prête.")

    # ------------------------------------------------------------ construction
    @staticmethod
    def _skin(widget: QWidget) -> QWidget:
        widget.setStyleSheet(style.STYLESHEET)
        return widget

    def _build_header(self) -> QWidget:
        header = self._skin(QWidget())
        column = QVBoxLayout(header)
        column.setContentsMargins(12, 10, 12, 6)
        column.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(10)
        logo = _logo_file()
        pixmap = pages.logo_pixmap(logo, LOGO_HEIGHT) if logo else None
        if pixmap is not None:
            picture = QLabel()
            picture.setPixmap(pixmap)
            top.addWidget(picture)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        brand.addWidget(pages.make_label("PULSE", kind="brand"))
        brand.addWidget(pages.make_label("AUDIO ENGINE · VoiceConnector", dim=True))
        top.addLayout(brand)
        top.addStretch(1)
        self.led = pw.Led()
        self.status_label = QLabel("…")
        top.addWidget(self.led)
        top.addWidget(self.status_label)
        self.restart_button = QPushButton("REDÉMARRER MOTEUR")
        self.restart_button.setToolTip("Relance le moteur audio de Voicemeeter (en cas de craquements)")
        self.restart_button.clicked.connect(lambda _checked=False: self.restart_engine())
        self.settings_button = QPushButton("⚙ RÉGLAGES")
        self.settings_button.clicked.connect(lambda _checked=False: self.open_settings())
        self.mute_all_button = QPushButton("MUTE TOUT")
        self.mute_all_button.setProperty("kind", "red")
        self.mute_all_button.setToolTip("Coupe (ou rétablit) toutes les entrées")
        self.mute_all_button.clicked.connect(lambda _checked=False: self.mute_all())
        for button in (self.restart_button, self.settings_button, self.mute_all_button):
            top.addWidget(button)
        column.addLayout(top)

        tabs = QHBoxLayout()
        tabs.setSpacing(4)
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self._tab_buttons: dict[str, QPushButton] = {}
        for tab, label in pm.TABS:
            button = QPushButton(label)
            button.setCheckable(True)
            button.setProperty("kind", "tab")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _checked=False, tab=tab: self.show_tab(tab))
            self._tab_group.addButton(button)
            self._tab_buttons[tab] = button
            tabs.addWidget(button)
        tabs.addStretch(1)
        column.addLayout(tabs)
        return header

    def _build_bar(self) -> QWidget:
        bar = self._skin(QWidget())
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 4, 12, 6)
        row.setSpacing(6)
        self.stats_label = QLabel("")
        self.stats_label.setTextFormat(Qt.TextFormat.RichText)
        row.addWidget(self.stats_label)
        row.addStretch(1)
        self.preset_name = QLineEdit()
        self.preset_name.setPlaceholderText("nom du preset")
        self.preset_name.setMaxLength(pm.PRESET_NAME_MAX)
        self.preset_name.setFixedWidth(150)
        self.preset_name.returnPressed.connect(self.save_preset)
        save = QPushButton("SAUVER")
        save.clicked.connect(lambda _checked=False: self.save_preset())
        self.preset_combo = QComboBox()
        load = QPushButton("CHARGER")
        load.clicked.connect(lambda _checked=False: self.load_preset())
        delete = QPushButton("✕")
        delete.setToolTip("Supprimer le preset choisi")
        delete.clicked.connect(lambda _checked=False: self.delete_preset())
        self.preset_widgets = (self.preset_name, save, self.preset_combo, load, delete)
        for widget in self.preset_widgets:
            row.addWidget(widget)
        return bar

    def _build_footer(self) -> QWidget:
        self.footer = QPlainTextEdit()
        self.footer.setReadOnly(True)
        self.footer.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.footer.setFixedHeight(FOOTER_HEIGHT)
        self._skin(self.footer)
        self.footer.setStyleSheet(style.STYLESHEET + f"QPlainTextEdit {{ border-top: 1px solid {style.LINE}; }}")
        return self.footer

    # ---------------------------------------------------------------- données
    def _section(self) -> dict:
        section = self._cfg.get("pulse")
        if not isinstance(section, dict):
            section = self._cfg["pulse"] = {}
        return section

    def _routing_config(self) -> list:
        routing = self._cfg.get("voicemeeter", {}).get("routing", DEFAULT_ROUTING)
        return routing if isinstance(routing, list) else list(DEFAULT_ROUTING)

    def rebuild(self) -> None:
        """Recrée les pages d'après les tranches de la console (démarrage, nouveau profil, « Actualiser »)."""
        strips = self._w.strips
        caps = getattr(self._vm, "caps", None)
        routing = bool(getattr(caps, "routing", True))
        names = [strip.strip_name() for strip in strips]
        self.ctx = pages.PulseContext(
            names=names,
            virtual=[not self._vm.is_physical(i) for i in range(len(names))],
            outputs=pm.outputs_from_routing(self._routing_config()) if routing else (),
            routing=routing,
            pan=bool(getattr(caps, "pan", True)),
            dynamics=bool(getattr(caps, "dynamics", True)),
            fx=bool(getattr(caps, "fx", True)),
            engine_title="AUDIO WINDOWS" if self._w._standalone else "VOICEMEETER",
            master_title="CASQUE")
        for panel in self._panels:
            panel.rebuild(self.ctx)
        for tab in pm.ROUTING_TABS:
            self._tab_buttons[tab].setVisible(routing)
        for widget in self.preset_widgets:          # en mode autonome apply_state ne fait rien : pas de presets
            widget.setVisible(not self._w._standalone)
        self.restart_button.setVisible(callable(getattr(self._vm, "restart_engine", None)))
        if pm.usable_tab(self._tab, routing) != self._tab:
            self.show_tab(pm.DEFAULT_TAB, remember=False)
        if self._w._params is not None:
            self.on_params(self._w._params)
        self.on_tracks(self._w._tracks)
        self._update_bar()

    # ---------------------------------------------------- événements des moteurs
    def on_params(self, params: MixerParams) -> None:
        self._params = params
        strips = self._w.strips
        solos = [i < len(strips) and strips[i].solo.isChecked() for i in range(len(params.strips))]
        for panel in self._panels:
            panel.apply_params(params, solos)
        self._update_bar()

    def on_levels(self, levels: MixerLevels) -> None:
        for panel in self._panels:
            panel.apply_levels(levels)

    def on_tracks(self, tracks: list) -> None:
        self._tracks = list(tracks)
        for panel in (self.dash.effects, self.effects.panel):
            panel.set_tracks(self._tracks, self.ctx.names, self._w._reaper_ok)

    def on_project(self, path: str) -> None:
        host = self.host
        if self._w._standalone:
            text, tip = "—", "Pas de moteur d'effets en mode autonome"
        elif not host.has_projects:
            names = {"flstudio": ("FL Studio", "Clic : afficher FL Studio pour régler ses effets"),
                     "apo": ("Equalizer APO", "Clic : ouvrir l'éditeur d'Equalizer APO")}
            text, tip = names.get(host.kind, ("Voicemeeter seul", "Aucun moteur d'effets"))
        else:
            text = "Projet vierge" if path and is_blank_project(path) else (Path(path).stem if path else "…")
            tip = path or "(en attente de REAPER)"
        self._project = (text, tip)
        for panel in (self.dash.effects, self.effects.panel):
            panel.set_project(text, tip)

    def on_renamed(self, index: int, name: str) -> None:
        if 0 <= index < len(self.ctx.names):
            self.ctx.names[index] = name
            for panel in self._panels:
                panel.apply_names(self.ctx.names)
            self.on_tracks(self._tracks)

    def set_status(self, ok: bool, text: str, detail: str = "") -> None:
        self.led.set_on(ok)
        self.status_label.setText(text)
        self.status_label.setToolTip(detail or text)

    def refresh_solos(self) -> None:
        if self._params is not None:
            self.on_params(self._params)

    def _update_bar(self) -> None:
        ctx = self.ctx
        self.stats_label.setText(pm.stats_html(pm.stats(self._params, len(ctx.names), len(ctx.outputs)),
                                               routing=ctx.routing))
        params = self._params
        all_muted = bool(params and params.strips and all(strip.mute for strip in params.strips))
        self.mute_all_button.setText("RÉTABLIR" if all_muted else "MUTE TOUT")

    # ------------------------------------------------------------------ onglets
    def current_tab(self) -> str:
        return self._tab

    def show_tab(self, tab: str, remember: bool = True) -> None:
        tab = pm.usable_tab(tab, self.ctx.routing)
        self._tab = tab
        self.stack.setCurrentWidget(self.pages[tab])
        self._tab_buttons[tab].setChecked(True)
        if remember:
            self._section()["tab"] = tab

    # ------------------------------------------------------------------ journal
    def log(self, message: str, key: str | None = None) -> None:
        self.log_model.add(message, key)

    def clear_log(self) -> None:
        self.log_model.clear()

    def _show_log(self) -> None:
        self.dash.show_log(self.log_model.text())
        self.footer.setPlainText(self.log_model.text(FOOTER_LOG_LINES))

    # --------------------------------------------------- commandes vers les moteurs
    def _name(self, index: int) -> str:
        return self.ctx.names[index] if 0 <= index < len(self.ctx.names) else f"#{index + 1}"

    def _valid(self, index: int) -> bool:
        return 0 <= index < len(self.ctx.names)

    def set_gain(self, index: int, db: float) -> None:
        if not self._valid(index):
            return
        db = clamp_gain(db)
        self._vm.set_gain(index, db)
        self.log(f"{self._name(index)}  gain = {db:.1f} dB", key=f"gain{index}")

    def set_headphone(self, db: float) -> None:
        db = clamp_gain(db)
        self._vm.set_headphone_gain(db)
        self.log(f"Casque  gain = {db:.1f} dB", key="headphone")

    def set_mute(self, index: int, on: bool) -> None:
        if not self._valid(index):
            return
        self._vm.set_mute(index, bool(on))
        self.log(f"{self._name(index)}  muet = {'oui' if on else 'non'}")

    def set_solo(self, index: int, on: bool) -> None:
        if not self._valid(index) or index >= len(self._w.strips):
            return
        self._w.strips[index].set_solo(bool(on))
        self._w._on_solo(index, bool(on))
        self.log(f"{self._name(index)}  solo = {'oui' if on else 'non'}")
        self.refresh_solos()

    def set_route(self, index: int, output: int, on: bool) -> None:
        if not self._valid(index) or not 0 <= output < len(self.ctx.outputs):
            return
        self._vm.set_route(index, output, bool(on))
        target = self.ctx.outputs[output].title
        self.log(f"{self._name(index)} {'→' if on else '✕'} {target}")

    def set_pan(self, index: int, x: float) -> None:
        if not self._valid(index):
            return
        y = 0.0
        if self._params is not None and index < len(self._params.strips):
            pad = self._params.strips[index].pad("pan")
            if pad is not None:
                y = pad[1]
        self._vm.set_pad(index, "pan", x, y)
        self.log(f"{self._name(index)}  pan = {x:+.2f}", key=f"pan{index}")

    def set_comp(self, index: int, value: float) -> None:
        if not self._valid(index):
            return
        self._w._on_comp(index, value)
        self.log(f"{self._name(index)}  compresseur = {value:.1f}", key=f"comp{index}")

    def set_gate(self, index: int, value: float) -> None:
        if not self._valid(index):
            return
        self._w._on_gate(index, value)
        self.log(f"{self._name(index)}  gate = {value:.1f}", key=f"gate{index}")

    def mute_all(self) -> None:
        self._w._mute_all()
        self.log("MUTE TOUT")

    def restart_engine(self) -> None:
        restart = getattr(self._vm, "restart_engine", None)
        if callable(restart):
            restart()
            self.log("Moteur audio redémarré")
        else:
            self.log("Redémarrage du moteur indisponible dans ce mode")

    def open_settings(self) -> None:
        self._w.open_settings()

    def project_clicked(self) -> None:
        self._w._on_project_button()

    # ------------------------------------------------------------------- effets
    def chain_toggle(self, index: int) -> None:
        track = self._tracks[index] if 0 <= index < len(self._tracks) else None
        if track is None:
            return
        enabled = not bool(getattr(track, "fx_enabled", True))
        self.host.set_chain_enabled(index, enabled)
        self.log(f"{self._name(index)}  chaîne d'effets {'active' if enabled else 'en bypass'}")

    def fx_open(self, index: int, fx_index: int) -> None:
        self._w._open_effect(index, fx_index)
        self.log(f"{self._name(index)}  plugin {fx_index + 1} : fenêtre")

    def fx_remove(self, index: int, fx_index: int) -> None:
        self._w._remove_effect(index, fx_index)

    def fx_add(self, index: int) -> None:
        if 0 <= index < len(self._w.strips):
            self._w.add_effect(index)

    def fx_menu(self, index: int, fx_index: int, pos) -> None:
        track = self._tracks[index] if 0 <= index < len(self._tracks) else None
        rows = pm.fx_rows(track)
        if not 0 <= fx_index < len(rows):
            return
        row = rows[fx_index]
        key = pw.run_menu(self, [
            pm.header(row.name),
            pm.item("Ouvrir / fermer la fenêtre", "open"),
            pm.item("Bypass", "bypass", checked=not row.enabled),
            pm.SEP,
            pm.item("Supprimer…", "remove")], pos)
        if key == "open":
            self.fx_open(index, fx_index)
        elif key == "bypass":
            self.host.set_fx_enabled(index, fx_index, not row.enabled)
            self.log(f"{self._name(index)}  plugin {fx_index + 1} {'actif' if not row.enabled else 'en bypass'}")
        elif key == "remove":
            self.fx_remove(index, fx_index)

    # ------------------------------------------------------------------ presets
    def _refresh_presets(self, select: str | None = None) -> None:
        names = self.presets.names()
        current = select or self.preset_combo.currentText()
        self.preset_combo.clear()
        self.preset_combo.addItems(names)
        if current in names:
            self.preset_combo.setCurrentIndex(names.index(current))

    def save_preset(self) -> None:
        if self._params is None:
            self.log("Preset : la console n'a pas encore d'état à sauver")
            return
        try:
            name = self.presets.save(self.preset_name.text(), self._params)
        except ValueError:
            self.log("Preset : donne-lui un nom")
            return
        self._w._save_config()
        self._refresh_presets(select=name)
        self.log(f"Preset sauvé : {name}")

    def load_preset(self) -> None:
        name = self.preset_combo.currentText()
        state = self.presets.get(name) if name else None
        if state is None:
            self.log("Aucun preset à charger")
            return
        self._vm.apply_state(state)
        self.log(f"Preset chargé : {name}")

    def delete_preset(self) -> None:
        name = self.preset_combo.currentText()
        if name and self.presets.delete(name):
            self._w._save_config()
            self._refresh_presets()
            self.log(f"Preset supprimé : {name}")

    # -------------------------------------------------------------------- menus
    def _strip_state(self, index: int):
        if self._params is not None and 0 <= index < len(self._params.strips):
            return self._params.strips[index]
        return None

    def strip_menu(self, index: int, pos) -> None:
        if not self._valid(index):
            return
        strip = self._strip_state(index)
        routes = [(output.title, bool(strip and j < len(strip.routes) and strip.routes[j]))
                  for j, output in enumerate(self.ctx.outputs)]
        solo = index < len(self._w.strips) and self._w.strips[index].solo.isChecked()
        key = pw.run_menu(self, pm.strip_menu(
            self._name(index), bool(strip and strip.mute), solo, routes,
            pan=bool(strip is not None and self.ctx.pan and strip.pad("pan") is not None),
            routing=self.ctx.routing), pos)
        if key:
            self._strip_action(index, key)

    def _strip_action(self, index: int, key: str) -> None:
        action, arg = pm.parse_key(key)
        strip = self._strip_state(index)
        if action == "mute":
            self.set_mute(index, not (strip is not None and strip.mute))
        elif action == "solo":
            self.set_solo(index, not (index < len(self._w.strips) and self._w.strips[index].solo.isChecked()))
        elif action == "gain" and arg is not None:
            self.set_gain(index, float(arg))
        elif action == "pan":
            self.set_pan(index, 0.0)
        elif action == "route" and isinstance(arg, int) and strip is not None:
            self.set_route(index, arg, not (arg < len(strip.routes) and strip.routes[arg]))
        elif action == "cut_all":
            self.cut_strip(index)
        elif action == "rename":
            self.rename(index)

    def cut_strip(self, index: int) -> None:
        strip = self._strip_state(index)
        if strip is None:
            return
        for output, on in enumerate(strip.routes[:len(self.ctx.outputs)]):
            if on:
                self.set_route(index, output, False)

    def cut_output(self, output: int) -> None:
        if self._params is None:
            return
        for index, strip in enumerate(self._params.strips):
            if output < len(strip.routes) and strip.routes[output]:
                self.set_route(index, output, False)

    def output_menu(self, output: int, pos) -> None:
        if not 0 <= output < len(self.ctx.outputs):
            return
        cables = sum(1 for _i, j in pm.routes_on(self._params, len(self.ctx.outputs)) if j == output)
        key = pw.run_menu(self, pm.output_menu(self.ctx.outputs[output], cables), pos)
        if key == "cut_output":
            self.cut_output(output)

    def cable_menu(self, index: int, output: int, pos) -> None:
        if not self._valid(index) or not 0 <= output < len(self.ctx.outputs):
            return
        key = pw.run_menu(self, pm.cable_menu(self._name(index), self.ctx.outputs[output]), pos)
        if key == "cut":
            self.set_route(index, output, False)
        elif key == "cut_all":
            self.cut_strip(index)

    def rename(self, index: int) -> None:
        if not self._valid(index):
            return
        text, accepted = QInputDialog.getText(self, "Renommer l'entrée", "Nom :", QLineEdit.EchoMode.Normal,
                                              self._name(index))
        if accepted and text.strip():
            self._w.rename_strip(index, text)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if self._tab == pm.TAB_CONSOLE:          # la console d'origine a ses propres menus
            event.ignore()
            return
        can_restart = callable(getattr(self._vm, "restart_engine", None))
        items = [pm.header("PULSE"),
                 pm.item("Actualiser", "refresh"),
                 pm.item("Réglages…", "settings"),
                 pm.item("Redémarrer le moteur audio", "restart", enabled=can_restart),
                 pm.item("MUTE TOUT", "mute_all"),
                 pm.SEP,
                 pm.item("Copier le journal", "copy_log"),
                 pm.item("Vider le journal", "clear_log"),
                 pm.SEP,
                 pm.header("ALLER À")]
        for tab, label in pm.TABS:
            if tab not in pm.ROUTING_TABS or self.ctx.routing:
                items.append(pm.item(label.capitalize(), f"tab:{tab}", checked=tab == self._tab))
        key = pw.run_menu(self, items, event.globalPos())
        event.accept()
        if not key:
            return
        if key.startswith("tab:"):
            self.show_tab(key[4:])
        elif key == "refresh":
            self.rebuild()
            self.log("Actualisation")
        elif key == "settings":
            self.open_settings()
        elif key == "restart":
            self.restart_engine()
        elif key == "mute_all":
            self.mute_all()
        elif key == "copy_log":
            QApplication.clipboard().setText(self.log_model.text())
        elif key == "clear_log":
            self.clear_log()
