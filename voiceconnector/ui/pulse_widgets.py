"""
Éléments graphiques de l'écran principal : VU-mètre dégradé, curseur à réinitialisation, voyant,
boutons à bascule, menu contextuel et Patchbay (câbles qu'on tire d'une entrée vers une sortie).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QMenu, QPushButton, QSlider, QWidget

from core import pulse_model as pm
from ui import pulse_style as style


# --------------------------------------------------------------------------- #
# Petits éléments
# --------------------------------------------------------------------------- #
class MeterBar(QWidget):
    """VU-mètre : piste arrondie, remplissage dégradé bleu → turquoise → ambre → rouge (0 … 100 %)."""

    def __init__(self, vertical: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vertical = vertical
        self._percent = 0.0
        if vertical:
            self.setFixedWidth(10)
            self.setMinimumHeight(40)
        else:
            self.setFixedHeight(6)
            self.setMinimumWidth(40)

    def percent(self) -> float:
        return self._percent

    def set_percent(self, percent: float) -> None:
        percent = max(0.0, min(100.0, float(percent)))
        if round(percent, 1) == round(self._percent, 1):
            return
        self._percent = percent
        self.update()

    def _fill_brush(self, width: int, height: int) -> QBrush:
        if self._vertical:
            gradient = QLinearGradient(0.0, float(height), 0.0, 0.0)
        else:
            gradient = QLinearGradient(0.0, 0.0, float(width), 0.0)
        for position, color in ((0.0, style.BLUE), (0.55, style.TEAL), (0.80, style.GREEN),
                                (0.90, style.AMBER), (1.0, style.RED)):
            gradient.setColorAt(position, QColor(color))
        return QBrush(gradient)

    def paintEvent(self, _event) -> None:  # noqa: N802 (API Qt)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        rect = QRectF(0.5, 0.5, width - 1.0, height - 1.0)
        radius = min(3.0, rect.width() / 2.0, rect.height() / 2.0)
        track = QPainterPath()
        track.addRoundedRect(rect, radius, radius)
        painter.fillPath(track, QColor(style.TRACK))
        if self._percent > 0.0:
            painter.save()
            painter.setClipPath(track)
            if self._vertical:
                filled = (height - 2) * self._percent / 100.0
                painter.fillRect(QRectF(1.0, height - 1.0 - filled, width - 2.0, filled),
                                 self._fill_brush(width, height))
            else:
                filled = (width - 2) * self._percent / 100.0
                painter.fillRect(QRectF(1.0, 1.0, filled, height - 2.0), self._fill_brush(width, height))
            painter.restore()
        painter.setPen(QPen(QColor(style.LINE), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, radius, radius)
        painter.end()


class Led(QWidget):
    """Voyant rond : vert avec un halo quand tout répond, rouge sinon."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(14, 14)
        self._on = False

    def is_on(self) -> bool:
        return self._on

    def set_on(self, on: bool) -> None:
        if bool(on) != self._on:
            self._on = bool(on)
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(style.GREEN if self._on else style.RED)
        halo = QColor(color)
        halo.setAlpha(70)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QPointF(7.0, 7.0), 6.5, 6.5)
        painter.setBrush(color)
        painter.drawEllipse(QPointF(7.0, 7.0), 4.0, 4.0)
        painter.end()


