"""
Écran principal de VoiceConnector, branché sur les moteurs.

Il remplace la console comme écran d'accueil : en-tête (logo, état, presets, redémarrage du moteur,
MUTE TOUT) et trois onglets (Patchbay, Effets, Paramètres) avec les chiffres du moment. Le PATCHBAY est le
corps de l'écran : il fusionne l'ancien tableau de bord, le mixeur et la matrice (tranches à gauche, câbles
au milieu, sorties à droite, effets et journal en colonne latérale). La console d'origine n'est plus affichée :
elle tourne en arrière-plan et pilote les moteurs ; ses réglages détaillés restent dans la fenêtre
« Réglages ».

L'écran peint lui-même son fond : image choisie par l'utilisateur (cadrée pour remplir, assombrie) ou
dégradé bleu nuit. Les cartes sont translucides quand on baisse « l'opacité des panneaux ».

La vue ne garde aucune logique de mixage : chaque action part vers le moteur (`vm`) ou vers la fenêtre
principale (solo, muet global, effets), et l'état affiché vient des paramètres et niveaux que les moteurs
renvoient. Elle est installée par `MainWindow` quand `ui.view` vaut « pulse » (réglage par défaut).
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, QTimer, QUrl, Qt
from PySide6.QtGui import QColor, QDesktopServices, QLinearGradient, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from core import config, wallpaper
from core import pulse_model as pm
from core.mixer_model import MixerLevels, MixerParams, clamp_gain
from core.process_manager import is_blank_project
from core.voicemeeter_ctrl import DEFAULT_ROUTING
from ui import pulse_pages as pages
from ui import pulse_settings
from ui import pulse_style as style
from ui import pulse_widgets as pw

log = logging.getLogger(__name__)

LOG_REFRESH_MS = 60            # le journal se redessine au plus tous les 60 ms
LOGO_HEIGHT = 38
STATUS_TEXT_WIDTH = 220        # au-delà, le texte d'état est raccourci (la bulle d'aide garde tout)
IMAGE_MAX_SIDE = 2560          # une image plus grande est réduite une fois pour toutes (redessin plus rapide)
TOP_SHADE_HEIGHT = 170         # voile sombre sous l'en-tête d'une image : le texte reste lisible


def _logo_file() -> str:
    """Chemin du logo VoiceConnector (dans l'exécutable comme en développement) ; chaîne vide s'il manque."""
    for path in (config.resource_path("assets/voiceconnector_mark.png"),
                 Path(__file__).resolve().parent.parent / "assets" / "voiceconnector_mark.png"):
        if Path(path).is_file():
            return str(path)
    return ""


class PulseView(QWidget):
    """Écran principal (widget central de la fenêtre)."""

    def __init__(self, window) -> None:
        super().__init__(window)
        self.setObjectName("pulseView")
        self._image: QPixmap | None = None           # fond d'écran choisi (déjà réduit si énorme)
        self._image_stamp: tuple | None = None       # (fichier, date, taille) de l'image chargée : relue si elle change
        self._scaled: tuple[tuple[int, int, float], QPixmap] | None = None     # image cadrée (taille → pixmap)
        self._darkness = wallpaper.DEFAULT_DARKNESS
        self._opacity = wallpaper.DEFAULT_PANEL_OPACITY
        self._skinned: list[QWidget] = []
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
        self._load_appearance()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())

        self.patch = pages.PatchbayPage(self)
        self.effects = pages.EffectsPage(self)
        self.settings = pulse_settings.SettingsPage(self)
        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {
            pm.TAB_PATCH: self.patch, pm.TAB_FX: self.effects, pm.TAB_SETTINGS: self.settings}
        for page in self.pages.values():
            self._skin(page)
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)
        self._panels: list[pages.Page] = [self.patch, self.effects, self.settings]
        self.apply_accent()
        self.apply_layout()

        saved = self._section().get("tab")
        self.show_tab(saved if isinstance(saved, str) else pm.DEFAULT_TAB, remember=False)
        self._refresh_presets()
        self.log("VoiceConnector prêt.")

    # ------------------------------------------------------------ construction
    def _skin(self, widget: QWidget) -> QWidget:
        widget.setStyleSheet(style.stylesheet(self._opacity))
        self._skinned.append(widget)
        return widget

    # ------------------------------------------------------------------- fond
    def _load_appearance(self) -> bool:
        """Relit le fond d'écran, l'assombrissement et l'opacité des panneaux dans la config.
        Renvoie True si l'opacité a changé (les feuilles de style sont alors à refaire)."""
        ui = self._cfg.get("ui", {})
        path = wallpaper.current(self._cfg)
        try:
            info = path.stat() if path is not None else None
        except OSError:
            path, info = None, None
        stamp = (str(path), info.st_mtime_ns, info.st_size) if path is not None and info is not None else None
        if stamp != self._image_stamp:             # l'assombrissement se règle au curseur : pas de relecture à chaque cran
            self._image_stamp = stamp
            pixmap = QPixmap(str(path)) if path is not None else None
            if pixmap is not None and not pixmap.isNull():
                if max(pixmap.width(), pixmap.height()) > IMAGE_MAX_SIDE:
                    pixmap = pixmap.scaled(IMAGE_MAX_SIDE, IMAGE_MAX_SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
                self._image = pixmap
            else:
                self._image = None
            self._scaled = None
        self._darkness = wallpaper.clamp_darkness(ui.get("background_darkness", wallpaper.DEFAULT_DARKNESS))
        opacity = wallpaper.clamp_opacity(ui.get("panel_opacity", wallpaper.DEFAULT_PANEL_OPACITY))
        changed = abs(opacity - self._opacity) > 1e-3
        self._opacity = opacity
        return changed

    def apply_appearance(self) -> None:
        """Appelée quand le fond ou l'opacité changent (réglages de l'écran ou fenêtre « Réglages »)."""
        if self._load_appearance():
            sheet = style.stylesheet(self._opacity)
            for widget in self._skinned:
                widget.setStyleSheet(sheet)
        self.update()

    # ----------------------------------------------------- accent et affichage
    def accent_key(self) -> str:
        return pm.accent_by_key(self._section().get("accent")).key

    def apply_accent(self) -> None:
        """Pose la couleur d'accent de la config sur tous les écrans (feuilles de style, logo, câbles)."""
        style.set_accent(self._section().get("accent", pm.DEFAULT_ACCENT))
        sheet = style.stylesheet(self._opacity)
        for widget in self._skinned:
            widget.setStyleSheet(sheet)
        self.brand_label.setText(style.brand_html())
        for widget in self.findChildren(QWidget):      # les widgets peints à la main relisent les couleurs
            widget.update()
        self.update()

    def set_accent(self, key: str) -> None:
        accent = pm.accent_by_key(key)
        self._section()["accent"] = accent.key
        self._w._save_config()
        self.apply_accent()
        self.log(f"Couleur d'accent : {accent.name}")

    def layout_flag(self, key: str) -> bool:
        """« show_effects » ou « show_log » : colonne latérale du patchbay (affichée par défaut)."""
        return bool(self._section().get(key, True))

    def apply_layout(self) -> None:
        self.patch.set_side(self.layout_flag("show_effects"), self.layout_flag("show_log"))

    def set_layout_flag(self, key: str, on: bool) -> None:
        self._section()[key] = bool(on)
        self._w._save_config()
        self.apply_layout()

    def has_wallpaper(self) -> bool:
        return self._image is not None

    def wallpaper_path(self) -> Path | None:
        return wallpaper.current(self._cfg)

    def _cover(self) -> tuple[QPixmap, float, float] | None:
        """L'image cadrée pour remplir la fenêtre (centrée), avec le décalage où la poser."""
        if self._image is None:
            return None
        ratio = self.devicePixelRatioF()
        key = (self.width(), self.height(), ratio)
        if self._scaled is None or self._scaled[0] != key:
            target = self.size() * ratio
            pixmap = self._image.scaled(target, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                        Qt.TransformationMode.SmoothTransformation)
            pixmap.setDevicePixelRatio(ratio)
            self._scaled = (key, pixmap)
        pixmap = self._scaled[1]
        return pixmap, (self.width() - pixmap.width() / ratio) / 2, (self.height() - pixmap.height() / ratio) / 2

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._scaled = None
        super().resizeEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        width, height = self.width(), self.height()
        painter.fillRect(self.rect(), QColor(style.BG))
        cover = self._cover()
        if cover is not None:
            pixmap, x, y = cover
            painter.drawPixmap(QPointF(x, y), pixmap)
            shade = QColor(style.BG)
            shade.setAlphaF(self._darkness)
            painter.fillRect(self.rect(), shade)
            top = QLinearGradient(0.0, 0.0, 0.0, float(TOP_SHADE_HEIGHT))
            strong = QColor(style.BG)
            strong.setAlphaF(0.55)
            clear = QColor(style.BG)
            clear.setAlphaF(0.0)
            top.setColorAt(0.0, strong)
            top.setColorAt(1.0, clear)
            painter.fillRect(QRectF(0.0, 0.0, float(width), float(TOP_SHADE_HEIGHT)), top)
            return
        # Sans image : deux halos très doux (bleu en haut à gauche, turquoise en bas à droite)
        for (cx, cy), color, alpha in (((0.12, 0.0), style.BLUE, 0.22), ((0.95, 1.0), style.TEAL, 0.10)):
            halo = QRadialGradient(QPointF(width * cx, height * cy), max(width, height) * 0.75)
            tint = QColor(color)
            tint.setAlphaF(alpha)
            none = QColor(color)
            none.setAlphaF(0.0)
            halo.setColorAt(0.0, tint)
            halo.setColorAt(1.0, none)
            painter.fillRect(self.rect(), halo)

    def _build_header(self) -> QWidget:
        header = self._skin(QWidget())
        column = QVBoxLayout(header)
        column.setContentsMargins(pages.PAGE_MARGIN, 14, pages.PAGE_MARGIN, 0)
        column.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(12)
        logo = _logo_file()
        pixmap = pages.logo_pixmap(logo, LOGO_HEIGHT) if logo else None
        if pixmap is not None:
            picture = QLabel()
            picture.setPixmap(pixmap)
            picture.setFixedSize(pixmap.size())
            top.addWidget(picture)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        self.brand_label = pages.make_label(style.brand_html(), kind="brand")
        self.brand_label.setTextFormat(Qt.TextFormat.RichText)
        brand.addWidget(self.brand_label)
        brand.addWidget(pages.make_label("VOICE & AUDIO CONNECTIVITY", kind="caption"))
        top.addLayout(brand)
        top.addStretch(1)

        pill = pages.make_frame("pill")
        pill_row = QHBoxLayout(pill)
        pill_row.setContentsMargins(12, 5, 16, 5)
        pill_row.setSpacing(8)
        self.led = pw.Led()
        self.status_label = QLabel("…")
        pill_row.addWidget(self.led)
        pill_row.addWidget(self.status_label)
        top.addWidget(pill)
        top.addSpacing(6)
        self.presets_button = QPushButton("PRESETS  ▾")
        self.presets_button.setToolTip("Enregistrer l'état de la console, ou en rappeler un")
        self.presets_button.clicked.connect(lambda _checked=False: self.presets_menu())
        self.restart_button = QPushButton("REDÉMARRER")
        self.restart_button.setToolTip("Relance le moteur audio de Voicemeeter (en cas de craquements)")
        self.restart_button.clicked.connect(lambda _checked=False: self.restart_engine())
        self.mute_all_button = QPushButton("MUTE TOUT")
        self.mute_all_button.setProperty("kind", "red")
        self.mute_all_button.setToolTip("Coupe (ou rétablit) toutes les entrées")
        self.mute_all_button.clicked.connect(lambda _checked=False: self.mute_all())
        self.preset_widgets = (self.presets_button,)     # sans Voicemeeter (mode autonome) : pas de presets
        for button in (self.presets_button, self.restart_button, self.mute_all_button):
            top.addWidget(button)
        column.addLayout(top)

        tabs_row = QHBoxLayout()
        segmented = pages.make_frame("seg")
        tabs = QHBoxLayout(segmented)
        tabs.setContentsMargins(4, 4, 4, 4)
        tabs.setSpacing(2)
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
        tabs_row.addWidget(segmented)
        self.stats_label = pages.make_label("", kind="stats")
        self.stats_label.setTextFormat(Qt.TextFormat.RichText)
        self.stats_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        # Ignored : le texte ne force jamais la fenêtre à s'élargir, il prend la place qui reste à droite des onglets
        self.stats_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        tabs_row.addWidget(self.stats_label, 1)
        column.addLayout(tabs_row)
        return header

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
        self._tab_buttons[pm.TAB_PATCH].setText(pm.main_tab_label(routing))
        for widget in self.preset_widgets:          # en mode autonome apply_state ne fait rien : pas de presets
            widget.setVisible(not self._w._standalone)
        self.restart_button.setVisible(self.can_restart())
        if pm.usable_tab(self._tab) != self._tab:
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
        for panel in (self.patch.effects, self.effects.panel):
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
        for panel in (self.patch.effects, self.effects.panel):
            panel.set_project(text, tip)
        self.settings.set_project(text, tip)

    def on_renamed(self, index: int, name: str) -> None:
        if 0 <= index < len(self.ctx.names):
            self.ctx.names[index] = name
            for panel in self._panels:
                panel.apply_names(self.ctx.names)
            self.on_tracks(self._tracks)

    def set_status(self, ok: bool, text: str, detail: str = "") -> None:
        self.led.set_on(ok)
        self.status_label.setText(pw.elide(text, STATUS_TEXT_WIDTH))
        self.status_label.setToolTip(detail or text)
        self.settings.set_engine_status(ok, text, detail)

    def refresh_solos(self) -> None:
        if self._params is not None:
            self.on_params(self._params)

    def _update_bar(self) -> None:
        ctx = self.ctx
        html = pm.stats_compact_html(pm.stats(self._params, len(ctx.names), len(ctx.outputs)),
                                     routing=ctx.routing)
        self.stats_label.setText(html.replace("<b>", f'<span style="color:{style.TEXT}; font-weight:600">')
                                     .replace("</b>", "</span>"))
        params = self._params
        all_muted = bool(params and params.strips and all(strip.mute for strip in params.strips))
        self.mute_all_button.setText("RÉTABLIR" if all_muted else "MUTE TOUT")

    # ------------------------------------------------------------------ onglets
    def current_tab(self) -> str:
        return self._tab

    def show_tab(self, tab: str, remember: bool = True) -> None:
        tab = pm.usable_tab(tab)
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
        self.patch.show_log(self.log_model.text())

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

    def open_settings(self, section: str | None = None) -> None:
        """Ouvre l'onglet PARAMÈTRES (sur une catégorie si on la donne)."""
        self.show_tab(pm.TAB_SETTINGS)
        if section:
            self.settings.show_section(section)

    def open_advanced(self, tab: str | None = None) -> None:
        """Ouvre la fenêtre des réglages détaillés (sur l'un de ses onglets si on le donne)."""
        self._w.open_settings(tab)

    def get_option(self, section: str, key: str, default=None):
        value = self._cfg.get(section)
        return value.get(key, default) if isinstance(value, dict) else default

    def set_option(self, section: str, key: str, value) -> None:
        """Un réglage simple de la config, enregistré tout de suite."""
        target = self._cfg.get(section)
        if not isinstance(target, dict):
            target = self._cfg[section] = {}
        target[key] = value
        self._w._save_config()
        self.log(f"Réglage : {section}.{key} = {value}")

    def set_ui_option(self, key: str, value) -> None:
        """Un réglage d'affichage de la fenêtre (musique en cours…) : enregistré et appliqué tout de suite."""
        self._cfg.setdefault("ui", {})[key] = value
        self._w._save_config()
        self._w.apply_appearance()

    def set_engine_option(self, section: str, key: str, value) -> None:
        """Une option des moteurs (insert automatique, piste REAPER…) : enregistrée, puis les effets sont
        recalculés comme le fait la fenêtre des réglages complets."""
        self.set_option(section, key, value)
        self._w._on_tracks(self._w._tracks)

    def buffer_samples(self) -> int:
        try:
            return int(self.get_option("voicemeeter", "buffer", 0) or 0)
        except (TypeError, ValueError):
            return 0

    def apply_buffer(self, samples: int) -> None:
        """Taille du tampon audio de Voicemeeter (0 : ne pas la modifier)."""
        samples = max(0, int(samples))
        self._cfg.setdefault("voicemeeter", {})["buffer"] = samples
        self._w._save_config()
        setter = getattr(self._vm, "set_buffering", None)
        if samples and callable(setter):
            setter(samples)
            self.log(f"Tampon audio = {samples} échantillons (le moteur redémarre)")
        else:
            self.log("Tampon audio : inchangé" if not samples else "Tampon audio : indisponible dans ce mode")
        self._w._on_tracks(self._w._tracks)

    def open_data_folder(self) -> None:
        """Le dossier de VoiceConnector (config, fond d'écran, journaux), dans l'explorateur."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(config.app_data_dir())))

    def reset_window(self) -> None:
        self._w.reset_window_size()

    # ------------------------------------------------------- fond d'écran
    def ui_value(self, key: str, default=None):
        return self._cfg.get("ui", {}).get(key, default)

    def set_wallpaper(self, source: str) -> bool:
        """Choisit une image de fond : copiée dans %APPDATA%/VoiceConnector, appliquée tout de suite.
        Au premier fond, les panneaux deviennent un peu translucides pour qu'on voie l'image."""
        if QPixmap(source).isNull():
            self.log(f"Image illisible : {Path(source).name}")
            return False
        try:
            name = wallpaper.install(source)
        except OSError as exc:
            log.error("Fond d'écran non copié : %s", exc)
            self.log("Fond d'écran : copie impossible")
            return False
        ui = self._cfg.setdefault("ui", {})
        first = not ui.get("background_image")
        ui["background_image"] = name
        if first and wallpaper.clamp_opacity(ui.get("panel_opacity", 1.0)) >= 0.95:
            ui["panel_opacity"] = wallpaper.GLASS_OPACITY
        self._w._save_config()
        self.apply_appearance()
        self.settings.refresh_appearance()
        self.log("Fond d'écran changé")
        return True

    def clear_wallpaper(self) -> None:
        wallpaper.remove_files()
        self._cfg.setdefault("ui", {})["background_image"] = ""
        self._w._save_config()
        self.apply_appearance()
        self.settings.refresh_appearance()
        self.log("Fond d'écran retiré")

    def set_look(self, key: str, value: float, save: bool = True) -> None:
        """« background_darkness » ou « panel_opacity » : s'applique en direct, s'enregistre au relâchement
        du curseur (`save`) pour ne pas écrire la config à chaque pixel."""
        self._cfg.setdefault("ui", {})[key] = float(value)
        self.apply_appearance()
        if save:
            self._w._save_config()

    def updates_available(self) -> bool:
        updater = getattr(self._w, "_updater", None)
        return bool(updater is not None and updater.enabled)

    def check_updates(self) -> None:
        updater = getattr(self._w, "_updater", None)
        if updater is not None and updater.check(manual=True):
            self.log("Recherche d'une mise à jour…")
        else:
            self.log("Recherche de mise à jour impossible pour le moment")

    def can_restart(self) -> bool:
        return callable(getattr(self._vm, "restart_engine", None))

    def rename_to(self, index: int, name: str) -> None:
        if self._valid(index):
            self._w.rename_strip(index, name)

    def open_studio(self) -> None:
        self._w.open_studio()
        self.log("Studio ouvert")

    def music_state(self):
        """État du « Mode musical » (visible, activable, coché), ou None si la session n'est pas là."""
        session = getattr(self._w, "_session", None)
        return session.button() if session is not None else None

    def set_music(self, on: bool) -> None:
        self._w._on_music_toggled(bool(on))
        self.log(f"Mode musical = {'oui' if on else 'non'}")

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
    def _refresh_presets(self) -> None:
        count = len(self.presets.names())
        self.presets_button.setToolTip(
            f"{count} preset{'s' if count > 1 else ''} enregistré{'s' if count > 1 else ''} : "
            "clic pour en rappeler un ou enregistrer l'état actuel" if count
            else "Enregistrer l'état de la console (gains, muets, câbles…) pour le rappeler plus tard")

    def presets_menu(self) -> None:
        """Menu du bouton PRESETS : rappeler, enregistrer l'état actuel, supprimer."""
        names = self.presets.names()
        items = [pm.header("RAPPELER")]
        items += [pm.item(name, f"load:{name}") for name in names]
        items += [pm.SEP, pm.item("Enregistrer l'état actuel…", "save")]
        if names:
            items += [pm.SEP, pm.header("SUPPRIMER")]
            items += [pm.item(f"✕   {name}", f"delete:{name}") for name in names]
        key = pw.run_menu(self, items, self.presets_button.mapToGlobal(QPoint(0, self.presets_button.height() + 4)))
        if not key:
            return
        if key == "save":
            self.ask_preset_name()
        elif key.startswith("load:"):
            self.load_preset(key[5:])
        elif key.startswith("delete:"):
            self.delete_preset(key[7:])

    def ask_preset_name(self) -> None:
        text, accepted = QInputDialog.getText(self, "Enregistrer un preset", "Nom du preset :",
                                              QLineEdit.EchoMode.Normal, "")
        if accepted:
            self.save_preset(text)

    def save_preset(self, name: str) -> None:
        if self._params is None:
            self.log("Preset : la console n'a pas encore d'état à sauver")
            return
        try:
            name = self.presets.save(name, self._params)
        except ValueError:
            self.log("Preset : donne-lui un nom")
            return
        self._w._save_config()
        self._refresh_presets()
        self.log(f"Preset sauvé : {name}")

    def load_preset(self, name: str) -> None:
        state = self.presets.get(name) if name else None
        if state is None:
            self.log("Aucun preset à charger")
            return
        self._vm.apply_state(state)
        self.log(f"Preset chargé : {name}")

    def delete_preset(self, name: str) -> None:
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
        can_restart = callable(getattr(self._vm, "restart_engine", None))
        items = [pm.header("VOICECONNECTOR"),
                 pm.item("Actualiser", "refresh"),
                 pm.item("Paramètres", "settings"),
                 pm.item("Redémarrer le moteur audio", "restart", enabled=can_restart),
                 pm.item("MUTE TOUT", "mute_all"),
                 pm.SEP,
                 pm.item("Copier le journal", "copy_log"),
                 pm.item("Vider le journal", "clear_log"),
                 pm.SEP,
                 pm.header("ALLER À")]
        for tab, _label in pm.TABS:
            items.append(pm.item(pm.tab_label(tab, self.ctx.routing).capitalize(), f"tab:{tab}",
                                 checked=tab == self._tab))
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
