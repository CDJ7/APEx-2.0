"""Home tab: live map (centre), order queue with wait estimates, status panel, action strip.

The widgets here only *display*; data comes in through ``set_*`` methods (from the status snapshot and
the order database), so the same tab runs against the built-in simulation, ROS 2, or a mock-up script.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from apex_station.ui.hmi import icons
from apex_station.ui.hmi.components import (
    Badge, Card, KeyValue, Led, Metric, MiniBar, Panel, Swatch, button, divider, hbox, icon_label, label,
    side_column, vbox,
)
from apex_station.ui.hmi.map_canvas import MapCanvas
from apex_station.ui.hmi.tokens import P, STATUS, ZONE, rgba, ui_font


@dataclass
class QueueItem:
    """One order in the queue as the Home tab shows it."""

    order_id: int
    station: str                  # display name, e.g. "Station 2"
    color: str                    # zone colour key (zones.yaml) for the swatch
    parts: list[tuple[int, str]]  # [(qty, part name)]
    status: str                   # order status label (In transit, Queued, Loading...)
    wait_s: float | None          # estimated seconds until it arrives (None = unknown)
    progress: float = 0.0         # 0..1 along the current trip (active order only)
    note: str = ""                # e.g. "at drop-off · loading 2 / 3"


def fmt_wait(s: float | None) -> str:
    """'≈ 45 s', '≈ 3 min', '≈ 1 h 05 min' - always marked approximate."""
    if s is None:
        return "≈ -"
    s = max(0, int(round(s)))
    if s < 60:
        return f"≈ {max(5, round(s / 5) * 5)} s"
    m = round(s / 60)
    if m < 60:
        return f"≈ {m} min"
    return f"≈ {m // 60} h {m % 60:02d} min"


def _parts_text(parts: list[tuple[int, str]], limit: int = 3) -> str:
    txt = " · ".join(f"{q}× {n}" for q, n in parts[:limit])
    return txt + (f" · +{len(parts) - limit} more" if len(parts) > limit else "")


class _QueueCard(Card):
    def __init__(self, item: QueueItem, tag: str, big: bool):
        super().__init__(14 if big else 12)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label(tag, "Caption"))
        head.addStretch(1)
        head.addWidget(Badge(item.status))
        self.body.addLayout(head)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(Swatch(ZONE.get(item.color, ZONE["grey"]), 11))
        title = label(f"{item.station}", "H2" if big else None)
        if not big:
            title.setFont(ui_font(10.5, QFont.DemiBold))
        row.addWidget(title)
        row.addWidget(label(f"#{item.order_id}", "Faint"))
        row.addStretch(1)
        eta = QLabel(fmt_wait(item.wait_s))
        eta.setFont(ui_font(13 if big else 11, QFont.DemiBold))
        row.addWidget(eta)
        self.body.addLayout(row)
        parts = label(_parts_text(item.parts), "Muted", wrap=True)
        self.body.addWidget(parts)
        if big:
            bar = MiniBar(item.progress, P.accent, 5)
            self.body.addWidget(bar)
        if item.note:
            self.body.addWidget(label(item.note, "Faint", wrap=True))


class QueuePanel(Panel):
    """Now / Next cards and the rest of the queue as compact rows."""

    def __init__(self, parent: QWidget | None = None):
        self.count = label("", "Faint")
        super().__init__("Order queue", "list", [self.count], parent=parent)
        self.cards = QVBoxLayout()
        self.cards.setSpacing(8)
        holder = QWidget()
        holder.setLayout(self.cards)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(holder)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(260)
        self.body.addWidget(scroll, 1)
        self.footer = label("", "Faint", wrap=True)
        self.body.addWidget(self.footer)

    def set_queue(self, items: list[QueueItem], basis: str = "") -> None:
        while self.cards.count():
            it = self.cards.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        if not items:
            empty = label("No orders in the queue. New orders appear here with an estimated wait.", "Muted",
                          wrap=True)
            self.cards.addWidget(empty)
        for i, item in enumerate(items):
            if i == 0:
                self.cards.addWidget(_QueueCard(item, "DELIVERING NOW", True))
            elif i == 1:
                self.cards.addWidget(_QueueCard(item, "NEXT", False))
            else:
                if i == 2:
                    self.cards.addWidget(label(f"LATER", "Caption"))
                self.cards.addWidget(self._row(i, item))
        self.cards.addStretch(1)
        self.count.setText(f"{len(items)} order{'s' if len(items) != 1 else ''}")
        self.footer.setText(basis)

    @staticmethod
    def _row(pos: int, item: QueueItem) -> QWidget:
        w = QFrame()
        w.setStyleSheet(f"QFrame {{ border-bottom: 1px solid {P.border}; }} QLabel {{ border: none; }}")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(4, 6, 4, 6)
        lay.setSpacing(8)
        lay.addWidget(label(f"{pos + 1}", "Faint"))
        lay.addWidget(Swatch(ZONE.get(item.color, ZONE["grey"]), 9))
        name = QLabel(f"{item.station}")
        name.setFont(ui_font(10, QFont.Medium))
        lay.addWidget(name)
        meta = label(f"#{item.order_id} · {sum(q for q, _ in item.parts)} parts", "Faint")
        meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)      # gives way on narrow screens
        lay.addWidget(meta, 1)
        lay.addWidget(Badge(item.status))
        eta = QLabel(fmt_wait(item.wait_s))
        eta.setMinimumWidth(64)
        eta.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(eta)
        return w


class _Stat(QWidget):
    """Caption over value (status panel row)."""

    def __init__(self, caption: str, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        lay.addWidget(label(caption.upper(), "Caption"))
        self.value = QLabel("-")
        self.value.setFont(ui_font(10.5, QFont.Medium))
        lay.addWidget(self.value)

    def set(self, value: str, color: str | None = None) -> None:
        self.value.setText(value)
        self.value.setStyleSheet(f"color: {color};" if color else "")


class StatusPanel(Panel):
    """Robot (state, battery, docked, speed, job), connections, today's numbers."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Status", "robot", parent=parent)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.robot_icon = icon_label("robot", P.robot, 34)
        top.addWidget(self.robot_icon)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.state = label("-", "H2", wrap=True)
        self.detail = label("-", "Muted", wrap=True)
        col.addWidget(self.state)
        col.addWidget(self.detail)
        top.addLayout(col, 1)
        self.step = Badge("")
        top.addWidget(self.step, 0, Qt.AlignTop)
        self.body.addLayout(top)
        bat = QHBoxLayout()
        bat.setSpacing(10)
        bat.addWidget(icon_label("battery", P.text_3, 18))
        self.battery_bar = MiniBar(0, P.ok, 7)
        bat.addWidget(self.battery_bar, 1)
        self.battery = QLabel("- %")
        self.battery.setFont(ui_font(10.5, QFont.DemiBold))
        self.battery.setMinimumWidth(48)
        self.battery.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        bat.addWidget(self.battery)
        self.body.addLayout(bat)
        grid = QHBoxLayout()
        grid.setSpacing(8)
        self.kv_dock, self.kv_speed, self.kv_job = _Stat("Dock"), _Stat("Speed"), _Stat("Job")
        for kv in (self.kv_dock, self.kv_speed, self.kv_job):
            grid.addWidget(kv, 1)
        self.body.addLayout(grid)
        self.conn_box = QWidget()
        cb = QVBoxLayout(self.conn_box)
        cb.setContentsMargins(0, 0, 0, 0)
        cb.setSpacing(8)
        self.body.addWidget(self.conn_box)
        cb.addWidget(divider())
        cb.addWidget(label("CONNECTIONS", "Caption"))
        self.links: dict[str, tuple[Led, QLabel]] = {}
        for key, name in (("robot", "Robot"), ("plc", "PLC"), ("kuka", "KUKA")):
            row = QHBoxLayout()
            row.setSpacing(8)
            led = Led(P.offline, 9)
            row.addWidget(led)
            row.addWidget(label(name))
            row.addStretch(1)
            val = label("-", "Muted")
            row.addWidget(val)
            cb.addLayout(row)
            self.links[key] = (led, val)
        self.body.addWidget(divider())
        metrics = QHBoxLayout()
        metrics.setSpacing(8)
        self.m_today = Metric("Today")
        self.m_quar = Metric("Quarantine")
        self.m_alarms = Metric("Active alarms")
        for m in (self.m_today, self.m_quar, self.m_alarms):
            metrics.addWidget(m)
        self.body.addLayout(metrics)

    def set_compact(self, on: bool) -> None:
        """Small screens: connections are already in the top bar, so their block is hidden here."""
        self.conn_box.setVisible(not on)

    def set_robot(self, state: str, detail: str, step: str, battery: float, docked: bool, speed: float,
                  job: str) -> None:
        self.state.setText(state)
        self.detail.setText(detail)
        self.step.set(step, STATUS.get(step, P.text_2))
        low = battery < 25
        self.battery_bar.set(battery / 100.0, P.warn if low else P.ok)
        self.battery.setText(f"{battery:.0f} %")
        self.battery.setStyleSheet(f"color: {P.warn};" if low else "")
        self.kv_dock.set("Docked" if docked else "Undocked")
        self.kv_speed.set(f"{speed:.2f} m/s")
        self.kv_job.set(job or "-")

    def set_link(self, key: str, state: str, text: str) -> None:
        led, val = self.links[key]
        led.set_color(STATUS.get(state, P.offline))
        val.setText(text)

    def set_counts(self, delivered_today: int, quarantine: int, alarms: int) -> None:
        self.m_today.set(str(delivered_today), "delivered")
        self.m_quar.set(str(quarantine), "damaged units", "warn" if quarantine else None)
        self.m_alarms.set(str(alarms), "see the bell", "alarm" if alarms else None)


