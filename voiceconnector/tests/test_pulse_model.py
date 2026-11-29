"""Modèle de l'écran principal : gains, câbles, Patchbay, journal, presets, menus, effets (sans Qt)."""

import json
import math
from types import SimpleNamespace

import pytest

from core import pulse_model as pm
from core.mixer_model import MixerParams, StripParams

ROUTING = [{"label": "Monitor", "bus": "A1"}, {"label": "Mic Out", "bus": "B1"},
           {"label": "Discord", "bus": "B2"}, {"label": "Obs", "bus": "A2"}]


def params(*routes_per_strip, mute=()):
    strips = tuple(
        StripParams(0.0, i in mute, tuple(routes), tuple(0.0 for _ in routes))
        for i, routes in enumerate(routes_per_strip))
    return MixerParams(strips, 0.0)


# ---------------------------------------------------------------- onglets
def test_tabs_are_the_patchbay_effects_and_settings():
    assert pm.TAB_IDS == ("patch", "fx", "settings") and len(set(pm.TAB_IDS)) == 3
    assert [label for _tab, label in pm.TABS] == ["PATCHBAY", "EFFETS", "PARAMÈTRES"]
    assert pm.DEFAULT_TAB == pm.TAB_PATCH
    for tab in pm.TAB_IDS:
        assert pm.usable_tab(tab) == tab
    for gone in ("dash", "mix", "matrix", "console", "inconnu", None):    # anciens onglets d'une config déjà enregistrée
        assert pm.usable_tab(gone) == pm.DEFAULT_TAB


def test_main_tab_is_called_console_without_routing():
    assert pm.main_tab_label(True) == "PATCHBAY" and pm.main_tab_label(False) == "CONSOLE"
    assert pm.tab_label(pm.TAB_PATCH) == "PATCHBAY" and pm.tab_label(pm.TAB_PATCH, routing=False) == "CONSOLE"
    assert pm.tab_label(pm.TAB_SETTINGS, routing=False) == "PARAMÈTRES" and pm.tab_label("zzz") == "zzz"


# ---------------------------------------------------------------- gains et niveaux
def test_gain_slider_round_trip_and_clamp():
    assert pm.GAIN_SLIDER_RANGE == (-600, 120)
    for db in (-60.0, -12.5, -0.5, 0.0, 3.5, 12.0):
        assert pm.slider_to_gain(pm.gain_to_slider(db)) == db
    assert pm.gain_to_slider(99) == 120 and pm.gain_to_slider(-999) == -600
    assert pm.slider_to_gain(10_000) == 12.0


def test_pan_and_knob_sliders():
    assert pm.pan_to_slider(0.5) == 50 and pm.pan_to_slider(-0.5) == -50 and pm.pan_to_slider(7) == 50
    assert pm.slider_to_pan(-25) == -0.25 and pm.slider_to_pan(999) == 0.5
    assert pm.knob_to_slider(3.0) == 30 and pm.knob_to_slider(99) == 100 and pm.knob_to_slider(-1) == 0
    assert pm.slider_to_knob(15) == 1.5 and pm.slider_to_knob(-4) == 0.0


def test_meter_percent():
    assert pm.meter_percent(-60.0) == 0.0 and pm.meter_percent(-100.0) == 0.0
    assert pm.meter_percent(12.0) == 100.0 and pm.meter_percent(40.0) == 100.0
    assert pm.meter_percent(0.0) == pytest.approx(83.333, abs=0.01)
    assert pm.meter_percent(None) == 0.0 and pm.meter_percent(float("nan")) == 0.0
    assert pm.stereo_percent((-60.0, -24.0)) == pm.meter_percent(-24.0)
    assert pm.stereo_percent(()) == 0.0 and pm.stereo_percent(None) == 0.0
    assert pm.format_db(-3.04) == "-3.0 dB"