class ResetSlider(QSlider):
    """Curseur dont le double-clic revient à une valeur de repos (0 dB, centre…).

    `set_quiet` range la valeur venue du moteur sans signal, et sans toucher au curseur
    pendant que l'utilisateur le tient."""

    def __init__(self, orientation: Qt.Orientation, reset_value: int = 0,
                 parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self._reset = int(reset_value)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.setValue(self._reset)
        event.accept()

    def set_quiet(self, value: int) -> None:
        if self.isSliderDown() or self.value() == value:
            return
        self.blockSignals(True)
        self.setValue(value)
        self.blockSignals(False)


def toggle_button(text: str, kind: str = "tiny", tip: str = "", bus: str = "", role: str = "") -> QPushButton:
    """Bouton à bascule (coloré quand il est actif : rouge pour Muet, ambre pour Solo, turquoise sinon).
    Seul `clicked` signale un clic de l'utilisateur : `setChecked` venant du moteur n'émet rien,
    donc aucune boucle."""
    button = QPushButton(text)
    button.setCheckable(True)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setProperty("kind", kind)
    if bus:
        button.setProperty("bus", bus)
    if role:
        button.setProperty("role", role)
    if tip:
        button.setToolTip(tip)
    return button


def set_checked(button: QPushButton, on: bool) -> None:
    if button.isChecked() != bool(on):
        button.setChecked(bool(on))


def elide(text: str, width: int, pixel_size: int = 12, bold: bool = False) -> str:
    return QFontMetrics(style.ui_font(pixel_size, bold)).elidedText(
        text, Qt.TextElideMode.ElideRight, max(8, int(width)))


# --------------------------------------------------------------------------- #
# Menu contextuel
# --------------------------------------------------------------------------- #
def run_menu(parent: QWidget, items: list[pm.MenuItem], global_pos) -> str | None:
    """Affiche le menu et renvoie la clé choisie (None : rien choisi). Les tests remplacent cette
    fonction : un menu qui s'ouvre bloquerait la boucle."""
    items = pm.clean_menu(items)
    if not items:
        return None
    menu = QMenu(parent)
    menu.setStyleSheet(style.STYLESHEET)
    for entry in items:
        if entry.kind == pm.SEPARATOR:
            menu.addSeparator()
        elif entry.kind == pm.HEADER:
            menu.addAction(entry.text).setEnabled(False)
        else:
            action = menu.addAction(("✓  " if entry.checked else "    ") + entry.text)
            action.setData(entry.key)
            action.setEnabled(entry.enabled)
    chosen = menu.exec(global_pos)
    key = chosen.data() if chosen is not None else None
    menu.deleteLater()
    return str(key) if key else None


# --------------------------------------------------------------------------- #
# Patchbay
# --------------------------------------------------------------------------- #
class PatchbayWidget(QWidget):
    """Entrées à gauche, sorties à droite. On tire d'un point d'entrée vers une sortie pour créer un
    câble ; un clic sur un câble le coupe. Trait plein : bus A ; tirets : bus B ; pointillés :
    entrée virtuelle vers un bus B (risque de boucle). Un câble d'une entrée muette est atténué."""

    def __init__(self, ctl, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctl = ctl
        self._names: list[str] = []
        self._virtual: list[bool] = []
        self._outputs: tuple[pm.Output, ...] = ()
        self.geo = pm.PatchGeometry(0, 0)
        self._routes: set[tuple[int, int]] = set()
        self._muted: frozenset[int] = frozenset()
        self._drag: int | None = None
        self._cursor: tuple[float, float] | None = None
        self._press_cable: tuple[int, int] | None = None
        self._hover_port: tuple[str, int] | None = None
        self._hover_cable: tuple[int, int] | None = None
        self.setMouseTracking(True)
        self.setFixedSize(pm.PATCH_WIDTH, self.geo.height)

    # ----------------------------------------------------------------- état
    def configure(self, names: list[str], virtual: list[bool], outputs: tuple[pm.Output, ...]) -> None:
        self._names = list(names)
        self._virtual = list(virtual)
        self._outputs = tuple(outputs)
        self.geo = pm.PatchGeometry(len(self._names), len(self._outputs))
        self.setFixedSize(pm.PATCH_WIDTH, self.geo.height)
        self._routes = set()
        self._drag = self._cursor = self._press_cable = self._hover_port = self._hover_cable = None
        self.update()

    def set_names(self, names: list[str]) -> None:
        if list(names) != self._names:
            self._names = list(names)
            self.update()

    def set_state(self, routes: set[tuple[int, int]], muted: frozenset[int]) -> None:
        routes, muted = set(routes), frozenset(muted)
        if routes != self._routes or muted != self._muted:
            self._routes, self._muted = routes, muted
            self.update()

    def routes(self) -> set[tuple[int, int]]:
        return set(self._routes)

    # --------------------------------------------------------------- souris
    @staticmethod
    def _xy(event) -> tuple[float, float]:
        point = event.position()
        return point.x(), point.y()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        x, y = self._xy(event)
        port = self.geo.hit_in(x, y)
        if port is not None:
            self._drag, self._cursor, self._press_cable = port, (x, y), None
        else:
            self._press_cable = self.geo.hit_cable(x, y, self._routes)
        self.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        x, y = self._xy(event)
        if self._drag is not None:
            self._cursor = (x, y)
        else:
            port_in, port_out = self.geo.hit_in(x, y), self.geo.hit_out(x, y)
            self._hover_port = (("in", port_in) if port_in is not None
                                else ("out", port_out) if port_out is not None else None)
            self._hover_cable = (None if self._hover_port is not None
                                 else self.geo.hit_cable(x, y, self._routes))
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        x, y = self._xy(event)
        if self._drag is not None:
            strip, self._drag, self._cursor = self._drag, None, None
            output = self.geo.hit_out(x, y)
            if output is not None:
                self._ctl.set_route(strip, output, True)
        elif self._press_cable is not None:
            pressed, self._press_cable = self._press_cable, None
            if self.geo.hit_cable(x, y, self._routes) == pressed:
                self._ctl.set_route(pressed[0], pressed[1], False)
        self.update()
        event.accept()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover_port = self._hover_cable = None
        self.update()
        super().leaveEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        point = event.pos()
        x, y = float(point.x()), float(point.y())
        strip, output = self.geo.hit_in(x, y), self.geo.hit_out(x, y)
        if strip is not None:
            self._ctl.strip_menu(strip, event.globalPos())
        elif output is not None:
            self._ctl.output_menu(output, event.globalPos())
        else:
            cable = self.geo.hit_cable(x, y, self._routes)
            if cable is None:
                event.ignore()
                return
            self._ctl.cable_menu(cable[0], cable[1], event.globalPos())
        event.accept()

    # -------------------------------------------------------------- dessin
    def _draw_text(self, painter: QPainter, x: float, y: float, text: str, *, right: bool,
                   bold: bool = False, italic: bool = False, width: int = 240,
                   color: str = style.TEXT, size: int = 12) -> None:
        font = style.ui_font(size, bold, italic)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, width)
        left = x - metrics.horizontalAdvance(text) if right else x
        baseline = y + (metrics.ascent() - metrics.descent()) / 2.0
        painter.setPen(QColor(color))
        painter.drawText(QPointF(left, baseline), text)

    @staticmethod
    def _cable_color(output: pm.Output, risky: bool) -> QColor:
        return QColor(style.AMBER if risky else style.BLUE_SOFT if output.kind == "B" else style.TEAL)

    def _cable_pen(self, strip: int, output: pm.Output, hovered: bool) -> QPen:
        risky = pm.is_loop_risk(self._virtual[strip] if strip < len(self._virtual) else False, output)
        color = QColor(style.TEXT) if hovered else self._cable_color(output, risky)
        if strip in self._muted:
            color.setAlpha(70)
        pen = QPen(color, 4.0 if hovered else 3.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if risky:
            pen.setStyle(Qt.PenStyle.CustomDashLine)
            pen.setDashPattern([0.5, 1.8])
        elif output.kind == "B":
            pen.setStyle(Qt.PenStyle.CustomDashLine)
            pen.setDashPattern([3.0, 1.7])
        return pen

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        geo = self.geo
        radius = float(pm.PATCH_PORT_R)

        left_x, right_x = geo.in_port(0)[0], geo.out_port(0)[0]
        self._draw_text(painter, left_x - 16, 8.0, "ENTRÉES", right=True, bold=True, color=style.DIM, size=10)
        self._draw_text(painter, right_x + 16, 8.0, "SORTIES", right=False, bold=True, color=style.DIM, size=10)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        for strip, output in sorted(self._routes):
            if strip >= len(self._names) or output >= len(self._outputs):
                continue
            start, c1, c2, end = geo.cable(strip, output)
            path = QPainterPath(QPointF(*start))
            path.cubicTo(QPointF(*c1), QPointF(*c2), QPointF(*end))
            painter.setPen(self._cable_pen(strip, self._outputs[output],
                                           self._hover_cable == (strip, output)))
            painter.drawPath(path)

        for strip, name in enumerate(self._names):
            x, y = geo.in_port(strip)
            virtual = self._virtual[strip] if strip < len(self._virtual) else False
            self._draw_text(painter, x - 16, y, name, right=True, bold=not virtual, italic=virtual,
                            width=int(x - 22), color=style.DIM if virtual else style.TEXT)
            hot = self._hover_port == ("in", strip) or self._drag == strip
            painter.setPen(QPen(QColor(style.TEAL if hot else style.LINE_HI), 2))
            painter.setBrush(QColor(style.TEAL if hot else style.SURFACE_2))
            painter.drawEllipse(QPointF(x, y), radius, radius)

        for index, output in enumerate(self._outputs):
            x, y = geo.out_port(index)
            self._draw_text(painter, x + 16, y, f"Sortie {output.title}", right=False, bold=True,
                            width=int(pm.PATCH_WIDTH - x - 20))
            hot = self._hover_port == ("out", index)
            accent = QColor(style.BLUE_SOFT if output.kind == "B" else style.TEAL)
            pen = QPen(accent, 2)
            if output.kind == "B":
                pen.setStyle(Qt.PenStyle.CustomDashLine)
                pen.setDashPattern([1.5, 1.0])
            painter.setPen(pen)
            painter.setBrush(accent if hot else QColor(style.SURFACE_2))
            painter.drawEllipse(QPointF(x, y), radius, radius)

        if self._drag is not None and self._cursor is not None:
            pen = QPen(QColor(style.TEAL), 2)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            start = geo.in_port(self._drag)
            painter.drawLine(QPointF(*start), QPointF(*self._cursor))
        painter.end()