class ActionStrip(QFrame):
    """'Needs you' strip above the status: shown only when a person must act. Amber = waiting for someone,
    red = fault (needs an operator reset)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 10, 10)
        lay.setSpacing(10)
        self.icon = icon_label("inbox", P.warn, 20)
        lay.addWidget(self.icon, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.title = QLabel()
        self.title.setFont(ui_font(10.5, QFont.DemiBold))
        self.title.setWordWrap(True)
        self.text = label("", "Muted", wrap=True)
        col.addWidget(self.title)
        col.addWidget(self.text)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(6)
        col.addSpacing(4)
        col.addLayout(self.buttons)
        lay.addLayout(col, 1)
        self._key: tuple = ()
        self._compact = False
        self._style(P.warn)
        self.hide()

    def _style(self, c: str) -> None:
        self.setStyleSheet(f"ActionStrip {{ background: {rgba(c, .08)}; border: 1px solid {rgba(c, .45)};"
                           f" border-left: 3px solid {c}; border-radius: 8px; }}")

    def set_compact(self, on: bool) -> None:
        self._compact = on
        self.text.setVisible(not on and bool(self.text.text()))

    def show_action(self, title: str, text: str, actions: list[tuple[str, Callable[[], None], str]],
                    severity: str = "warn", icon_name: str = "inbox") -> None:
        """``actions`` = [(button text, slot, variant)]; rebuilt only when the content changes."""
        key = (title, text, tuple(a[0] for a in actions), severity)
        if key == self._key and self.isVisible():
            return
        self._key = key
        c = P.alarm if severity == "alarm" else P.warn
        self._style(c)
        self.icon.setPixmap(icons.pixmap(icon_name, c, 20))
        self.title.setText(title)
        self.text.setText(text)
        self.text.setVisible(bool(text) and not self._compact)
        while self.buttons.count():
            it = self.buttons.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        for txt, slot, variant in actions:
            self.buttons.addWidget(button(txt, variant or None, slot))
        self.buttons.addStretch(1)
        self.show()

    def clear(self) -> None:
        self._key = ()
        self.hide()


class HomeTab(QWidget):
    edit_stations = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(14)
        self.edit_btn = button("Edit stations", None, self.edit_stations.emit, "lock",
                               "Admin only: add, move, rename, recolour or remove stations")
        self.map_panel = Panel("Live map · Room 101", "pin", [self.edit_btn], padding=12)
        self.map = MapCanvas()
        self.map_panel.body.addWidget(self.map, 1)
        lay.addWidget(self.map_panel, 1)
        right = QVBoxLayout()
        right.setSpacing(12)
        self.action = ActionStrip()
        right.addWidget(self.action)
        self.status = StatusPanel()
        right.addWidget(self.status)
        self.queue = QueuePanel()
        right.addWidget(self.queue, 1)
        self._side = side_column(right, 430)
        lay.addWidget(self._side)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._side.setFixedWidth(430 if self.width() >= 1600 else 370)
        compact = self.window().height() < 900       # laptop screens (e.g. 1366 x 768)
        self.status.set_compact(compact)
        self.action.set_compact(compact)