# ---------------------------------------------------------------- sorties et câbles
def test_outputs_from_routing():
    outputs = pm.outputs_from_routing(ROUTING)
    assert [o.bus for o in outputs] == ["A1", "B1", "B2", "A2"]
    assert [o.kind for o in outputs] == ["A", "B", "B", "A"]
    assert outputs[1].title == "Mic Out · B1" and [o.index for o in outputs] == [0, 1, 2, 3]
    assert pm.outputs_from_routing(None) == () and pm.outputs_from_routing([]) == ()
    odd = pm.outputs_from_routing(["x", {"bus": "b3"}, {"label": "Seul"}, {}])
    assert [o.label for o in odd] == ["b3", "Seul", "Sortie 4"] and odd[0].kind == "B"
    assert [o.index for o in odd] == [0, 1, 2]                   # numérotés sans trou
    assert pm.Output(0, "A1", "A1").title == "A1"


def test_loop_risk_only_virtual_input_to_bus_b():
    a1, b1 = pm.Output(0, "Monitor", "A1"), pm.Output(1, "Mic", "B1")
    assert pm.is_loop_risk(True, b1) and not pm.is_loop_risk(True, a1)
    assert not pm.is_loop_risk(False, b1)


def test_routes_and_stats():
    p = params((True, False, False, True), (False, True, False, False), (False,) * 4, mute=(1,))
    assert pm.routes_on(p, 4) == {(0, 0), (0, 3), (1, 1)}
    assert pm.routes_on(p, 2) == {(0, 0), (1, 1)}               # seules les sorties connues comptent
    assert pm.routes_on(None, 4) == set()
    s = pm.stats(p, 3, 4)
    assert (s.inputs, s.outputs, s.cables, s.cables_total, s.muted) == (3, 4, 3, 12, 1)
    assert pm.stats(None, 2, 4).muted == 0
    html = pm.stats_html(s)
    assert "CÂBLES <b>3/12</b>" in html and "ENTRÉES MUTÉES <b>1</b>" in html
    assert "SORTIES" not in pm.stats_html(s, routing=False) and "CÂBLES" not in pm.stats_html(s, routing=False)


# ---------------------------------------------------------------- Patchbay
def test_patch_geometry_positions():
    g = pm.PatchGeometry(6, 4)
    pitch = pm.PATCH_ROW_H
    assert g.height == pm.PATCH_HEAD_H + 6 * pitch
    first = pm.PATCH_HEAD_H + (pitch - pm.PATCH_ROW_GAP) / 2           # milieu de la première ligne de mixage
    assert g.in_y(0) == first and g.in_y(2) == first + 2 * pitch
    assert g.out_y(0) == first and g.out_y(3) == pytest.approx(g.in_y(5))   # les sorties couvrent la hauteur des entrées
    assert pm.PatchGeometry(3, 1).out_y(0) == pytest.approx(pm.PatchGeometry(3, 1).in_y(1))   # une seule : au milieu
    assert pm.PatchGeometry(0, 0).height == pm.PATCH_HEAD_H + pitch    # jamais de hauteur nulle
    assert g.in_port(1) == (g.left_x, g.in_y(1)) and g.out_port(0) == (g.right_x, g.out_y(0))
    assert g.left_x < g.right_x


def test_patch_rows_follow_the_mixing_rows():
    """Les lignes de mixage commencent à `head + i × pas` ; le port est pile au milieu de leur hauteur."""
    g = pm.PatchGeometry(4, 2)
    row_h = pm.PATCH_ROW_H - pm.PATCH_ROW_GAP
    for i in range(4):
        top = pm.PATCH_HEAD_H + i * pm.PATCH_ROW_H
        assert g.in_y(i) == pytest.approx(top + row_h / 2)


def test_patch_geometry_grows_with_the_width():
    narrow, wide = pm.PatchGeometry(3, 2), pm.PatchGeometry(3, 2, width=700)
    assert wide.right_x > narrow.right_x and wide.left_x == narrow.left_x


def test_cable_curve_ends_on_ports():
    g = pm.PatchGeometry(3, 2)
    curve = g.cable(1, 1)
    assert curve[0] == g.in_port(1) and curve[3] == g.out_port(1)
    assert pm.bezier_point(curve, 0.0) == pytest.approx(g.in_port(1))
    assert pm.bezier_point(curve, 1.0) == pytest.approx(g.out_port(1))
    mid = pm.bezier_point(g.cable(0, 0), 0.5)
    assert g.left_x < mid[0] < g.right_x


