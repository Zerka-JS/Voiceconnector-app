"""
Modèle de l'écran principal de VoiceConnector (données pures, aucun Qt).

L'écran principal (onglets Patchbay, Effets, Paramètres, barre d'état, journal,
presets, menus contextuels) passe par les moteurs de
VoiceConnector (Voicemeeter, mode autonome, REAPER, FL Studio, Equalizer APO). Tout ce qui se calcule
sans fenêtre est ici, pour être testé sans Qt :

- les onglets, la correspondance gain ↔ curseur, niveau ↔ hauteur de VU-mètre ;
- les sorties (les « sorties » du Patchbay sont les envois Monitor / Mic Out / Discord / Obs) ;
- la géométrie du Patchbay : positions des ports, courbes des câbles, détection des clics ;
- le journal (les dernières actions, avec fusion des réglages continus) ;
- les presets (état complet de la console, mémorisé dans la config) ;
- les menus contextuels (description des entrées, sans widget) ;
- les lignes d'effets et leur filtre.
"""

from __future__ import annotations

import math
import time
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Sequence

from core.mixer_model import GAIN_MAX_DB, GAIN_MIN_DB, MixerParams, clamp_gain

# --------------------------------------------------------------------------- #
# Onglets
# --------------------------------------------------------------------------- #
TAB_PATCH, TAB_FX, TAB_SETTINGS = "patch", "fx", "settings"
# L'écran principal (Patchbay) réunit l'ancien tableau de bord, le mixeur et la matrice : les câbles,
# le mixage de chaque entrée, les effets et le journal tiennent sur une seule page.
TABS: tuple[tuple[str, str], ...] = (
    (TAB_PATCH, "PATCHBAY"), (TAB_FX, "EFFETS"), (TAB_SETTINGS, "PARAMÈTRES"))
TAB_IDS = tuple(tab for tab, _ in TABS)
DEFAULT_TAB = TAB_PATCH


def main_tab_label(routing: bool) -> str:
    """Nom de l'onglet principal : « PATCHBAY » quand il y a des câbles à tirer, « CONSOLE » sinon
    (mode autonome : des entrées à mixer, pas de sorties)."""
    return "PATCHBAY" if routing else "CONSOLE"


def tab_label(tab: str, routing: bool = True) -> str:
    if tab == TAB_PATCH:
        return main_tab_label(routing)
    return dict(TABS).get(tab, tab)


def usable_tab(tab: str | None) -> str:
    """L'onglet demandé, ou l'écran principal s'il n'existe pas (ou plus : anciens onglets « dash »,
    « mix » et « matrix » d'une config déjà enregistrée)."""
    return str(tab) if tab in TAB_IDS else DEFAULT_TAB


# --------------------------------------------------------------------------- #
# Niveaux et gains
# --------------------------------------------------------------------------- #
GAIN_SLIDER_SCALE = 10                       # curseur entier : dixièmes de dB
GAIN_SLIDER_RANGE = (int(GAIN_MIN_DB * GAIN_SLIDER_SCALE), int(GAIN_MAX_DB * GAIN_SLIDER_SCALE))
GAIN_SLIDER_STEP = 5                         # 0,5 dB
PAN_SLIDER_SCALE = 100                       # panoramique −0,5 … +0,5 en centièmes
PAN_SLIDER_RANGE = (-50, 50)
KNOB_SLIDER_SCALE = 10                       # compresseur / gate 0 … 10 en dixièmes
KNOB_SLIDER_RANGE = (0, 100)
METER_FLOOR_DB = -60.0
METER_SPAN_DB = 72.0                         # de −60 dB (vide) à +12 dB (plein), comme Pulse


def gain_to_slider(db: float) -> int:
    return int(round(clamp_gain(db) * GAIN_SLIDER_SCALE))


def slider_to_gain(value: int) -> float:
    return clamp_gain(value / GAIN_SLIDER_SCALE)


def pan_to_slider(x: float) -> int:
    return max(PAN_SLIDER_RANGE[0], min(PAN_SLIDER_RANGE[1], int(round(float(x) * PAN_SLIDER_SCALE))))


def slider_to_pan(value: int) -> float:
    return round(max(PAN_SLIDER_RANGE[0], min(PAN_SLIDER_RANGE[1], int(value))) / PAN_SLIDER_SCALE, 3)


