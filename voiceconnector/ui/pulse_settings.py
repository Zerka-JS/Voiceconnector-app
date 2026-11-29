"""
Onglet PARAMÈTRES de l'écran principal : les réglages de l'application, tous sur une seule page.

À gauche, une barre de catégories (clic : la page défile jusqu'à la catégorie) ; en haut, une recherche qui
filtre les réglages en direct (sans tenir compte des accents ni de la casse) ; à droite, les cartes :
- GÉNÉRAL : fenêtre (zone de notification, taille, musique en cours), mises à jour, version ;
- APPARENCE : couleur d'accent, colonne latérale du patchbay, fond d'écran, lisibilité ;
- AUDIO : moteur, tampon (latence), options des moteurs, projet d'effets, périphériques ;
- ENTRÉES : le nom de chaque entrée (repris partout : patchbay, REAPER, Voicemeeter) ;
- STUDIO & MUSIQUE : fenêtre Studio et Mode musical ;
- AVANCÉ : réglages détaillés, dossier de données.

La page ne garde aucune logique : chaque réglage part vers la vue (`ctl`), qui l'envoie à la fenêtre
principale, laquelle enregistre la config.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, QRectF, QTimer, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider, QVBoxLayout, QWidget)

from core import config, wallpaper
from core import pulse_model as pm
from ui import pulse_pages as pages
from ui.settings_dialog import (SETTINGS_TAB_APPEARANCE, SETTINGS_TAB_AUDIO, SETTINGS_TAB_CHANNELS,
                                SETTINGS_TAB_COLORS, SETTINGS_TAB_LAYOUT, SettingsDialog)

SECTION_APP, SECTION_LOOK, SECTION_AUDIO, SECTION_INPUTS, SECTION_STUDIO, SECTION_ADVANCED = (
    "app", "look", "audio", "inputs", "studio", "advanced")
SECTIONS: tuple[tuple[str, str], ...] = (
    (SECTION_APP, "Général"), (SECTION_LOOK, "Apparence"), (SECTION_AUDIO, "Audio"),
    (SECTION_INPUTS, "Entrées"), (SECTION_STUDIO, "Studio & musique"), (SECTION_ADVANCED, "Avancé"))
SIDEBAR_WIDTH = 210
PREVIEW_SIZE = (208, 117)      # aperçu du fond d'écran (16/9)
NAME_MAX = 30                  # comme `MainWindow.rename_strip`
SWATCH_SIZE = 34


def _hint(text: str) -> QLabel:
    label = pages.make_label(text, dim=True)
    label.setWordWrap(True)
    return label


def _row(title: str, hint: str, control: QWidget) -> QWidget:
    """Une ligne de réglage : titre et explication à gauche, commande à droite."""
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(16)
    text = QVBoxLayout()
    text.setSpacing(2)
    text.addWidget(pages.make_label(title, kind="title"))
    if hint:
        text.addWidget(_hint(hint))
    row.addLayout(text, 1)
    row.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return holder


def _button(text: str, handler, tip: str = "") -> QPushButton:
    button = QPushButton(text)
    button.clicked.connect(lambda _checked=False: handler())
    if tip:
        button.setToolTip(tip)
    return button


def _swatch_style(accent: pm.Accent) -> str:
    return (f"QPushButton {{ border-radius: {SWATCH_SIZE // 2}px; border: 2px solid transparent; "
            f"background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {accent.blue}, stop:1 {accent.teal}); }} "
            f"QPushButton:hover {{ border-color: {accent.soft}; }} "
            f"QPushButton:checked {{ border-color: #ffffff; }}")


class SettingsPage(pages.Page):
    """Les paramètres de l'application : une page, des catégories, une recherche."""

    def __init__(self, ctl) -> None:
        super().__init__()
        self._ctl = ctl
        self._ctx = pages.PulseContext()
        self._name_edits: list[QLineEdit] = []
        self._current = SECTION_APP
        self._pending: str | None = None            # catégorie à montrer dès que la page a une taille
        self._jumping = False
        self._searching = False
        # (catégorie, carte, widget filtré, texte cherché) ; les titres de catégorie suivent leurs cartes
        self._entries: list[tuple[str, QFrame, QWidget, str]] = []
        self._cards: dict[QFrame, tuple[str, str]] = {}          # carte → (catégorie, titre)
        self._headings: dict[str, QLabel] = {}
        self._columns: dict[str, QVBoxLayout] = {}
        self._buttons: dict[str, QPushButton] = {}

        root = QHBoxLayout(self)
        root.setContentsMargins(pages.PAGE_MARGIN, pages.PAGE_MARGIN, pages.PAGE_MARGIN, pages.PAGE_MARGIN)
        root.setSpacing(pages.GAP)

        side, side_box = pages.make_card("PARAMÈTRES")
        side.setFixedWidth(SIDEBAR_WIDTH)
        side_box.setSpacing(4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher un réglage…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        side_box.addWidget(self.search)
        side_box.addSpacing(6)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for key, title in SECTIONS:
            button = QPushButton(title)
            button.setCheckable(True)
            button.setProperty("kind", "nav")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _checked=False, key=key: self.show_section(key))
            self._group.addButton(button)
            self._buttons[key] = button
            side_box.addWidget(button)
        side_box.addStretch(1)
        root.addWidget(side)

        self.content = QWidget()
        self.column = QVBoxLayout(self.content)
        self.column.setContentsMargins(0, 0, 6, 0)
        self.column.setSpacing(pages.GAP)
        builders = {SECTION_APP: self._build_app, SECTION_LOOK: self._build_look,
                    SECTION_AUDIO: self._build_audio, SECTION_INPUTS: self._build_inputs,
                    SECTION_STUDIO: self._build_studio, SECTION_ADVANCED: self._build_advanced}
        for key, title in SECTIONS:
            heading = pages.make_label(title, kind="h1")
            self._headings[key] = heading
            self.column.addWidget(heading)
            builders[key](key)
        self.empty_label = _hint("")
        self.empty_label.setVisible(False)
        self.column.addWidget(self.empty_label)
        self.column.addStretch(1)
        self.scroll = pages.make_scroll()
        self.scroll.setWidget(self.content)
        self.scroll.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        root.addWidget(self.scroll, 1)
        self.show_section(SECTION_APP)

    # ------------------------------------------------------------ squelette
    def _card(self, section: str, title: str):
        card, box = pages.make_card(title)
        box.setSpacing(14)
        self.column.addWidget(card)
        self._cards[card] = (section, title)
        return card, box

    def _add(self, section: str, card: QFrame, box, widget: QWidget, *keywords: str) -> None:
        """Pose `widget` dans la carte et le range parmi les réglages que la recherche sait filtrer."""
        box.addWidget(widget)
        self._entries.append((section, card, widget, " ".join(keywords)))

    def _row(self, section: str, card: QFrame, box, title: str, hint: str, control: QWidget,
             *keywords: str) -> None:
        self._add(section, card, box, _row(title, hint, control), title, hint, *keywords)

    # -------------------------------------------------------- navigation
    def show_section(self, key: str) -> None:
        if key not in self._headings:
            key = SECTION_APP
        self.search.clear()                              # la recherche est abandonnée : tout est de nouveau là
        self._current = key
        self._buttons[key].setChecked(True)
        self._pending = key
        self._jump()
        QTimer.singleShot(0, self._jump)                 # la mise en page n'est pas encore faite avant l'affichage

    def _jump(self) -> None:
        key = self._pending
        if key is None:
            return
        self._jumping = True
        try:
            self.scroll.verticalScrollBar().setValue(self._headings[key].y())
        finally:
            self._jumping = False

    def current_section(self) -> str:
        return self._current

    def _on_scrolled(self, value: int) -> None:
        """Quand on fait défiler à la main, la catégorie en cours suit (la dernière dont le titre est passé)."""
        if self._jumping or self.search.text().strip():
            return
        self._pending = None
        current = SECTIONS[0][0]
        for key, _title in SECTIONS:
            heading = self._headings[key]
            if heading.isVisible() and heading.y() <= value + 24:
                current = key
        if current != self._current:
            self._current = current
            self._buttons[current].setChecked(True)

    # ---------------------------------------------------------- recherche
    def _available(self, card: QFrame, widget: QWidget) -> bool:
        """Les réglages sans objet ici (pas d'effets en mode autonome, pas de redémarrage) restent cachés."""
        if card is self.fx_card:
            return self._ctx.fx
        if widget is self.restart_row:
            return self._ctl.can_restart()
        return True

    def filter(self, query: str = "") -> None:
        """Ne garde que les réglages qui correspondent (titre de la carte, intitulé, explication)."""
        query = (query or "").strip()
        visible_cards: set[QFrame] = set()
        for _section, card, widget, text in self._entries:
            match = self._available(card, widget) and pm.setting_matches(query, self._cards[card][1], text)
            widget.setVisible(match)
            if match:
                visible_cards.add(card)
        for card in self._cards:
            card.setVisible(card in visible_cards)
        shown_sections = {self._cards[card][0] for card in visible_cards}
        for key, heading in self._headings.items():
            heading.setVisible(key in shown_sections)
        empty = bool(query) and not visible_cards
        self.empty_label.setText(f"Aucun réglage ne correspond à « {query} »." if empty else "")
        self.empty_label.setVisible(empty)
        for key, button in self._buttons.items():
            pages.set_property(button, "dim", bool(query) and key not in shown_sections)
        if self._searching and not query:               # fin de la recherche : retour à la catégorie en cours
            self._pending = self._current
            QTimer.singleShot(0, self._jump)
        self._searching = bool(query)

    # ------------------------------------------------------------- GÉNÉRAL
    def _build_app(self, section: str) -> None:
        card, box = self._card(section, "FENÊTRE")
        self.tray_check = QCheckBox("Activé")
        self.tray_check.setChecked(bool(self._ctl.get_option("ui", "minimize_to_tray", False)))
        self.tray_check.toggled.connect(lambda on: self._ctl.set_option("ui", "minimize_to_tray", bool(on)))
        self._row(section, card, box, "Réduire dans la zone de notification",
                  "VoiceConnector reste actif en arrière-plan : le son continue de tourner.", self.tray_check,
                  "tray systray barre des tâches")
        self.media_check = QCheckBox("Activé")
        self.media_check.setChecked(bool(self._ctl.get_option("ui", "show_media", True)))
        self.media_check.toggled.connect(lambda on: self._ctl.set_ui_option("show_media", bool(on)))
        self._row(section, card, box, "Afficher la musique en cours",
                  "Titre et pochette du morceau joué, sur la sortie casque.", self.media_check,
                  "media lecture spotify")
        self._row(section, card, box, "Taille de la fenêtre", "Revient à la taille et à la position d'origine.",
                  _button("TAILLE COMPACTE", self._ctl.reset_window), "reset position compacte")

        card, box = self._card(section, "MISES À JOUR")
        self.update_check = QCheckBox("Activé")
        self.update_check.setChecked(bool(self._ctl.get_option("update", "check_on_start", True)))
        self.update_check.toggled.connect(lambda on: self._ctl.set_option("update", "check_on_start", bool(on)))
        self._row(section, card, box, "Vérifier au démarrage", "Cherche une nouvelle version à chaque lancement.",
                  self.update_check, "version")
        self.update_button = _button("RECHERCHER", self._ctl.check_updates)
        self.update_button.setEnabled(self._ctl.updates_available())
        self._row(section, card, box, "Rechercher maintenant",
                  "" if self.update_button.isEnabled()
                  else "Indisponible dans cette version (développement ou démonstration).",
                  self.update_button, "version")

        card, box = self._card(section, "À PROPOS")
        self._add(section, card, box, pages.make_label(f"{config.APP_NAME} {config.APP_VERSION}", kind="heading"),
                  "version")
        self._add(section, card, box,
                  _hint(f"Développé par {config.APP_AUTHORS}. Console de mixage pour Voicemeeter, "
                        "REAPER et les logiciels de musique."), "auteurs crédits")

    # ------------------------------------------------------------- APPARENCE
    def _build_look(self, section: str) -> None:
        card, box = self._card(section, "COULEUR D'ACCENT")
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        self.accent_buttons: dict[str, QPushButton] = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        for accent in pm.ACCENTS:
            swatch = QPushButton()
            swatch.setCheckable(True)
            swatch.setFixedSize(SWATCH_SIZE, SWATCH_SIZE)
            swatch.setCursor(Qt.CursorShape.PointingHandCursor)
            swatch.setToolTip(accent.name)
            swatch.setStyleSheet(_swatch_style(accent))
            swatch.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            swatch.clicked.connect(lambda _checked=False, key=accent.key: self._on_accent(key))
            group.addButton(swatch)
            self.accent_buttons[accent.key] = swatch
            line.addWidget(swatch)
        line.addStretch(1)
        self._row(section, card, box, "Couleur des onglets, des boutons et des câbles",
                  "S'applique tout de suite à tout l'écran.", holder, "accent thème couleur " +
                  " ".join(accent.name for accent in pm.ACCENTS))
        self.refresh_accent()

        card, box = self._card(section, "AFFICHAGE")
        self.effects_check = QCheckBox("Affiché")
        self.effects_check.setChecked(self._ctl.layout_flag("show_effects"))
        self.effects_check.toggled.connect(lambda on: self._ctl.set_layout_flag("show_effects", bool(on)))
        self._row(section, card, box, "Effets à droite du patchbay",
                  "La chaîne d'effets de chaque entrée, à côté des câbles.", self.effects_check,
                  "colonne latérale plugins")
        self.log_check = QCheckBox("Affiché")
        self.log_check.setChecked(self._ctl.layout_flag("show_log"))
        self.log_check.toggled.connect(lambda on: self._ctl.set_layout_flag("show_log", bool(on)))
        self._row(section, card, box, "Journal sous les effets", "Les dernières actions, utile pour comprendre "
                  "ce qui a changé.", self.log_check, "historique colonne latérale")

        card, box = self._card(section, "FOND D'ÉCRAN")
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        self.wallpaper_preview = QLabel()
        self.wallpaper_preview.setFixedSize(*PREVIEW_SIZE)
        self.wallpaper_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.wallpaper_preview.setProperty("kind", "preview")
        row.addWidget(self.wallpaper_preview, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(6)
        text.addWidget(pages.make_label("Image d'arrière-plan", kind="title"))
        self.wallpaper_status = _hint("")
        text.addWidget(self.wallpaper_status)
        text.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.wallpaper_choose = _button("CHOISIR UNE IMAGE…", self._choose_wallpaper,
                                        "PNG, JPG, BMP ou WebP : elle est copiée dans le dossier de VoiceConnector")
        self.wallpaper_clear = _button("RETIRER", self._ctl.clear_wallpaper, "Revient au fond d'origine")
        buttons.addWidget(self.wallpaper_choose)
        buttons.addWidget(self.wallpaper_clear)
        buttons.addStretch(1)
        text.addLayout(buttons)
        row.addLayout(text, 1)
        self._add(section, card, box, holder, "fond d'écran image arrière-plan wallpaper photo")

        card, box = self._card(section, "LISIBILITÉ")
        self.darkness_slider, self.darkness_value, line = self._slider_row(
            "Assombrir l'image", "Plus c'est sombre, plus le texte se lit facilement.",
            "background_darkness", 0, round(wallpaper.MAX_DARKNESS * 100))
        self._add(section, card, box, line, "assombrissement luminosité fond")
        self.opacity_slider, self.opacity_value, line = self._slider_row(
            "Opacité des panneaux", "Baisse-la pour voir l'image à travers les cartes.",
            "panel_opacity", round(wallpaper.MIN_PANEL_OPACITY * 100), 100)
        self._add(section, card, box, line, "transparence verre cartes")
        self._add(section, card, box,
                  _hint("Les réglages de couleurs et de polices sont dans Avancé › Apparence."), "police")
        self.refresh_appearance()

    def _on_accent(self, key: str) -> None:
        self._ctl.set_accent(key)
        self.refresh_accent()

    def refresh_accent(self) -> None:
        current = self._ctl.accent_key()
        for key, swatch in self.accent_buttons.items():
            swatch.blockSignals(True)
            swatch.setChecked(key == current)
            swatch.blockSignals(False)

    def _slider_row(self, title: str, hint: str, key: str, low: int, high: int):
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(low, high)
        slider.setFixedWidth(200)
        value = pages.make_label("", kind="value")
        value.setFixedWidth(48)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        line.addWidget(slider)
        line.addWidget(value)
        slider.valueChanged.connect(
            lambda number, key=key, value=value, slider=slider: self._on_look(key, number, value, slider))
        slider.sliderReleased.connect(lambda key=key, slider=slider: self._ctl.set_look(key, slider.value() / 100))
        return slider, value, _row(title, hint, holder)

    def _on_look(self, key: str, number: int, value: QLabel, slider: QSlider) -> None:
        value.setText(f"{number} %")
        self._ctl.set_look(key, number / 100, save=not slider.isSliderDown())     # enregistré au relâchement

    def _choose_wallpaper(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choisir une image d'arrière-plan", str(Path.home()),
                                              wallpaper.IMAGE_FILTER)
        if path:
            self._ctl.set_wallpaper(path)

    def refresh_appearance(self) -> None:
        """Remet les curseurs, l'aperçu et les boutons d'accord avec la config."""
        image = self._ctl.wallpaper_path()
        pixmap = QPixmap(str(image)) if image is not None else None
        has_image = pixmap is not None and not pixmap.isNull()
        for slider, value, key, default in (
                (self.darkness_slider, self.darkness_value, "background_darkness", wallpaper.DEFAULT_DARKNESS),
                (self.opacity_slider, self.opacity_value, "panel_opacity", wallpaper.DEFAULT_PANEL_OPACITY)):
            number = round((wallpaper.clamp_opacity if key == "panel_opacity" else wallpaper.clamp_darkness)(
                self._ctl.ui_value(key, default)) * 100)
            slider.blockSignals(True)
            slider.setValue(number)
            slider.blockSignals(False)
            value.setText(f"{number} %")
        self.darkness_slider.setEnabled(has_image)
        self.wallpaper_clear.setEnabled(has_image)
        if has_image and pixmap is not None:
            self.wallpaper_preview.setPixmap(self._thumbnail(pixmap))
            self.wallpaper_status.setText("Image personnalisée. Elle est cadrée pour remplir la fenêtre.")
        else:
            self.wallpaper_preview.setPixmap(QPixmap())
            self.wallpaper_preview.setText("Fond d'origine")
            self.wallpaper_status.setText("Aucune image : fond bleu nuit de VoiceConnector. "
                                          "Choisis une photo ou une illustration pour personnaliser l'écran.")

    @staticmethod
    def _thumbnail(pixmap: QPixmap) -> QPixmap:
        """L'image cadrée en 16/9 aux coins arrondis, à la taille de l'aperçu (moins la bordure)."""
        width, height = PREVIEW_SIZE[0] - 2, PREVIEW_SIZE[1] - 2
        cover = pixmap.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                              Qt.TransformationMode.SmoothTransformation)
        cover = cover.copy(QRect((cover.width() - width) // 2, (cover.height() - height) // 2, width, height))
        thumb = QPixmap(width, height)
        thumb.fill(Qt.GlobalColor.transparent)
        painter = QPainter(thumb)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, width, height), 9, 9)
        painter.setClipPath(path)
        painter.drawPixmap(0, 0, cover)
        painter.end()
        return thumb

    # ---------------------------------------------------------------- AUDIO
    def _build_audio(self, section: str) -> None:
        card, box = self._card(section, "MOTEUR AUDIO")
        self.engine_label = pages.make_label("…", kind="heading")
        self._add(section, card, box, self.engine_label, "moteur voicemeeter état")
        self.engine_status = _hint("")
        self._add(section, card, box, self.engine_status, "moteur voicemeeter état connexion")
        self.restart_button = _button("REDÉMARRER", self._ctl.restart_engine)
        self.restart_row = _row("Redémarrer le moteur", "À essayer en cas de craquements ou de coupures.",
                                self.restart_button)
        self._add(section, card, box, self.restart_row, "redémarrer relancer craquements coupures")
        self._row(section, card, box, "Mode et logiciel suivi",
                  "Voicemeeter ou autonome, logiciel audio suivi, disposition des canaux.",
                  _button("OUVRIR…", lambda: self._ctl.open_advanced(SETTINGS_TAB_LAYOUT)),
                  "autonome fl studio reaper cubase")
        self._row(section, card, box, "Périphériques", "Entrées et sorties physiques utilisées par la console.",
                  _button("OUVRIR…", lambda: self._ctl.open_advanced(SETTINGS_TAB_AUDIO)),
                  "micro casque carte son wdm asio")

        card, box = self._card(section, "LATENCE")
        self.buffer_choice = QComboBox()
        for samples, label in SettingsDialog.BUFFER_CHOICES:
            self.buffer_choice.addItem(label, samples)
        self.buffer_choice.setMinimumWidth(260)
        self.buffer_apply = _button("APPLIQUER", self._apply_buffer, "Voicemeeter redémarre son moteur audio")
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(self.buffer_choice, 1)
        line.addWidget(self.buffer_apply)
        self._row(section, card, box, "Tampon audio",
                  "Plus il est petit, plus la voix arrive vite, mais plus il faut de CPU : si le son craque, "
                  "remonte d'un cran. Le moteur redémarre (coupure d'une seconde).", holder,
                  "buffer latence échantillons retard")
        self.refresh_buffer()

        card, box = self._card(section, "OPTIONS DES MOTEURS")
        self.insert_check = self._option_check("voicemeeter", "manage_insert", True)
        self._row(section, card, box, "Insert automatique",
                  "Fait passer les entrées par leurs effets (insert Voicemeeter).", self.insert_check, "reaper fx")
        self.routing_check = self._option_check("reaper", "manage_routing", True)
        self._row(section, card, box, "Pistes REAPER automatiques",
                  "Crée une piste quand on ajoute un effet à une entrée qui n'en a pas.", self.routing_check,
                  "reaper plugin")
        self.close_check = QCheckBox("Activé")
        self.close_check.setChecked(bool(self._ctl.get_option("voicemeeter", "terminate_on_exit", True)))
        self.close_check.toggled.connect(
            lambda on: self._ctl.set_option("voicemeeter", "terminate_on_exit", bool(on)))
        self._row(section, card, box, "Fermer Voicemeeter en quittant", "", self.close_check, "quitter arrêt")

        self.fx_card, fx_box = self._card(section, "EFFETS")
        self.project_label = _hint("")
        self.project_button = _button("CHANGER DE PROJET…", self._ctl.project_clicked)
        self._row(section, self.fx_card, fx_box, "Projet d'effets", "", self.project_button, "reaper rpp fichier")
        self._add(section, self.fx_card, fx_box, self.project_label, "projet")

    def _option_check(self, section: str, key: str, default: bool) -> QCheckBox:
        check = QCheckBox("Activé")
        check.setChecked(bool(self._ctl.get_option(section, key, default)))
        check.toggled.connect(lambda on: self._ctl.set_engine_option(section, key, bool(on)))
        return check

    def refresh_buffer(self) -> None:
        self.buffer_choice.setCurrentIndex(max(0, self.buffer_choice.findData(self._ctl.buffer_samples())))

    def _apply_buffer(self) -> None:
        self._ctl.apply_buffer(int(self.buffer_choice.currentData() or 0))

    def set_engine_status(self, ok: bool, text: str, detail: str = "") -> None:
        self.engine_label.setText(self._ctx.engine_title)
        self.engine_status.setText(("● " if ok else "○ ") + (detail or text))

    def set_project(self, text: str, tip: str = "") -> None:
        self.project_label.setText(tip or text)
        self.project_button.setText(text if len(text) <= 26 else text[:25] + "…")
        self.project_button.setToolTip(tip or text)

    # --------------------------------------------------------------- ENTRÉES
    def _build_inputs(self, section: str) -> None:
        card, box = self._card(section, "NOMS DES ENTRÉES")
        self._add(section, card, box,
                  _hint("Le nom est repris partout : patchbay, REAPER et Voicemeeter. "
                        "Entrée ou clic ailleurs pour valider."), "nom renommer entrée")
        self._inputs_holder = QWidget()
        self._inputs_grid = QGridLayout(self._inputs_holder)
        self._inputs_grid.setContentsMargins(0, 0, 0, 0)
        self._inputs_grid.setHorizontalSpacing(12)
        self._inputs_grid.setVerticalSpacing(8)
        self._inputs_grid.setColumnStretch(1, 1)
        self._add(section, card, box, self._inputs_holder, "nom renommer entrée")

    def _rebuild_inputs(self, names: list[str]) -> None:
        while self._inputs_grid.count():
            item = self._inputs_grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._name_edits = []
        for index, name in enumerate(names):
            number = pages.make_label(str(index + 1), kind="num", center=True)
            number.setFixedWidth(22)
            edit = QLineEdit(name)
            edit.setMaxLength(NAME_MAX)
            edit.editingFinished.connect(lambda index=index, edit=edit: self._ctl.rename_to(index, edit.text()))
            self._name_edits.append(edit)
            self._inputs_grid.addWidget(number, index, 0)
            self._inputs_grid.addWidget(edit, index, 1)

    # ---------------------------------------------------------------- STUDIO
    def _build_studio(self, section: str) -> None:
        card, box = self._card(section, "STUDIO")
        self._row(section, card, box, "Fenêtre Studio",
                  "Pilote FL Studio, Cubase… : transport, channel rack, playlist.",
                  _button("OUVRIR STUDIO", self._ctl.open_studio), "transport playlist")
        card, box = self._card(section, "MODE MUSICAL")
        self.music_check = QCheckBox("Activé")
        self.music_check.clicked.connect(lambda checked=False: self._on_music_clicked(checked))
        self._row(section, card, box, "Disposition studio",
                  "Retour direct, canaux vocaux libérés, strips rangés pour un logiciel de musique.",
                  self.music_check, "musique mode musical")
        self.music_note = _hint("")
        self._add(section, card, box, self.music_note, "musique mode musical")

    def _on_music_clicked(self, checked: bool) -> None:
        self._ctl.set_music(bool(checked))
        self.refresh_music()                 # un refus (logiciel vocal) décoche la case

    def refresh_music(self) -> None:
        state = self._ctl.music_state()
        self.music_check.blockSignals(True)
        self.music_check.setChecked(bool(state is not None and state.checked))
        self.music_check.blockSignals(False)
        available = bool(state is not None and state.visible and state.enabled)
        self.music_check.setEnabled(available)
        if available:
            self.music_note.setText(state.tooltip if state is not None else "")
        else:
            self.music_note.setText("Disponible quand un logiciel de musique (FL Studio…) est suivi.")

    def showEvent(self, event) -> None:  # noqa: N802
        self.refresh_music()
        self.refresh_appearance()        # le fond a pu changer dans la fenêtre des réglages complets
        self.refresh_accent()
        self.refresh_buffer()
        super().showEvent(event)
        if self._pending is not None:
            QTimer.singleShot(0, self._jump)

    # ----------------------------------------------------------------- AVANCÉ
    def _build_advanced(self, section: str) -> None:
        card, box = self._card(section, "RÉGLAGES DÉTAILLÉS")
        self._add(section, card, box,
                  _hint("Tout le reste se règle dans la fenêtre des réglages complets : "
                        "couleurs détaillées, polices, noms des canaux, logiciels suivis."), "avancé détaillés")
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for title, tab in (("APPARENCE", SETTINGS_TAB_APPEARANCE), ("COULEURS", SETTINGS_TAB_COLORS),
                           ("CANAUX", SETTINGS_TAB_CHANNELS)):
            row.addWidget(_button(title, lambda tab=tab: self._ctl.open_advanced(tab)))
        row.addStretch(1)
        row.addWidget(_button("TOUS LES RÉGLAGES…", lambda: self._ctl.open_advanced()))
        self._add(section, card, box, holder, "apparence couleurs canaux polices tous réglages")

        card, box = self._card(section, "DONNÉES")
        self._row(section, card, box, "Dossier de VoiceConnector",
                  "Configuration, fond d'écran et journaux : utile pour une sauvegarde ou un dépannage.",
                  _button("OUVRIR LE DOSSIER", self._ctl.open_data_folder), "journal log config sauvegarde")

    # --------------------------------------------- interface commune des pages
    def rebuild(self, ctx: pages.PulseContext) -> None:
        self._ctx = ctx
        self.engine_label.setText(ctx.engine_title)
        self._rebuild_inputs(list(ctx.names))
        self.filter(self.search.text())          # effets et redémarrage : présents ou non selon le mode
        self.refresh_music()

    def apply_names(self, names: list[str]) -> None:
        for edit, name in zip(self._name_edits, names):
            if not edit.hasFocus() and edit.text() != name:
                edit.setText(name)