def test_patch_hit_tests():
    g = pm.PatchGeometry(3, 2)
    x, y = g.in_port(2)
    assert g.hit_in(x, y) == 2 and g.hit_in(x + 5, y - 5) == 2 and g.hit_in(x + 40, y) is None
    x, y = g.out_port(1)
    assert g.hit_out(x, y) == 1 and g.hit_out(x, y + 40) is None
    assert g.hit_in(*g.out_port(0)) is None
    cables = [(0, 0), (2, 1)]
    mx, my = pm.bezier_point(g.cable(2, 1), 0.5)
    assert g.hit_cable(mx, my + 2, cables) == (2, 1)
    assert g.hit_cable(mx, my + 30, cables) is None
    assert g.hit_cable(mx, my, [(9, 9), (0, 5)]) is None          # câbles hors grille ignorés
    assert g.hit_cable(mx, my, []) is None


def test_hit_cable_picks_nearest_when_two_cross():
    g = pm.PatchGeometry(2, 2)
    near = pm.bezier_point(g.cable(0, 0), 0.1)
    assert g.hit_cable(near[0], near[1], [(0, 0), (1, 1), (0, 1), (1, 0)]) == (0, 0)


# ---------------------------------------------------------------- journal
def make_log(limit=300):
    now = [0.0]
    log = pm.PulseLog(limit, clock=lambda: now[0], stamp=lambda: "12:00:00")
    return log, now


def test_log_orders_newest_first_and_caps():
    log, _ = make_log(limit=3)
    for n in range(5):
        log.add(f"m{n}")
    assert log.lines() == ["12:00:00  m4", "12:00:00  m3", "12:00:00  m2"] and len(log) == 3
    assert log.lines(1) == ["12:00:00  m4"] and log.lines(0) == []
    assert log.text(2) == "12:00:00  m4\n12:00:00  m3"


def test_log_merges_continuous_changes():
    log, now = make_log()
    log.add("Gain = -1", key="gain0")
    now[0] = 0.3
    log.add("Gain = -2", key="gain0")
    assert log.lines() == ["12:00:00  Gain = -2"]
    now[0] = 0.5
    log.add("Mute", key="mute0")
    log.add("Gain = -3", key="gain0")
    assert len(log) == 3                                          # clé différente entre-temps : pas de fusion
    now[0] = 5.0
    log.add("Gain = -4", key="gain0")
    assert len(log) == 4                                          # trop tard : nouvelle ligne
    log.add("sans clé")
    log.add("sans clé")
    assert len(log) == 6


def test_log_listeners_and_clear():
    log, _ = make_log()
    seen = []
    log.subscribe(lambda: seen.append(len(log)))
    log.add("a")
    log.add("b")
    log.clear()
    assert seen == [1, 2, 0] and log.lines() == []


def test_log_default_stamp_format():
    log = pm.PulseLog()
    line = log.add("x")
    assert line[2] == ":" and line[5] == ":" and line.endswith("  x")


# ---------------------------------------------------------------- presets
def test_preset_store_round_trip():
    cfg = {}
    store = pm.PresetStore(cfg)
    assert store.names() == []
    p = params((True, False), (False, True))
    assert store.save("  Stream   soir ", p) == "Stream soir"
    assert store.save("alpha", p) == "alpha"
    assert store.names() == ["alpha", "Stream soir"]              # tri sans casse
    state = store.get("alpha")
    assert state == p.to_state() and state["strips"][0]["routes"] == [True, False]
    json.dumps(cfg)                                               # la config reste enregistrable
    assert store.delete("alpha") and not store.delete("alpha") and store.get("alpha") is None


def test_preset_store_rejects_empty_and_truncates():
    store = pm.PresetStore({})
    with pytest.raises(ValueError):
        store.save("   ", params((True,)))
    with pytest.raises(ValueError):
        store.save(None, params((True,)))
    assert len(store.save("x" * 100, params((True,)))) == pm.PRESET_NAME_MAX


def test_preset_store_survives_damaged_config():
    cfg = {"pulse": "cassé"}
    store = pm.PresetStore(cfg)
    assert store.names() == []
    store.save("a", params((True,)))
    assert store.names() == ["a"]
    cfg2 = {"pulse": {"presets": {"ok": {"strips": []}, "mauvais": 3}}}
    assert pm.PresetStore(cfg2).names() == ["ok"] and pm.PresetStore(cfg2).get("mauvais") is None
    cfg3 = {"pulse": {"presets": []}}
    assert pm.PresetStore(cfg3).names() == []