def knob_to_slider(value: float) -> int:
    return max(KNOB_SLIDER_RANGE[0], min(KNOB_SLIDER_RANGE[1], int(round(float(value) * KNOB_SLIDER_SCALE))))


def slider_to_knob(value: int) -> float:
    return round(max(KNOB_SLIDER_RANGE[0], min(KNOB_SLIDER_RANGE[1], int(value))) / KNOB_SLIDER_SCALE, 1)


def meter_percent(db: float | None) -> float:
    """Remplissage (0 … 100) d'un VU-mètre pour un niveau en dB."""
    if db is None or math.isnan(db):
        return 0.0
    return max(0.0, min(100.0, (db - METER_FLOOR_DB) / METER_SPAN_DB * 100.0))


def stereo_percent(levels: Sequence[float] | None) -> float:
    """VU-mètre unique d'une paire (gauche, droite) : le plus fort des deux."""
    if not levels:
        return 0.0
    return max(meter_percent(level) for level in levels)


def format_db(db: float) -> str:
    return f"{float(db):.1f} dB"


# --------------------------------------------------------------------------- #
# Sorties (envois) et câbles
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Output:
    index: int
    label: str          # « Monitor », « Mic Out »…
    bus: str            # « A1 », « B1 »…

    @property
    def kind(self) -> str:
        """Famille du bus : A (matériel) ou B (virtuel) ; elle donne le style du câble."""
        return self.bus[:1].upper() if self.bus else "A"

    @property
    def title(self) -> str:
        return f"{self.label} · {self.bus}" if self.bus and self.bus != self.label else self.label


def outputs_from_routing(routing: Iterable[Mapping[str, Any]] | None) -> tuple[Output, ...]:
    """Les sorties du Patchbay d'après `voicemeeter.routing` (une par bouton d'envoi de la console)."""
    result = []
    for index, route in enumerate(routing or ()):
        if not isinstance(route, Mapping):
            continue
        bus = str(route.get("bus", "") or "").strip()
        label = str(route.get("label", "") or "").strip() or bus or f"Sortie {index + 1}"
        result.append(Output(len(result), label, bus))
    return tuple(result)


def is_loop_risk(virtual: bool, output: Output) -> bool:
    """Entrée virtuelle vers un bus B : boucle possible si le moteur d'effets le renvoie vers une entrée."""
    return bool(virtual) and output.kind == "B"


def routes_on(params: MixerParams | None, outputs: int) -> set[tuple[int, int]]:
    """Câbles posés : (entrée, sortie)."""
    result: set[tuple[int, int]] = set()
    if params is None:
        return result
    for i, strip in enumerate(params.strips):
        for j, enabled in enumerate(strip.routes[:outputs]):
            if enabled:
                result.add((i, j))
    return result


@dataclass(frozen=True)
class Stats:
    inputs: int
    outputs: int
    cables: int
    cables_total: int
    muted: int


def stats(params: MixerParams | None, inputs: int, outputs: int) -> Stats:
    cables = len(routes_on(params, outputs))
    muted = sum(1 for strip in params.strips if strip.mute) if params is not None else 0
    return Stats(inputs, outputs, cables, inputs * outputs, muted)


def stats_html(s: Stats, routing: bool = True) -> str:
    """Barre d'état : « ENTRÉES 6 · SORTIES 4 · CÂBLES 5/24 · ENTRÉES MUTÉES 1 »."""
    parts = [f"ENTRÉES <b>{s.inputs}</b>"]
    if routing:
        parts += [f"SORTIES <b>{s.outputs}</b>", f"CÂBLES <b>{s.cables}/{s.cables_total}</b>"]
    parts.append(f"ENTRÉES MUTÉES <b>{s.muted}</b>")
    return " &nbsp;·&nbsp; ".join(parts)


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    return singular if count in (0, 1) else (plural or singular + "s")


