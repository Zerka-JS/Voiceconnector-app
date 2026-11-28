"""L'écran principal dans la fenêtre VoiceConnector, en démo (Voicemeeter simulé).

On agit comme l'utilisateur (clics, glisser sur le patchbay, presets, menus) et on vérifie ce que
le moteur en retient : un écran qui ne commande rien serait le pire des bugs."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from conftest import pump  # noqa: E402
from core import pulse_model as pm  # noqa: E402
from ui import pulse_settings  # noqa: E402
from ui import pulse_widgets as pw  # noqa: E402


@pytest.fixture
def pulse(qapp, pulse_cfg):
    from core.app_volume import DemoAppVolumes
    from core.demo import DemoProcesses, DemoReaper, DemoVoicemeeter
    from ui.main_window import MainWindow

    vm, reaper = DemoVoicemeeter(pulse_cfg), DemoReaper(pulse_cfg)
    window = MainWindow(cfg=pulse_cfg, vm=vm, reaper=reaper, processes=DemoProcesses(), persist=False,
                        apps=DemoAppVolumes())
    window.resize(1500, 900)
    window.show()
    pump(qapp, 0.3)
    yield window.pulse, window, vm
    window.close()


def strip_of(vm, index):
    return vm._strips[index]


# --------------------------------------------------------------------------- #
# Construction et onglets
# --------------------------------------------------------------------------- #
def test_pulse_is_the_central_widget_and_settings_is_a_tab(pulse):
    view, window, _vm = pulse
    assert window.centralWidget() is view
    assert view.pages[pm.TAB_SETTINGS] is view.settings
    assert "console" not in view.pages                  # la console d'origine n'a plus d'onglet
    assert window.background.parent() is None           # elle tourne en arrière-plan, sans être affichée


def test_console_view_keeps_the_original_window(qapp, cfg):
    from core.app_volume import DemoAppVolumes
    from core.demo import DemoProcesses, DemoReaper, DemoVoicemeeter
    from ui.main_window import MainWindow

    window = MainWindow(cfg=cfg, vm=DemoVoicemeeter(cfg), reaper=DemoReaper(cfg), processes=DemoProcesses(),
                        persist=False, apps=DemoAppVolumes())
    assert window.pulse is None
    assert window.centralWidget() is window.background
    window.close()


def test_every_tab_shows_and_is_remembered(pulse, qapp):
    view, window, _vm = pulse
    for tab, _label in pm.TABS:
        view.show_tab(tab)
        pump(qapp, 0.05)
        assert view.current_tab() == tab
        assert view.stack.currentWidget() is view.pages[tab]
        assert not view.grab().isNull()
    assert window._cfg["pulse"]["tab"] == pm.TAB_SETTINGS


def test_unknown_tab_falls_back_to_the_dashboard(pulse):
    view, _window, _vm = pulse
    view.show_tab("n'importe quoi")
    assert view.current_tab() == pm.DEFAULT_TAB


def test_hidden_console_still_drives_the_engine(pulse, qapp):
    _view, window, vm = pulse
    pump(qapp, 0.1)
    assert window.strips
    window.strips[0].mute.setChecked(not strip_of(vm, 0).mute)
    pump(qapp, 0.1)
    assert strip_of(vm, 0).mute == window.strips[0].mute.isChecked()


def test_pages_have_one_row_per_strip(pulse):
    view, window, _vm = pulse
    count = len(window.strips)
    assert count > 0
    assert len(view.mixer.channels) == count
    assert len(view.dash.rows) == count
    assert len(view.matrix.dots) == count


# --------------------------------------------------------------------------- #
# Commandes
# --------------------------------------------------------------------------- #
def test_mute_button_reaches_the_engine_and_every_page(pulse, qapp):
    view, _window, vm = pulse
    before = strip_of(vm, 1).mute
    view.show_tab(pm.TAB_MIX)
    view.mixer.channels[1].controls.mute.click()
    pump(qapp, 0.1)
    assert strip_of(vm, 1).mute is (not before)
    assert view.dash.rows[1].controls.mute.isChecked() is (not before)
    view.dash.rows[1].controls.mute.click()
    pump(qapp, 0.1)
    assert strip_of(vm, 1).mute is before
    assert view.mixer.channels[1].controls.mute.isChecked() is before


def test_slider_sets_the_gain_and_engine_changes_move_the_slider(pulse, qapp):
    view, _window, vm = pulse
    controls = view.mixer.channels[0].controls
    controls.slider.setValue(pm.gain_to_slider(-12.0))
    pump(qapp, 0.1)
    assert strip_of(vm, 0).gain == pytest.approx(-12.0, abs=0.2)
    vm.set_gain(0, -3.0)
    pump(qapp, 0.1)
    assert pm.slider_to_gain(controls.slider.value()) == pytest.approx(-3.0, abs=0.2)
    assert view.dash.rows[0].controls.db_label.text() == pm.format_db(-3.0)


def test_engine_sync_does_not_send_commands_back(pulse, qapp):
    view, _window, vm = pulse
    sent = []
    original = vm.set_gain
    vm.set_gain = lambda *args, **kwargs: (sent.append(args), original(*args, **kwargs))[1]
    view.on_params(view._params)
    pump(qapp, 0.1)
    assert sent == []


def test_route_buttons_and_matrix_agree(pulse, qapp):
    view, _window, vm = pulse
    assert view.ctx.routing and view.ctx.outputs
    before = bool(strip_of(vm, 0).routes[0])
    view.show_tab(pm.TAB_MATRIX)
    view.matrix.dots[0][0].click()
    pump(qapp, 0.1)
    assert bool(strip_of(vm, 0).routes[0]) is (not before)
    assert view.mixer.channels[0].controls.routes[0].isChecked() is (not before)
    assert view.dash.rows[0].controls.routes[0].isChecked() is (not before)
    view.mixer.channels[0].controls.routes[0].click()
    pump(qapp, 0.1)
    assert bool(strip_of(vm, 0).routes[0]) is before
    assert view.matrix.dots[0][0].isChecked() is before


def test_solo_mutes_the_others(pulse, qapp):
    view, window, vm = pulse
    view.show_tab(pm.TAB_MIX)
    view.mixer.channels[2].controls.solo.click()
    pump(qapp, 0.1)
    assert window.strips[2].solo.isChecked()
    assert [strip_of(vm, i).mute for i in range(len(window.strips))] == [i != 2 for i in range(len(window.strips))]
    view.mixer.channels[2].controls.solo.click()
    pump(qapp, 0.1)
    assert not window.strips[2].solo.isChecked()


def test_headphone_slider_drives_the_engine(pulse, qapp):
    view, _window, vm = pulse
    master = view.mixer.master.controls
    master.slider.setValue(pm.gain_to_slider(-9.0))
    pump(qapp, 0.1)
    assert vm._headphone == pytest.approx(-9.0, abs=0.2)


def test_mute_all_button(pulse, qapp):
    view, window, vm = pulse
    view.mute_all()
    pump(qapp, 0.2)
    assert all(strip_of(vm, i).mute for i in range(len(window.strips)))


def test_restart_engine_button(pulse):
    view, _window, vm = pulse
    before = vm.restarts
    view.restart_engine()
    assert vm.restarts == before + 1


# --------------------------------------------------------------------------- #
# Patchbay
# --------------------------------------------------------------------------- #
def drag_cable(patch, strip, output):
    geo = patch.geo
    x0, y0 = geo.in_port(strip)
    x1, y1 = geo.out_port(output)
    QTest.mousePress(patch, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(x0), int(y0)))
    QTest.mouseMove(patch, QPoint(int((x0 + x1) / 2), int((y0 + y1) / 2)))
    QTest.mouseRelease(patch, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(x1), int(y1)))


def test_patchbay_drag_creates_a_cable_and_click_cuts_it(pulse, qapp):
    view, _window, vm = pulse
    view.show_tab(pm.TAB_PATCH)
    patch = view.patch.patch
    view.set_route(0, 0, False)
    pump(qapp, 0.1)
    assert (0, 0) not in patch.routes()
    drag_cable(patch, 0, 0)
    pump(qapp, 0.1)
    assert strip_of(vm, 0).routes[0]
    assert (0, 0) in patch.routes()
    # clic au milieu du câble : il est coupé
    (x0, y0), _c1, _c2, (x1, y1) = patch.geo.cable(0, 0)
    point = pm.bezier_point(patch.geo.cable(0, 0), 0.5)
    pos = QPoint(int(point[0]), int(point[1]))
    QTest.mouseClick(patch, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    pump(qapp, 0.1)
    assert not strip_of(vm, 0).routes[0]
    assert (0, 0) not in patch.routes()


def test_patchbay_release_in_the_void_creates_nothing(pulse, qapp):
    view, _window, vm = pulse
    view.show_tab(pm.TAB_PATCH)
    patch = view.patch.patch
    view.set_route(0, 0, False)
    pump(qapp, 0.1)
    x0, y0 = patch.geo.in_port(0)
    QTest.mousePress(patch, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(x0), int(y0)))
    QTest.mouseRelease(patch, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(x0) + 20, int(y0)))
    pump(qapp, 0.1)
    assert not strip_of(vm, 0).routes[0]


# --------------------------------------------------------------------------- #
# Presets
# --------------------------------------------------------------------------- #
def test_preset_save_change_and_load(pulse, qapp):
    view, _window, vm = pulse
    vm.set_gain(0, -6.0)
    vm.set_mute(1, True)
    pump(qapp, 0.1)
    view.save_preset("soirée")
    assert "soirée" in view.presets.names()
    vm.set_gain(0, 0.0)
    vm.set_mute(1, False)
    pump(qapp, 0.1)
    view.load_preset("soirée")
    pump(qapp, 0.2)
    assert strip_of(vm, 0).gain == pytest.approx(-6.0, abs=0.2)
    assert strip_of(vm, 1).mute
    view.delete_preset("soirée")
    assert "soirée" not in view.presets.names()


def test_preset_without_name_is_refused(pulse):
    view, _window, _vm = pulse
    view.save_preset("   ")
    assert view.presets.names() == []


def test_presets_survive_in_the_config(pulse):
    view, window, _vm = pulse
    view.save_preset("a")
    assert "a" in window._cfg["pulse"]["presets"]


def test_unknown_preset_loads_nothing(pulse):
    view, _window, _vm = pulse
    view.load_preset("fantôme")
    view.load_preset("")
    assert "Aucun preset" in view.log_model.text()


def test_there_is_no_bottom_bar_any_more(pulse):
    view, _window, _vm = pulse
    for name in ("footer", "preset_name", "preset_combo"):
        assert not hasattr(view, name)
    assert view.stack.geometry().bottom() >= view.height() - 2          # les pages vont jusqu'en bas de la fenêtre


# --------------------------------------------------------------------------- #
# Menus (remplacés : un vrai menu bloquerait la boucle)
# --------------------------------------------------------------------------- #
@pytest.fixture
def choose(monkeypatch):
    """Remplace le menu : `choose("mute")` fait « cliquer » cette entrée au prochain menu."""
    state = {"key": None, "seen": []}

    def fake(_parent, items, _pos):
        state["seen"].append(pm.clean_menu(items))
        return state["key"]

    monkeypatch.setattr(pw, "run_menu", fake)

    def pick(key):
        state["key"] = key
        return state["seen"]
    return pick


def test_strip_menu_mute_and_cut_all(pulse, qapp, choose):
    view, _window, vm = pulse
    before = strip_of(vm, 0).mute
    seen = choose("mute")
    view.strip_menu(0, QPoint(0, 0))
    pump(qapp, 0.1)
    assert seen and strip_of(vm, 0).mute is (not before)
    view.set_route(0, 0, True)
    pump(qapp, 0.1)
    choose("cut_all")
    view.strip_menu(0, QPoint(0, 0))
    pump(qapp, 0.1)
    assert not any(strip_of(vm, 0).routes[:len(view.ctx.outputs)])


def test_cable_and_output_menus(pulse, qapp, choose):
    view, _window, vm = pulse
    view.set_route(0, 0, True)
    view.set_route(1, 0, True)
    pump(qapp, 0.1)
    choose("cut")
    view.cable_menu(0, 0, QPoint(0, 0))
    pump(qapp, 0.1)
    assert not strip_of(vm, 0).routes[0] and strip_of(vm, 1).routes[0]
    choose("cut_output")
    view.output_menu(0, QPoint(0, 0))
    pump(qapp, 0.1)
    assert not strip_of(vm, 1).routes[0]


def test_presets_menu_loads_saves_and_deletes(pulse, qapp, choose, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    view, _window, vm = pulse
    vm.set_gain(0, -9.0)
    pump(qapp, 0.1)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_args, **_kwargs: ("scène", True))
    seen = choose("save")
    view.presets_menu()
    assert "scène" in view.presets.names()
    labels = [entry.text for entry in seen[-1]]
    assert "Enregistrer l'état actuel…" in labels
    seen = choose("load:scène")
    vm.set_gain(0, 0.0)
    pump(qapp, 0.1)
    view.presets_menu()
    pump(qapp, 0.2)
    assert any(entry.key == "load:scène" for entry in seen[-1])
    assert strip_of(vm, 0).gain == pytest.approx(-9.0, abs=0.2)
    choose("delete:scène")
    view.presets_menu()
    assert "scène" not in view.presets.names()


def test_presets_menu_cancelled_dialog_saves_nothing(pulse, choose, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    view, _window, _vm = pulse
    monkeypatch.setattr(QInputDialog, "getText", lambda *_args, **_kwargs: ("jamais", False))
    choose("save")
    view.presets_menu()
    assert view.presets.names() == []


def test_menu_with_nothing_chosen_changes_nothing(pulse, qapp, choose):
    view, _window, vm = pulse
    before = (strip_of(vm, 0).mute, tuple(strip_of(vm, 0).routes))
    choose(None)
    view.strip_menu(0, QPoint(0, 0))
    view.output_menu(0, QPoint(0, 0))
    view.cable_menu(0, 0, QPoint(0, 0))
    assert (strip_of(vm, 0).mute, tuple(strip_of(vm, 0).routes)) == before


def test_out_of_range_indexes_are_ignored(pulse, choose):
    view, _window, _vm = pulse
    choose("mute")
    for call in (lambda: view.strip_menu(99, QPoint()), lambda: view.output_menu(99, QPoint()),
                 lambda: view.cable_menu(99, 0, QPoint()), lambda: view.set_mute(99, True),
                 lambda: view.set_gain(-1, 0.0), lambda: view.set_route(0, 99, True)):
        call()


# --------------------------------------------------------------------------- #
# Journal, barre d'état, effets, robustesse
# --------------------------------------------------------------------------- #
def test_actions_are_logged_and_the_log_can_be_cleared(pulse, qapp):
    view, _window, _vm = pulse
    view.set_mute(0, True)
    pump(qapp, 0.3)
    assert "muet" in view.dash.log_view.toPlainText()
    view.clear_log()
    pump(qapp, 0.3)
    assert "muet" not in view.dash.log_view.toPlainText()


def test_stats_bar_follows_the_routes(pulse, qapp):
    view, _window, _vm = pulse
    view.set_route(0, 0, True)
    pump(qapp, 0.2)
    assert "câble" in view.stats_label.text()


def test_effects_page_lists_tracks_and_filters(pulse, qapp):
    view, _window, _vm = pulse
    view.show_tab(pm.TAB_FX)
    pump(qapp, 0.5)
    panel = view.effects.panel
    panel.filter.setText("zzz-introuvable")
    pump(qapp, 0.1)
    panel.filter.setText("")
    pump(qapp, 0.1)
    assert not view.grab().isNull()


def test_rename_reaches_every_page(pulse):
    view, _window, _vm = pulse
    view.on_renamed(0, "Studio")
    assert view.ctx.names[0] == "Studio"
    assert view.mixer.channels[0].name_label.text()
    assert view.matrix._name_labels[0].text() == "Studio"


def test_rebuild_twice_does_not_crash_or_leak_pages(pulse, qapp):
    view, _window, _vm = pulse
    for _ in range(3):
        view.rebuild()
        pump(qapp, 0.05)
    assert len(view.mixer.channels) == len(view.dash.rows)


def test_a_failing_pulse_hook_never_breaks_the_console(pulse, qapp, monkeypatch):
    view, window, vm = pulse

    def boom(*_args, **_kwargs):
        raise RuntimeError("panne simulée")

    monkeypatch.setattr(view, "on_params", boom)
    vm.set_gain(0, -4.0)
    pump(qapp, 0.2)
    assert window.isVisible()


def test_standalone_engine_hides_the_presets(pulse, qapp):
    view, window, _vm = pulse
    assert view.presets_button.isVisible()
    window._standalone = True                      # ce que fait le mode « sans Voicemeeter »
    view.rebuild()
    pump(qapp, 0.1)
    assert not view.presets_button.isVisible()
    assert view.dash.engine_title.text() == "AUDIO WINDOWS"
    window._standalone = False
    view.rebuild()
    pump(qapp, 0.1)
    assert view.presets_button.isVisible()


def test_broken_pulse_view_falls_back_to_the_console(qapp, pulse_cfg, monkeypatch):
    from core.app_volume import DemoAppVolumes
    from core.demo import DemoProcesses, DemoReaper, DemoVoicemeeter
    from ui import main_window

    def boom(_window):
        raise RuntimeError("panne simulée")

    monkeypatch.setattr(main_window, "PulseView", boom)
    window = main_window.MainWindow(cfg=pulse_cfg, vm=DemoVoicemeeter(pulse_cfg), reaper=DemoReaper(pulse_cfg),
                                    processes=DemoProcesses(), persist=False, apps=DemoAppVolumes())
    window.show()
    pump(qapp, 0.2)
    assert window.pulse is None
    assert window.centralWidget() is window.background
    window.close()


# --------------------------------------------------------------------------- #
# Onglet PARAMÈTRES
# --------------------------------------------------------------------------- #
def test_settings_page_shows_every_section(pulse):
    view, _window, _vm = pulse
    for key, _title in pulse_settings.SECTIONS:
        view.settings.show_section(key)
        assert view.settings.current_section() == key
    view.settings.show_section("n'importe quoi")
    assert view.settings.current_section() == pulse_settings.SECTION_APP


def test_open_settings_goes_to_the_settings_tab(pulse):
    view, _window, _vm = pulse
    view.open_settings(pulse_settings.SECTION_STUDIO)
    assert view.current_tab() == pm.TAB_SETTINGS
    assert view.settings.current_section() == pulse_settings.SECTION_STUDIO


def test_settings_option_is_written_to_the_config(pulse):
    view, window, _vm = pulse
    view.settings.tray_check.setChecked(True)
    assert window._cfg["ui"]["minimize_to_tray"] is True
    view.settings.tray_check.setChecked(False)
    assert window._cfg["ui"]["minimize_to_tray"] is False
    view.settings.update_check.setChecked(False)
    assert window._cfg["update"]["check_on_start"] is False


def test_renaming_an_input_from_the_settings_reaches_the_app(pulse, qapp):
    view, window, _vm = pulse
    assert len(view.settings._name_edits) == len(window.strips)
    edit = view.settings._name_edits[0]
    edit.setText("Micro studio")
    edit.editingFinished.emit()
    pump(qapp, 0.1)
    assert window.strips[0].strip_name() == "Micro studio"
    assert view.ctx.names[0] == "Micro studio"


def test_music_mode_checkbox_follows_the_session(pulse):
    view, window, _vm = pulse
    view.settings.refresh_music()
    state = window._session.button()
    assert view.settings.music_check.isEnabled() == bool(state.visible and state.enabled)
    assert view.settings.music_check.isChecked() == bool(state.checked)


# --------------------------------------------------------------------------- #
# Fond d'écran, apparence
# --------------------------------------------------------------------------- #
@pytest.fixture
def picture(tmp_path):
    """Une vraie image (dégradé 320×180) à choisir comme fond."""
    from PySide6.QtGui import QColor, QImage

    path = tmp_path / "paysage.png"
    image = QImage(320, 180, QImage.Format.Format_RGB32)
    image.fill(QColor("#c0392b"))
    assert image.save(str(path))
    return path


def test_wallpaper_is_painted_behind_the_pages(pulse, qapp, picture):
    view, window, _vm = pulse
    assert not view.has_wallpaper()
    assert view.set_wallpaper(str(picture))
    pump(qapp, 0.1)
    assert view.has_wallpaper()
    assert window._cfg["ui"]["background_image"] == "background.png"
    view.set_look("background_darkness", 0.0)                       # image telle quelle : le rouge de l'image
    shot = view.grab().toImage()
    pixel = shot.pixelColor(shot.width() // 2, shot.height() - 3)   # sous les pages, en bas : le fond seul
    assert pixel.red() > pixel.blue() + 40


def test_choosing_a_first_wallpaper_makes_panels_translucent(pulse, picture):
    view, window, _vm = pulse
    assert window._cfg["ui"]["panel_opacity"] == 1.0
    view.set_wallpaper(str(picture))
    assert window._cfg["ui"]["panel_opacity"] == pytest.approx(0.78)
    view.set_look("panel_opacity", 0.55)
    assert window._cfg["ui"]["panel_opacity"] == pytest.approx(0.55)
    assert "rgba(16, 26, 46, 140)" in view.dash.styleSheet()        # cartes à 55 %


def test_unreadable_image_is_refused_and_changes_nothing(pulse, tmp_path):
    view, window, _vm = pulse
    fake = tmp_path / "pas_une_image.png"
    fake.write_bytes(b"ceci n'est pas un PNG")
    assert not view.set_wallpaper(str(fake))
    assert not view.has_wallpaper()
    assert not window._cfg["ui"].get("background_image")


def test_clearing_the_wallpaper_restores_the_default_background(pulse, picture, appdata):
    view, window, _vm = pulse
    view.set_wallpaper(str(picture))
    view.clear_wallpaper()
    assert not view.has_wallpaper()
    assert window._cfg["ui"]["background_image"] == ""
    assert not list(appdata.rglob("background.*"))                  # la copie est supprimée
    assert not view.grab().isNull()


def test_wallpaper_settings_follow_the_config(pulse, picture):
    view, _window, _vm = pulse
    page = view.settings
    assert not page.wallpaper_clear.isEnabled() and not page.darkness_slider.isEnabled()
    view.set_wallpaper(str(picture))
    assert page.wallpaper_clear.isEnabled() and page.darkness_slider.isEnabled()
    page.darkness_slider.setValue(70)                               # comme un déplacement du curseur
    assert view._darkness == pytest.approx(0.70)
    assert page.darkness_value.text() == "70 %"
    page.opacity_slider.setValue(60)
    assert view._opacity == pytest.approx(0.60)
    view.clear_wallpaper()
    assert not page.wallpaper_clear.isEnabled() and not page.darkness_slider.isEnabled()


def test_wallpaper_chosen_in_the_full_settings_reaches_the_screen(pulse, qapp, picture):
    from core import wallpaper

    view, window, _vm = pulse
    window._cfg["ui"]["background_image"] = wallpaper.install(picture)
    window.apply_appearance()                                       # ce que fait la fenêtre « Réglages »
    assert view.has_wallpaper()


# --------------------------------------------------------------------------- #
# Mise en page : matrice et mixeur
# --------------------------------------------------------------------------- #
def test_matrix_headers_and_cells_line_up(pulse, qapp):
    view, _window, _vm = pulse
    view.show_tab(pm.TAB_MATRIX)
    pump(qapp, 0.2)
    first = view.matrix.dots[0]
    for row in view.matrix.dots:
        assert [dot.mapTo(view.matrix, QPoint(0, 0)).x() for dot in row] == \
               [dot.mapTo(view.matrix, QPoint(0, 0)).x() for dot in first]
    assert len(first) == len(view.ctx.outputs)


def test_matrix_dot_still_sends_the_route(pulse, qapp):
    view, _window, vm = pulse
    view.show_tab(pm.TAB_MATRIX)
    pump(qapp, 0.1)
    before = strip_of(vm, 1).routes[2]
    view.matrix.dots[1][2].click()
    pump(qapp, 0.2)
    assert bool(strip_of(vm, 1).routes[2]) is (not bool(before))


def test_mixer_channels_share_the_width_and_the_height(pulse, qapp):
    view, window, _vm = pulse
    window.resize(1500, 900)
    view.show_tab(pm.TAB_MIX)
    pump(qapp, 0.3)
    widths = [channel.width() for channel in view.mixer.channels]
    heights = {channel.height() for channel in view.mixer.channels}
    assert max(widths) - min(widths) <= 1 and min(widths) > 104     # elles s'élargissent avec la fenêtre
    assert len(heights) == 1
    tops = {channel.controls.mute.mapTo(channel, QPoint(0, 0)).y() for channel in view.mixer.channels}
    assert len(tops) == 1                                           # Muet / Solo à la même hauteur partout