# ---------------------------------------------------------------- menus
def test_clean_menu_removes_stray_separators_and_empty_headers():
    items = [pm.SEP, pm.header("A"), pm.SEP, pm.SEP, pm.item("x", "x"), None, pm.SEP, pm.header("vide"), pm.SEP,
             pm.header("seul")]
    cleaned = pm.clean_menu(items)
    assert [(i.kind, i.text) for i in cleaned] == [("item", "x")]
    assert pm.clean_menu([pm.header("A"), pm.item("x", "x"), pm.SEP, pm.header("B"), pm.item("y", "y")]) == [
        pm.header("A"), pm.item("x", "x"), pm.SEP, pm.header("B"), pm.item("y", "y")]
    assert pm.clean_menu([]) == [] and pm.clean_menu([pm.SEP, None]) == []


def test_strip_menu_contents():
    menu = pm.strip_menu("Microphone", True, False, [("Monitor", True), ("Mic Out", False)], pan=True)
    keys = [i.key for i in menu if i.kind == pm.ITEM]
    assert keys == ["mute", "solo", "gain:0", "gain:-6", "gain:-60", "pan:center",
                    "route:0", "route:1", "cut_all", "rename"]
    by_key = {i.key: i for i in menu if i.kind == pm.ITEM}
    assert by_key["mute"].checked and not by_key["solo"].checked
    assert by_key["route:0"].checked and not by_key["route:1"].checked and by_key["cut_all"].enabled
    assert menu[0].kind == pm.HEADER and menu[0].text == "Microphone"
    assert not any(s.kind == pm.SEPARATOR for s in (menu[0], menu[-1]))


def test_strip_menu_without_routing_or_pan():
    menu = pm.strip_menu("Canal", False, True, [], pan=False, routing=False)
    keys = [i.key for i in menu if i.kind == pm.ITEM]
    assert keys == ["mute", "solo", "gain:0", "gain:-6", "gain:-60", "rename"]
    quiet = pm.strip_menu("C", False, False, [("A", False)])
    assert {i.key: i for i in quiet if i.kind == pm.ITEM}["cut_all"].enabled is False


def test_output_and_cable_menus():
    out = pm.Output(1, "Mic Out", "B1")
    assert [i.key for i in pm.output_menu(out, 2) if i.kind == pm.ITEM] == ["cut_output"]
    assert pm.output_menu(out, 0)[1].enabled is False
    cable = pm.cable_menu("Micro", out)
    assert cable[0].text == "Micro → Mic Out · B1"
    assert [i.key for i in cable if i.kind == pm.ITEM] == ["cut", "cut_all"]


def test_parse_key():
    assert pm.parse_key("mute") == ("mute", None)
    assert pm.parse_key("gain:-6") == ("gain", -6.0)
    assert pm.parse_key("gain:-60") == ("gain", -60.0)
    assert pm.parse_key("route:2") == ("route", 2)
    assert pm.parse_key("route:x") == ("route", None)
    assert pm.parse_key("pan:center") == ("pan", None)
    for value, _text in pm.GAIN_PRESETS:                          # chaque clé de gain se relit exactement
        assert pm.parse_key(f"gain:{value:g}") == ("gain", value)


# ---------------------------------------------------------------- effets
def fx(name, enabled=True, open_=False, display=None):
    return SimpleNamespace(name=name, enabled=enabled, open=open_, display_name=display or name)


def test_fx_rows_and_tags():
    track = SimpleNamespace(name="Micro", fx_enabled=True,
                            fx=(fx("VST3: Pro-Q 3 (FabFilter)", display="Pro-Q 3"),
                                fx("ReaComp", enabled=False, open_=True)))
    rows = pm.fx_rows(track, latency=lambda i: [0.0, 2.5][i])
    assert [r.name for r in rows] == ["Pro-Q 3", "ReaComp"]
    assert rows[0].tags == () and rows[1].tags == ("BYPASS", "OUVERT", "+2.5 ms")
    assert rows[1].text == " 2  ReaComp  [BYPASS]  [OUVERT]  [+2.5 ms]"
    assert pm.fx_rows(None) == [] and pm.fx_rows(SimpleNamespace()) == []
    assert [r.latency_ms for r in pm.fx_rows(track)] == [None, None]


