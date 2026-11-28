"""
Onglet PARAMÈTRES de l'écran principal : les réglages de l'application (et pas seulement de la console).

Cinq catégories à gauche, leurs cartes à droite :
- APPLICATION : fenêtre (zone de notification, taille), mises à jour, version ;
- AUDIO : moteur audio, mode et logiciel suivi, projet d'effets ;
- ENTRÉES : le nom de chaque entrée (repris partout : mixeur, REAPER, Voicemeeter) ;
- STUDIO & MUSIQUE : fenêtre Studio et Mode musical ;
- AVANCÉ : accès aux réglages détaillés (apparence, couleurs, canaux, latence…).

La page ne garde aucune logique : chaque réglage part vers la vue (`ctl`), qui l'envoie à la fenêtre
principale, laquelle enregistre la config.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from core import config
from ui import pulse_pages as pages
from ui.settings_dialog import (SETTINGS_TAB_APPEARANCE, SETTINGS_TAB_AUDIO, SETTINGS_TAB_CHANNELS,
                                SETTINGS_TAB_COLORS, SETTINGS_TAB_LAYOUT)

SECTION_APP, SECTION_AUDIO, SECTION_INPUTS, SECTION_STUDIO, SECTION_ADVANCED = (
    "app", "audio", "inputs", "studio", "advanced")
SECTIONS: tuple[tuple[str, str], ...] = (
    (SECTION_APP, "Application"), (SECTION_AUDIO, "Audio"), (SECTION_INPUTS, "Entrées"),
    (SECTION_STUDIO, "Studio & musique"), (SECTION_ADVANCED, "Avancé"))
SIDEBAR_WIDTH = 210
NAME_MAX = 30                  # comme `MainWindow.rename_strip`


def _hint(text: str) -> QLabel:
    label = pages.make_label(text, dim=True)
    label.setWordWrap(True)
    return label


def _row(title: str, hint: str, control: QWidget) -> QHBoxLayout:
    """Une ligne de réglage : titre et explication à gauche, commande à droite."""
    row = QHBoxLayout()
    row.setSpacing(16)
    text = QVBoxLayout()
    text.setSpacing(2)
    text.addWidget(pages.make_label(title, kind="title"))
    if hint:
        text.addWidget(_hint(hint))
    row.addLayout(text, 1)
    row.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


def _button(text: str, handler, tip: str = "") -> QPushButton:
    button = QPushButton(text)
    button.clicked.connect(lambda _checked=False: handler())
    if tip:
        button.setToolTip(tip)
    return button


class SettingsPage(pages.Page):
    """Les paramètres de l'application, rangés par catégorie."""

    def __init__(self, ctl) -> None:
        super().__init__()
        self._ctl = ctl
        self._ctx = pages.PulseContext()
        self._name_edits: list[QLineEdit] = []
        root = QHBoxLayout(self)
        root.setContentsMargins(pages.PAGE_MARGIN, pages.PAGE_MARGIN, pages.PAGE_MARGIN, pages.PAGE_MARGIN)
        root.setSpacing(pages.GAP)

        side, side_box = pages.make_card("PARAMÈTRES")
        side.setFixedWidth(SIDEBAR_WIDTH)
        side_box.setSpacing(4)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}
        self.stack = QStackedWidget()
        self._pages: dict[str, QWidget] = {}
        builders = {SECTION_APP: self._build_app, SECTION_AUDIO: self._build_audio,
                    SECTION_INPUTS: self._build_inputs, SECTION_STUDIO: self._build_studio,
                    SECTION_ADVANCED: self._build_advanced}
        for key, title in SECTIONS:
            button = QPushButton(title)
            button.setCheckable(True)
            button.setProperty("kind", "nav")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _checked=False, key=key: self.show_section(key))
            self._group.addButton(button)
            self._buttons[key] = button
            side_box.addWidget(button)
            column = QVBoxLayout()
            page = self._scrolled(column)
            builders[key](column)
            self._pages[key] = page
            self.stack.addWidget(page)
        side_box.addStretch(1)
        root.addWidget(side)
        root.addWidget(self.stack, 1)
        self.show_section(SECTION_APP)

    # ------------------------------------------------------------ squelette
    @staticmethod
    def _scrolled(column: QVBoxLayout) -> QWidget:
        """Une section : ses cartes l'une sous l'autre, avec défilement si la fenêtre est basse."""
        content = QWidget()
        content.setLayout(column)
        column.setContentsMargins(0, 0, 6, 0)
        column.setSpacing(pages.GAP)
        scroll = pages.make_scroll()
        scroll.setWidget(content)
        return scroll

    @staticmethod
    def _card(column: QVBoxLayout, title: str):
        card, box = pages.make_card(title)
        box.setSpacing(14)
        column.addWidget(card)
        return box

    def show_section(self, key: str) -> None:
        if key not in self._pages:
            key = SECTION_APP
        self._buttons[key].setChecked(True)
        self.stack.setCurrentWidget(self._pages[key])

    def current_section(self) -> str:
        for key, page in self._pages.items():
            if page is self.stack.currentWidget():
                return key
        return SECTION_APP

    # ---------------------------------------------------------- APPLICATION
    def _build_app(self, column: QVBoxLayout) -> None:
        box = self._card(column, "FENÊTRE")
        self.tray_check = QCheckBox("Activé")
        self.tray_check.setChecked(bool(self._ctl.get_option("ui", "minimize_to_tray", False)))
        self.tray_check.toggled.connect(lambda on: self._ctl.set_option("ui", "minimize_to_tray", bool(on)))
        box.addLayout(_row("Réduire dans la zone de notification",
                           "VoiceConnector reste actif en arrière-plan : le son continue de tourner.",
                           self.tray_check))
        box.addLayout(_row("Taille de la fenêtre", "Revient à la taille et à la position d'origine.",
                           _button("TAILLE COMPACTE", self._ctl.reset_window)))

        box = self._card(column, "MISES À JOUR")
        self.update_check = QCheckBox("Activé")
        self.update_check.setChecked(bool(self._ctl.get_option("update", "check_on_start", True)))
        self.update_check.toggled.connect(lambda on: self._ctl.set_option("update", "check_on_start", bool(on)))
        box.addLayout(_row("Vérifier au démarrage", "Cherche une nouvelle version à chaque lancement.",
                           self.update_check))
        self.update_button = _button("RECHERCHER", self._ctl.check_updates)
        self.update_button.setEnabled(self._ctl.updates_available())
        box.addLayout(_row("Rechercher maintenant",
                           "" if self.update_button.isEnabled()
                           else "Indisponible dans cette version (développement ou démonstration).",
                           self.update_button))

        box = self._card(column, "À PROPOS")
        box.addWidget(pages.make_label(f"{config.APP_NAME} {config.APP_VERSION}", kind="heading"))
        box.addWidget(_hint(f"Développé par {config.APP_AUTHORS}. Console de mixage pour Voicemeeter, "
                            "REAPER et les logiciels de musique."))
        column.addStretch(1)

    # ---------------------------------------------------------------- AUDIO
    def _build_audio(self, column: QVBoxLayout) -> None:
        box = self._card(column, "MOTEUR AUDIO")
        self.engine_label = pages.make_label("…", kind="heading")
        box.addWidget(self.engine_label)
        self.engine_status = _hint("")
        box.addWidget(self.engine_status)
        self.restart_row = QWidget()
        restart = QHBoxLayout(self.restart_row)
        restart.setContentsMargins(0, 0, 0, 0)
        restart.addLayout(_row("Redémarrer le moteur", "À essayer en cas de craquements ou de coupures.",
                               _button("REDÉMARRER", self._ctl.restart_engine)))
        box.addWidget(self.restart_row)
        box.addLayout(_row("Mode et logiciel suivi",
                           "Voicemeeter ou autonome, logiciel audio suivi, disposition des canaux.",
                           _button("OUVRIR…", lambda: self._ctl.open_advanced(SETTINGS_TAB_LAYOUT))))
        box.addLayout(_row("Tampon et périphériques", "Latence du moteur, entrées et sorties.",
                           _button("OUVRIR…", lambda: self._ctl.open_advanced(SETTINGS_TAB_AUDIO))))

        self.fx_card, fx_box = pages.make_card("EFFETS")
        fx_box.setSpacing(14)
        self.project_label = _hint("")
        self.project_button = _button("CHANGER DE PROJET…", self._ctl.project_clicked)
        fx_box.addLayout(_row("Projet d'effets", "", self.project_button))
        fx_box.addWidget(self.project_label)
        column.addWidget(self.fx_card)
        column.addStretch(1)

    def set_engine_status(self, ok: bool, text: str, detail: str = "") -> None:
        self.engine_label.setText(self._ctx.engine_title)
        self.engine_status.setText(("● " if ok else "○ ") + (detail or text))

    def set_project(self, text: str, tip: str = "") -> None:
        self.project_label.setText(tip or text)
        self.project_button.setText(text if len(text) <= 26 else text[:25] + "…")
        self.project_button.setToolTip(tip or text)

    # --------------------------------------------------------------- ENTRÉES
    def _build_inputs(self, column: QVBoxLayout) -> None:
        self._inputs_box = self._card(column, "NOMS DES ENTRÉES")
        self._inputs_box.addWidget(_hint("Le nom est repris partout : mixeur, patchbay, REAPER et Voicemeeter. "
                                         "Entrée ou clic ailleurs pour valider."))
        self._inputs_grid = QGridLayout()
        self._inputs_grid.setHorizontalSpacing(12)
        self._inputs_grid.setVerticalSpacing(8)
        self._inputs_grid.setColumnStretch(1, 1)
        self._inputs_box.addLayout(self._inputs_grid)
        column.addStretch(1)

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
    def _build_studio(self, column: QVBoxLayout) -> None:
        box = self._card(column, "STUDIO")
        box.addLayout(_row("Fenêtre Studio",
                           "Pilote FL Studio, Cubase… : transport, channel rack, playlist.",
                           _button("OUVRIR STUDIO", self._ctl.open_studio)))
        box = self._card(column, "MODE MUSICAL")
        self.music_check = QCheckBox("Activé")
        self.music_check.clicked.connect(lambda checked=False: self._on_music_clicked(checked))
        box.addLayout(_row("Disposition studio",
                           "Retour direct, canaux vocaux libérés, strips rangés pour un logiciel de musique.",
                           self.music_check))
        self.music_note = _hint("")
        box.addWidget(self.music_note)
        column.addStretch(1)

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
        super().showEvent(event)

    # ----------------------------------------------------------------- AVANCÉ
    def _build_advanced(self, column: QVBoxLayout) -> None:
        box = self._card(column, "RÉGLAGES DÉTAILLÉS")
        box.addWidget(_hint("Tout le reste se règle dans la fenêtre des réglages complets : "
                            "apparence, couleurs, noms des canaux, latence, logiciels suivis."))
        row = QHBoxLayout()
        row.setSpacing(8)
        for title, tab in (("APPARENCE", SETTINGS_TAB_APPEARANCE), ("COULEURS", SETTINGS_TAB_COLORS),
                           ("CANAUX", SETTINGS_TAB_CHANNELS)):
            row.addWidget(_button(title, lambda tab=tab: self._ctl.open_advanced(tab)))
        row.addStretch(1)
        row.addWidget(_button("TOUS LES RÉGLAGES…", lambda: self._ctl.open_advanced()))
        box.addLayout(row)
        column.addStretch(1)

    # --------------------------------------------- interface commune des pages
    def rebuild(self, ctx: pages.PulseContext) -> None:
        self._ctx = ctx
        self.engine_label.setText(ctx.engine_title)
        self._rebuild_inputs(list(ctx.names))
        self.fx_card.setVisible(ctx.fx)
        self.restart_row.setVisible(self._ctl.can_restart())
        self.refresh_music()

    def apply_names(self, names: list[str]) -> None:
        for edit, name in zip(self._name_edits, names):
            if not edit.hasFocus() and edit.text() != name:
                edit.setText(name)