def stats_compact_html(s: Stats, routing: bool = True) -> str:
    """Les mêmes chiffres en plus court, pour la ligne des onglets : « 6 entrées · 4 sorties · 9/24 câbles ·
    1 muette » (les muettes n'apparaissent que s'il y en a)."""
    parts = [f"<b>{s.inputs}</b> {_plural(s.inputs, 'entrée')}"]
    if routing:
        parts += [f"<b>{s.outputs}</b> {_plural(s.outputs, 'sortie')}",
                  f"<b>{s.cables}/{s.cables_total}</b> {_plural(s.cables, 'câble')}"]
    if s.muted:
        parts.append(f"<b>{s.muted}</b> {_plural(s.muted, 'muette')}")
    return " &nbsp;·&nbsp; ".join(parts)


# --------------------------------------------------------------------------- #
# Patchbay : géométrie
# --------------------------------------------------------------------------- #
# Le patchbay se dessine à droite des lignes de mixage : chaque port d'entrée est à la hauteur de la ligne
# de son entrée (pas vertical `PATCH_ROW_H`, dont `PATCH_ROW_GAP` d'espace entre deux lignes), et les sorties
# se répartissent sur la même hauteur. La largeur suit la fenêtre : les câbles s'allongent avec elle.
PATCH_ROW_H = 72                               # pas vertical d'une entrée (ligne de mixage + espace)
PATCH_ROW_GAP = 8
PATCH_HEAD_H = 28                              # bandeau des titres « ENTRÉES » / « SORTIES »
PATCH_PORT_R = 7
PATCH_PORT_PAD = 18                            # du bord gauche au centre d'un port d'entrée
PATCH_LABEL_W = 170                            # place des noms de sortie, à droite des ports
PATCH_MIN_WIDTH = 340
PATCH_OUT_GAP = 32                             # écart minimal entre deux ports de sortie
PATCH_CABLE_TOLERANCE = 6.0
PATCH_CABLE_MIN_BEND = 30.0                    # écart horizontal minimal des points de contrôle
CABLE_SAMPLES = 48

Point = tuple[float, float]


@dataclass(frozen=True)
class PatchGeometry:
    inputs: int
    outputs: int
    width: float = PATCH_MIN_WIDTH
    row_h: float = PATCH_ROW_H
    row_gap: float = PATCH_ROW_GAP
    head: float = PATCH_HEAD_H
    label_w: float = PATCH_LABEL_W

    @property
    def left_x(self) -> float:
        return float(PATCH_PORT_PAD)

    @property
    def right_x(self) -> float:
        """Abscisse des ports de sortie (les noms des sorties sont à leur droite)."""
        return max(float(self.width) - self.label_w, self.left_x + 60.0)

    def in_y(self, i: int) -> float:
        """Milieu de la ligne de l'entrée `i`."""
        return self.head + i * self.row_h + (self.row_h - self.row_gap) / 2.0

    def _outputs_span(self) -> tuple[float, float]:
        """Haut et bas de la zone des sorties : celle des entrées, élargie autour de son milieu quand les
        sorties y seraient trop serrées (une seule entrée, plusieurs sorties) et jamais sous le bandeau."""
        first, last = self.in_y(0), self.in_y(max(self.inputs, 1) - 1)
        need = max(self.outputs - 1, 0) * PATCH_OUT_GAP
        if last - first >= need:
            return first, last
        middle = (first + last) / 2.0
        top, bottom = middle - need / 2.0, middle + need / 2.0
        floor = self.head + PATCH_PORT_R + 6.0
        if top < floor:
            top, bottom = floor, floor + need
        return top, bottom

    def out_y(self, j: int) -> float:
        top, bottom = self._outputs_span()
        if self.outputs < 2:
            return (top + bottom) / 2.0
        return top + j * (bottom - top) / (self.outputs - 1)

    @property
    def height(self) -> int:
        """Hauteur du patchbay : celle des lignes d'entrée, ou plus si les sorties dépassent (jamais nulle)."""
        bottom = self.head + max(self.inputs, 1) * self.row_h
        if self.outputs:
            bottom = max(bottom, self.out_y(self.outputs - 1) + PATCH_PORT_R + 10.0)
        return int(math.ceil(bottom))

    def in_port(self, i: int) -> Point:
        return (self.left_x, self.in_y(i))

    def out_port(self, j: int) -> Point:
        return (self.right_x, self.out_y(j))

    def cable(self, i: int, j: int) -> tuple[Point, Point, Point, Point]:
        """Courbe de Bézier cubique d'un câble : départ, deux points de contrôle, arrivée."""
        (x0, y0), (x1, y1) = self.in_port(i), self.out_port(j)
        bend = max(PATCH_CABLE_MIN_BEND, (x1 - x0) / 2.0)
        return (x0, y0), (x0 + bend, y0), (x1 - bend, y1), (x1, y1)

    def hit_in(self, x: float, y: float, radius: float = PATCH_PORT_R + 4) -> int | None:
        for i in range(self.inputs):
            px, py = self.in_port(i)
            if math.hypot(x - px, y - py) <= radius:
                return i
        return None

    def hit_out(self, x: float, y: float, radius: float = PATCH_PORT_R + 4) -> int | None:
        for j in range(self.outputs):
            px, py = self.out_port(j)
            if math.hypot(x - px, y - py) <= radius:
                return j
        return None

    def hit_cable(self, x: float, y: float, cables: Iterable[tuple[int, int]],
                  tolerance: float = PATCH_CABLE_TOLERANCE) -> tuple[int, int] | None:
        """Le câble le plus proche du point (à `tolerance` pixels près), ou None."""
        best: tuple[int, int] | None = None
        best_distance = tolerance
        for i, j in cables:
            if not (0 <= i < self.inputs and 0 <= j < self.outputs):
                continue
            distance = cable_distance(self.cable(i, j), x, y)
            if distance <= best_distance:
                best, best_distance = (i, j), distance
        return best