def test_fx_filter_and_totals():
    row = pm.FxRow(0, "Pro-Q 3", True, False)
    assert pm.fx_matches("", "Micro", row) and pm.fx_matches("  ", "Micro", row)
    assert pm.fx_matches("pro-q", "Micro", row) and pm.fx_matches("MIC", "Micro", row)
    assert not pm.fx_matches("limiter", "Micro", row)
    tracks = [SimpleNamespace(fx=(fx("a"), fx("b"))), None, SimpleNamespace(fx=()), SimpleNamespace(fx=(fx("c"),))]
    assert pm.fx_totals(tracks) == (3, 2) and pm.fx_totals([]) == (0, 0)


def test_fx_signature_changes_only_with_effects():
    t1 = SimpleNamespace(name="M", fx_enabled=True, fx=(fx("a"),))
    t2 = SimpleNamespace(name="M", fx_enabled=True, fx=(fx("a"),))
    t3 = SimpleNamespace(name="M", fx_enabled=True, fx=(fx("a", enabled=False),))
    assert pm.fx_signature([t1, None]) == pm.fx_signature([t2, None])
    assert pm.fx_signature([t1]) != pm.fx_signature([t3])
    assert pm.fx_signature([None]) != pm.fx_signature([t1])
    hash(pm.fx_signature([t1, None]))                              # comparable et hachable


def test_no_nan_in_geometry_with_degenerate_sizes():
    for inputs in range(0, 3):
        for outputs in range(0, 3):
            g = pm.PatchGeometry(inputs, outputs)
            assert math.isfinite(g.height) and all(math.isfinite(g.out_y(j)) for j in range(outputs))


# ---------------------------------------------------------------- chiffres compacts
def test_compact_stats_are_short_and_pluralised():
    one = pm.Stats(inputs=1, outputs=1, cables=1, cables_total=1, muted=0)
    html = pm.stats_compact_html(one)
    assert "<b>1</b> entrée" in html and "entrées" not in html and "sorties" not in html
    many = pm.Stats(inputs=6, outputs=4, cables=9, cables_total=24, muted=2)
    html = pm.stats_compact_html(many)
    assert "<b>6</b> entrées" in html and "<b>4</b> sorties" in html
    assert "<b>9/24</b> câbles" in html and "<b>2</b> muettes" in html


def test_compact_stats_hide_muted_when_none_and_routing_when_absent():
    s = pm.Stats(inputs=3, outputs=0, cables=0, cables_total=0, muted=0)
    html = pm.stats_compact_html(s, routing=False)
    assert "muette" not in html and "câble" not in html and "sortie" not in html
    assert "<b>3</b> entrées" in html
    assert "muette" in pm.stats_compact_html(pm.Stats(3, 0, 0, 0, 1), routing=False)


# ---------------------------------------------------------------- accents et recherche des paramètres
def test_accents_are_valid_and_unique():
    keys = [accent.key for accent in pm.ACCENTS]
    assert len(set(keys)) == len(keys) >= 4 and pm.DEFAULT_ACCENT in keys
    for accent in pm.ACCENTS:
        for colour in (accent.blue, accent.soft, accent.teal):
            assert len(colour) == 7 and colour.startswith("#") and int(colour[1:], 16) >= 0
        assert accent.name


def test_accent_lookup_falls_back_to_the_default():
    assert pm.accent_by_key("violet").key == "violet"
    for bad in ("inconnu", "", None, 3, ["x"]):
        assert pm.accent_by_key(bad).key == pm.DEFAULT_ACCENT


def test_setting_search_ignores_case_and_accents_and_needs_every_word():
    assert pm.setting_matches("", "n'importe quoi") and pm.setting_matches(None, "x")
    assert pm.setting_matches("TAMPON", "Tampon audio")
    assert pm.setting_matches("reduire", "Réduire dans la zone de notification")
    assert pm.setting_matches("zone notif", "Réduire dans la zone de notification")
    assert not pm.setting_matches("zone latence", "Réduire dans la zone de notification")
    assert pm.setting_matches("latence", "Tampon audio", "buffer latence")       # n'importe lequel des textes
    assert not pm.setting_matches("tampon", "Fond d'écran")
