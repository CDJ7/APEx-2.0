"""Reusable HMI building blocks (panels, status pills, badges, steppers, segmented controls...).

All styling comes from :mod:`apex_station.ui.hmi.tokens`; these widgets only set object names and
dynamic properties that the style sheet keys on, plus a little custom painting where QSS cannot reach.
"""

from __future__ import annotations

from typing import Callable, Iterable, Sequence

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from apex_station.ui.hmi import icons
from apex_station.ui.hmi.tokens import MOTION_MS, P, STATUS, alpha, rgba, ui_font


# ----------------------------------------------------------------- layout helpers
def hbox(*items, spacing: int = 8, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QHBoxLayout:
    """``None`` in ``items`` = stretch; ints = fixed spacing; widgets / layouts are added in order."""
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    _fill(lay, items)
    return lay


def vbox(*items, spacing: int = 8, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    _fill(lay, items)
    return lay


def _fill(lay, items: Iterable) -> None:
    for it in items:
        if it is None:
            lay.addStretch(1)
        elif isinstance(it, int):
            lay.addSpacing(it)
        elif isinstance(it, QLayout):
            lay.addLayout(it)
        else:
            lay.addWidget(it)


def label(text: str = "", kind: str | None = None, wrap: bool = False) -> QLabel:
    """A ``QLabel`` with a style role: H1, H2, Value, Muted, Faint, Caption, PanelTitle."""
    lbl = QLabel(text)
    if kind:
        lbl.setObjectName(kind)
    lbl.setWordWrap(wrap)
    return lbl


def divider() -> QFrame:
    d = QFrame()
    d.setObjectName("Divider")
    return d


def button(text: str = "", variant: str | None = None, slot: Callable | None = None, icon_name: str | None = None,
           tip: str = "", icon_color: str | None = None, checkable: bool = False) -> QPushButton:
    b = QPushButton(text)
    if variant:
        b.setProperty("variant", variant)
    if icon_name:
        color = icon_color or ("#ffffff" if variant in ("primary", "big", "stop") else P.text_2)
        b.setIcon(icons.icon(icon_name, color, 18))
        b.setIconSize(QSize(16, 16))
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    return b


def icon_label(name: str, color: str = P.steel_light, size: int = 18) -> QLabel:
    lbl = QLabel()
    lbl.setPixmap(icons.pixmap(name, color, size))
    lbl.setFixedSize(size, size)
    return lbl


# ----------------------------------------------------------------- panels
class Panel(QFrame):
    """Raised surface with an optional header: icon, uppercase title, right-aligned actions."""

    def __init__(self, title: str = "", icon_name: str | None = None, actions: Sequence[QWidget] = (),
                 padding: int = 16, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(padding, padding - 2, padding, padding)
        outer.setSpacing(12)
        if title or actions:
            head = QHBoxLayout()
            head.setSpacing(8)
            if icon_name:
                head.addWidget(icon_label(icon_name, P.steel_light, 16))
            self.title = label(title.upper(), "PanelTitle")
            head.addWidget(self.title)
            head.addStretch(1)
            for a in actions:
                head.addWidget(a)
            outer.addLayout(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body, 1)


class Card(QFrame):
    """A tile inside a panel (queue item, part card). ``set_selected`` outlines it in the accent colour."""

    clicked = Signal()

    def __init__(self, padding: int = 12, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding - 2, padding, padding - 2)
        self.body.setSpacing(6)

    def set_selected(self, on: bool) -> None:
        self.setProperty("selected", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        super().mouseReleaseEvent(e)
        self.clicked.emit()


# ----------------------------------------------------------------- status
class Led(QWidget):
    """Status dot. Colour = state; a soft halo only when the state is abnormal (warn / alarm)."""

    def __init__(self, color: str = P.offline, size: int = 10, parent: QWidget | None = None):
        super().__init__(parent)
        self._c = QColor(color)
        self._size = size
        self.setFixedSize(size + 6, size + 6)

    def set_color(self, color: str) -> None:
        self._c = QColor(color)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(3, 3, self._size, self._size)
        if self._c.name() in (QColor(P.warn).name(), QColor(P.alarm).name()):
            halo = QColor(self._c)
            halo.setAlpha(70)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(r.adjusted(-3, -3, 3, 3))
        p.setPen(Qt.NoPen)
        p.setBrush(self._c)
        p.drawEllipse(r)


class StatusPill(QFrame):
    """Top-bar status: icon, NAME, LED and a short value (e.g. ``ROBOT ● Driving · 78 %``)."""

    def __init__(self, name: str, icon_name: str, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 12, 4)
        lay.setSpacing(7)
        lay.addWidget(icon_label(icon_name, P.steel_light, 16))
        col = QVBoxLayout()
        col.setSpacing(0)
        self.name = label(name.upper(), "Caption")
        row = QHBoxLayout()
        row.setSpacing(4)
        self.led = Led(P.offline, 8)
        self.value = QLabel("-")
        self.value.setFont(ui_font(9.5, ui_font().Weight.Medium))
        row.addWidget(self.led)
        row.addWidget(self.value)
        col.addWidget(self.name)
        col.addLayout(row)
        lay.addLayout(col)
        self.setStyleSheet(f"StatusPill {{ background: {P.surface}; border: 1px solid {P.border}; border-radius: 8px; }}")

    def set(self, state: str, value: str, tip: str = "") -> None:
        """``state`` = ok | warn | alarm | offline | info (colour from the token table)."""
        self.led.set_color(STATUS.get(state, P.offline))
        self.value.setText(value)
        self.value.setStyleSheet(f"color: {P.text if state in ('ok', 'info') else STATUS.get(state, P.text_2)};")
        self.setToolTip(tip)


class Badge(QLabel):
    """Small tinted label for a status word (order status, result, kind). Colour from ``STATUS`` or given."""

    def __init__(self, text: str = "", color: str | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.set(text, color)

    def set(self, text: str, color: str | None = None) -> None:
        c = color or STATUS.get(text, P.text_2)
        self.setText(text)
        self.setVisible(bool(text))
        self.setStyleSheet(f"background: {rgba(c, .14)}; color: {c}; border: 1px solid {rgba(c, .35)}; "
                           "border-radius: 9px; padding: 1px 8px; font-size: 8.5pt; font-weight: 600;")


class Swatch(QWidget):
    """A small rounded colour square (zone / station colour)."""

    def __init__(self, color: str, size: int = 10, parent: QWidget | None = None):
        super().__init__(parent)
        self._c = QColor(color)
        self.setFixedSize(size, size)

    def set_color(self, color: str) -> None:
        self._c = QColor(color)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self._c)
        p.drawRoundedRect(QRectF(self.rect()), 3, 3)


class MiniBar(QWidget):
    """Thin horizontal bar 0..1 (battery, stock, route progress); colour chosen by the caller."""

    def __init__(self, value: float = 0.0, color: str = P.steel_light, height: int = 6,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._v, self._c = value, QColor(color)
        self.setFixedHeight(height)
        self.setMinimumWidth(40)

    def set(self, value: float, color: str | None = None) -> None:
        self._v = max(0.0, min(1.0, value))
        if color:
            self._c = QColor(color)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        rad = r.height() / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(P.raised_2))
        p.drawRoundedRect(r, rad, rad)
        if self._v > 0:
            p.setBrush(self._c)
            p.drawRoundedRect(QRectF(r.x(), r.y(), max(r.height(), r.width() * self._v), r.height()), rad, rad)


class KeyValue(QWidget):
    """``Label ............ value`` row with tabular numbers."""

    def __init__(self, key: str, value: str = "-", parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.key = label(key, "Muted")
        self.value = QLabel(value)
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self.key)
        lay.addStretch(1)
        lay.addWidget(self.value)

    def set(self, value: str, color: str | None = None) -> None:
        self.value.setText(value)
        self.value.setStyleSheet(f"color: {color};" if color else "")


class Metric(QFrame):
    """Compact KPI: caption, big value, optional sub-text. Value colour stays neutral unless abnormal."""

    def __init__(self, caption: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(2)
        self.caption = label(caption.upper(), "Caption")
        self.value = label("-", "Value")
        self.sub = label("", "Faint")
        lay.addWidget(self.caption)
        lay.addWidget(self.value)
        lay.addWidget(self.sub)

    def set(self, value: str, sub: str = "", state: str | None = None) -> None:
        self.value.setText(value)
        self.sub.setText(sub)
        self.value.setStyleSheet(f"color: {STATUS[state]};" if state in ("warn", "alarm") else "")


# ----------------------------------------------------------------- inputs
class Segmented(QFrame):
    """Exclusive buttons in one rounded frame. Emits ``changed(index)``."""

    changed = Signal(int)

    def __init__(self, options: Sequence[str], current: int = 0, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Segmented")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[QPushButton] = []
        for i, text in enumerate(options):
            b = button(text, "seg", checkable=True)
            self.group.addButton(b, i)
            self.buttons.append(b)
            lay.addWidget(b)
        if self.buttons:
            self.buttons[current].setChecked(True)
        self.group.idClicked.connect(self.changed.emit)

    def index(self) -> int:
        return self.group.checkedId()

    def set_index(self, i: int) -> None:
        self.buttons[i].setChecked(True)


class Stepper(QFrame):
    """``[-]  12  [+]`` quantity control; ``changed(value)``. Fast to hit with a mouse or a touch screen."""

    changed = Signal(int)

    def __init__(self, value: int = 1, minimum: int = 0, maximum: int = 999, parent: QWidget | None = None):
        super().__init__(parent)
        self._min, self._max = minimum, maximum
        self.setStyleSheet(f"Stepper {{ background: {P.raised_2}; border: 1px solid {P.border_strong}; "
                           "border-radius: 6px; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(0)
        self.minus = button("", "ghost", lambda: self.set_value(self._v - 1), "minus")
        self.plus = button("", "ghost", lambda: self.set_value(self._v + 1), "plus")
        for b in (self.minus, self.plus):
            b.setFixedSize(26, 24)
            b.setStyleSheet("padding: 0;")
        self.lbl = QLabel()
        self.lbl.setAlignment(Qt.AlignCenter)
        self.lbl.setMinimumWidth(28)
        self.lbl.setFont(ui_font(10, ui_font().Weight.DemiBold))
        lay.addWidget(self.minus)
        lay.addWidget(self.lbl)
        lay.addWidget(self.plus)
        self._v = minimum
        self.set_value(value, emit=False)

    def value(self) -> int:
        return self._v

    def set_range(self, minimum: int, maximum: int) -> None:
        self._min, self._max = minimum, max(minimum, maximum)
        self.set_value(self._v, emit=False)

    def set_value(self, v: int, emit: bool = True) -> None:
        v = max(self._min, min(self._max, int(v)))
        changed = v != self._v
        self._v = v
        self.lbl.setText(str(v))
        self.minus.setEnabled(v > self._min)
        self.plus.setEnabled(v < self._max)
        if changed and emit:
            self.changed.emit(v)


class Sparkline(QWidget):
    """A small trend line (telemetry): the last ``n`` values, min / max scaled, latest value as a dot."""

    def __init__(self, color: str = P.accent, n: int = 120, height: int = 36, lo: float | None = None,
                 hi: float | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.color, self.n, self.lo, self.hi = color, n, lo, hi
        self.values: list[float] = []
        self.setFixedHeight(height)

    def add(self, v: float) -> None:
        self.values.append(float(v))
        del self.values[:-self.n]
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        if len(self.values) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        lo = self.lo if self.lo is not None else min(self.values)
        hi = self.hi if self.hi is not None else max(self.values)
        span = (hi - lo) or 1.0
        pts = [QPointF(w * i / (self.n - 1), h - 3 - (h - 6) * (v - lo) / span)
               for i, v in enumerate(self.values[-self.n:], start=self.n - len(self.values[-self.n:]))]
        p.setPen(QPen(QColor(P.border), 1))
        p.drawLine(0, h - 1, w, h - 1)
        p.setPen(QPen(QColor(self.color), 1.6))
        p.drawPolyline(pts)
        p.setBrush(QColor(self.color))
        p.drawEllipse(pts[-1], 2.5, 2.5)
        p.end()


# ----------------------------------------------------------------- motion
def fade_in(w: QWidget, ms: int = MOTION_MS) -> None:
    """Restrained entrance: opacity 0 -> 1 (no movement)."""
    eff = QGraphicsOpacityEffect(w)
    w.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", w)
    anim.setDuration(ms)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.OutCubic)
    anim.finished.connect(lambda: w.setGraphicsEffect(None))
    anim.start(QPropertyAnimation.DeleteWhenStopped)


def side_column(layout: QLayout, width: int) -> QWidget:
    """Fixed-width right column that scrolls vertically instead of forcing the window taller (laptops)."""
    from PySide6.QtWidgets import QScrollArea
    inner = QWidget()
    layout.setContentsMargins(0, 0, 10, 0)            # gutter for the scroll bar
    inner.setLayout(layout)
    sc = QScrollArea()
    sc.setWidget(inner)
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.NoFrame)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sc.setFixedWidth(width + 10)
    sc.setMinimumHeight(200)
    sc.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
    return sc


def expanding(w: QWidget) -> QWidget:
    w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    return w


__all__ = ["Badge", "Card", "KeyValue", "Led", "Metric", "MiniBar", "Panel", "Segmented", "StatusPill",
           "Stepper", "Swatch", "alpha", "button", "divider", "expanding", "fade_in", "hbox", "icon_label",
           "label", "side_column", "vbox"]