def bezier_point(curve: tuple[Point, Point, Point, Point], t: float) -> Point:
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = curve
    u = 1.0 - t
    a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
    return a * x0 + b * x1 + c * x2 + d * x3, a * y0 + b * y1 + c * y2 + d * y3


def cable_distance(curve: tuple[Point, Point, Point, Point], x: float, y: float) -> float:
    """Distance du point à la courbe (échantillonnée)."""
    return min(math.hypot(x - px, y - py)
               for px, py in (bezier_point(curve, k / CABLE_SAMPLES) for k in range(CABLE_SAMPLES + 1)))


# --------------------------------------------------------------------------- #
# Journal
# --------------------------------------------------------------------------- #
LOG_LIMIT = 300
LOG_MERGE_S = 0.6        # un réglage continu (fader glissé) ne remplit pas le journal


class PulseLog:
    """Les dernières actions, la plus récente d'abord. Deux messages de même `key` rapprochés
    n'en font qu'un (le dernier valeur gagne)."""

    def __init__(self, limit: int = LOG_LIMIT, clock: Callable[[], float] = time.monotonic,
                 stamp: Callable[[], str] | None = None) -> None:
        self._limit = max(1, int(limit))
        self._clock = clock
        self._stamp = stamp or (lambda: time.strftime("%H:%M:%S"))
        self._entries: list[tuple[str, str | None, float]] = []     # (ligne, clé, instant)
        self._listeners: list[Callable[[], None]] = []

    def subscribe(self, listener: Callable[[], None]) -> None:
        self._listeners.append(listener)

    def add(self, message: str, key: str | None = None) -> str:
        now = self._clock()
        line = f"{self._stamp()}  {message}"
        if (key is not None and self._entries and self._entries[0][1] == key
                and now - self._entries[0][2] <= LOG_MERGE_S):
            self._entries[0] = (line, key, now)
        else:
            self._entries.insert(0, (line, key, now))
            del self._entries[self._limit:]
        for listener in list(self._listeners):
            listener()
        return line

    def lines(self, count: int | None = None) -> list[str]:
        lines = [line for line, _, _ in self._entries]
        return lines if count is None else lines[:max(0, count)]

    def text(self, count: int | None = None) -> str:
        return "\n".join(self.lines(count))

    def clear(self) -> None:
        self._entries.clear()
        for listener in list(self._listeners):
            listener()

    def __len__(self) -> int:
        return len(self._entries)


# --------------------------------------------------------------------------- #
# Presets
# --------------------------------------------------------------------------- #
PRESET_NAME_MAX = 40


def clean_preset_name(raw: str | None) -> str:
    return " ".join(str(raw or "").split())[:PRESET_NAME_MAX]


class PresetStore:
    """Presets de la console : l'état complet (gains, muets, routes, envois, Intellipan,
    compresseur / gate, casque) sous `pulse.presets` dans la config, au même format que `state`."""

    def __init__(self, cfg: dict) -> None:
        self._cfg = cfg

    def _store(self) -> dict[str, Any]:
        section = self._cfg.get("pulse")
        if not isinstance(section, dict):
            section = self._cfg["pulse"] = {}
        presets = section.get("presets")
        if not isinstance(presets, dict):
            presets = section["presets"] = {}
        return presets

    def names(self) -> list[str]:
        return sorted((str(name) for name, state in self._store().items() if isinstance(state, dict)),
                      key=str.casefold)

    def save(self, name: str, params: MixerParams) -> str:
        clean = clean_preset_name(name)
        if not clean:
            raise ValueError("nom de preset vide")
        self._store()[clean] = params.to_state()
        return clean

    def get(self, name: str) -> dict[str, Any] | None:
        state = self._store().get(name)
        return state if isinstance(state, dict) else None

    def delete(self, name: str) -> bool:
        return self._store().pop(name, None) is not None


# --------------------------------------------------------------------------- #
# Menus contextuels (description pure)
# --------------------------------------------------------------------------- #
ITEM, HEADER, SEPARATOR = "item", "header", "separator"


@dataclass(frozen=True)
class MenuItem:
    kind: str = ITEM
    text: str = ""
    key: str = ""
    checked: bool = False
    enabled: bool = True


SEP = MenuItem(SEPARATOR)


def header(text: str) -> MenuItem:
    return MenuItem(HEADER, text)


def item(text: str, key: str, checked: bool = False, enabled: bool = True) -> MenuItem:
    return MenuItem(ITEM, text, key, checked, enabled)


def clean_menu(items: Iterable[MenuItem | None]) -> list[MenuItem]:
    """Retire les séparateurs en double, en tête ou en queue, et les titres sans rien dessous."""
    current = [entry for entry in items if entry is not None]
    while True:                    # retirer un titre vide peut laisser deux séparateurs : on recommence
        out: list[MenuItem] = []
        for entry in current:
            if entry.kind == SEPARATOR and (not out or out[-1].kind == SEPARATOR):
                continue
            out.append(entry)
        while out and out[-1].kind == SEPARATOR:
            out.pop()
        final = [entry for position, entry in enumerate(out)
                 if not (entry.kind == HEADER
                         and (position == len(out) - 1 or out[position + 1].kind == SEPARATOR))]
        if final == current:
            return final
        current = final


GAIN_PRESETS = ((0.0, "Gain → 0 dB"), (-6.0, "Gain → −6 dB"), (GAIN_MIN_DB, "Gain → −60 dB (silence)"))


def strip_menu(name: str, mute: bool, solo: bool, routes: Sequence[tuple[str, bool]], *,
               pan: bool = False, rename: bool = True, routing: bool = True) -> list[MenuItem]:
    """Menu d'une entrée : muet, solo, gain, panoramique, routage vers chaque sortie."""
    items: list[MenuItem | None] = [
        header(name),
        item("Muet", "mute", checked=mute),
        item("Solo", "solo", checked=solo),
        SEP,
    ]
    items += [item(text, f"gain:{value:g}") for value, text in GAIN_PRESETS]
    if pan:
        items.append(item("Pan → centre", "pan:center"))
    if routing and routes:
        items += [SEP, header("ROUTAGE")]
        items += [item(f"→ {label}", f"route:{j}", checked=on) for j, (label, on) in enumerate(routes)]
        items.append(item("Couper tous les câbles", "cut_all", enabled=any(on for _, on in routes)))
    if rename:
        items += [SEP, item("Renommer…", "rename")]
    return clean_menu(items)


def output_menu(output: Output, cables: int) -> list[MenuItem]:
    return clean_menu([
        header(f"Sortie {output.title}"),
        item("Couper tous les câbles vers cette sortie", "cut_output", enabled=cables > 0),
    ])


def cable_menu(strip_name: str, output: Output) -> list[MenuItem]:
    return clean_menu([
        header(f"{strip_name} → {output.title}"),
        item("Couper ce câble", "cut"),
        item(f"Couper tous les câbles de {strip_name}", "cut_all"),
    ])


def parse_key(key: str) -> tuple[str, float | int | None]:
    """« gain:-6 » → ("gain", -6.0) ; « route:2 » → ("route", 2) ; « mute » → ("mute", None)."""
    name, _, arg = key.partition(":")
    if not arg:
        return name, None
    try:
        return name, (int(arg) if name == "route" else float(arg))
    except ValueError:
        return name, None


# --------------------------------------------------------------------------- #
# Effets
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class FxRow:
    index: int
    name: str
    enabled: bool
    open: bool
    latency_ms: float | None = None

    @property
    def tags(self) -> tuple[str, ...]:
        tags = []
        if not self.enabled:
            tags.append("BYPASS")
        if self.open:
            tags.append("OUVERT")
        if self.latency_ms is not None and self.latency_ms >= 0.05:
            tags.append(f"+{self.latency_ms:.1f} ms")
        return tuple(tags)

    @property
    def text(self) -> str:
        suffix = "".join(f"  [{tag}]" for tag in self.tags)
        return f"{self.index + 1:>2}  {self.name}{suffix}"


def fx_rows(track: Any, latency: Callable[[int], float | None] | None = None) -> list[FxRow]:
    """Lignes d'effets d'une piste (objet qui a `.fx` : nom d'affichage, état, fenêtre ouverte)."""
    if track is None:
        return []
    rows = []
    for index, effect in enumerate(getattr(track, "fx", ()) or ()):
        name = getattr(effect, "display_name", None) or getattr(effect, "name", "") or "?"
        rows.append(FxRow(index, str(name), bool(getattr(effect, "enabled", True)),
                          bool(getattr(effect, "open", False)),
                          latency(index) if latency is not None else None))
    return rows


def fx_matches(query: str, strip_name: str, row: FxRow) -> bool:
    q = (query or "").strip().casefold()
    return not q or q in row.name.casefold() or q in strip_name.casefold()


def fx_totals(tracks: Sequence[Any]) -> tuple[int, int]:
    """(plugins, pistes avec des plugins)."""
    counts = [len(getattr(track, "fx", ()) or ()) for track in tracks if track is not None]
    return sum(counts), sum(1 for count in counts if count)


def fx_signature(tracks: Sequence[Any]) -> tuple:
    """Empreinte des effets : l'interface ne refait ses lignes que si elle change."""
    return tuple(
        None if track is None else (
            getattr(track, "name", ""), bool(getattr(track, "fx_enabled", True)),
            tuple((getattr(e, "name", ""), bool(getattr(e, "enabled", True)), bool(getattr(e, "open", False)))
                  for e in (getattr(track, "fx", ()) or ())))
        for track in tracks)


# --------------------------------------------------------------------------- #
# Paramètres : couleur d'accent et recherche
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Accent:
    """Une couleur d'accent de l'écran principal : le dégradé des onglets et des boutons actifs va de
    `blue` à `teal` ; `soft` colore les câbles du bus B et le nom de l'application."""

    key: str
    name: str
    blue: str
    soft: str
    teal: str


ACCENTS: tuple[Accent, ...] = (
    Accent("ocean", "Océan", "#1f7fb5", "#4aa3dc", "#2fc4d0"),        # les couleurs du logo
    Accent("violet", "Violet", "#6a4fd8", "#9d8cf2", "#b062e8"),
    Accent("emerald", "Émeraude", "#17805a", "#42bf8b", "#52c97a"),
    Accent("sunset", "Coucher de soleil", "#c8431f", "#ee7a4a", "#e0822a"),
    Accent("rose", "Rose", "#b02a73", "#e0609f", "#d4509a"),
)
DEFAULT_ACCENT = ACCENTS[0].key


def accent_by_key(key: Any) -> Accent:
    """L'accent de ce nom, ou celui d'origine (clé absente, inconnue ou abîmée dans la config)."""
    for accent in ACCENTS:
        if accent.key == key:
            return accent
    return ACCENTS[0]


def _plain(text: Any) -> str:
    """Texte sans accents ni majuscules (« Écran » → « ecran ») pour comparer."""
    decomposed = unicodedata.normalize("NFD", str(text or ""))
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()


def setting_matches(query: str | None, *texts: Any) -> bool:
    """Vrai si chaque mot de la recherche figure dans l'un des textes, sans tenir compte des accents ni
    de la casse. Une recherche vide correspond à tout."""
    words = _plain(query).split()
    if not words:
        return True
    haystack = " ".join(_plain(text) for text in texts)
    return all(word in haystack for word in words)
