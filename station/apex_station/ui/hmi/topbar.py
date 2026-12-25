"""Fixed top bar (always visible) and the tab strip.

Top bar, left to right: brand · system status (Robot, PLC, KUKA, Network) · Simulation / Real robot ·
active alarms · user (Operator / Admin) · clock · software STOP (F12, not an E-stop).
"""

from __future__ import annotations

import time
from typing import Callable

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from apex_station.ui.hmi import icons
from apex_station.ui.hmi.components import StatusPill, button, label
from apex_station.ui.hmi.tokens import P, rgba, ui_font


class _Mark(QWidget):
    """Brand mark: steel rounded square with an electric-blue route dot (drawn, no asset)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(30, 30)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(P.steel_dim))
        p.drawRoundedRect(QRectF(1, 1, 28, 28), 7, 7)
        p.setBrush(QColor(P.steel_light))
        p.drawRoundedRect(QRectF(7, 7, 16, 16), 3, 3)
        p.setBrush(QColor(P.bg))
        p.drawRoundedRect(QRectF(11, 11, 8, 8), 2, 2)
        p.setBrush(QColor(P.accent))
        p.drawEllipse(QRectF(19, 4, 7, 7))


class ModeBadge(QLabel):
    """SIMULATION (amber outline: nothing real moves) or REAL ROBOT (accent outline)."""

    def set_mode(self, simulation: bool) -> None:
        c = P.warn if simulation else P.accent
        self.setText("SIMULATION" if simulation else "REAL ROBOT")
        self.setToolTip("Built-in simulation - no hardware moves" if simulation else
                        "Connected to the real TurtleBot 4 and the cell through ROS 2")
        self.setStyleSheet(f"color: {c}; border: 1px solid {rgba(c, .6)}; background: {rgba(c, .10)};"
                           "border-radius: 6px; padding: 5px 10px; font-weight: 700; font-size: 8.5pt;"
                           "letter-spacing: 1.5px;")


class AlarmButton(QPushButton):
    """Bell + active alarm count. Neutral at 0; alarm red (the only red in the bar) when > 0."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setIconSize(QSize(18, 18))
        self.set_count(0)

    def set_count(self, n: int, worst: str = "alarm") -> None:
        c = {"alarm": P.alarm, "warn": P.warn}.get(worst, P.alarm)
        if n:
            self.setText(f"  {n} alarm{'s' if n != 1 else ''}")
            self.setIcon(icons.icon("bell", "#ffffff", 18))
            self.setStyleSheet(f"QPushButton {{ background: {c}; border: 1px solid {c}; color: white;"
                               " font-weight: 700; border-radius: 6px; padding: 6px 12px; }")
        else:
            self.setText("  No alarms")
            self.setIcon(icons.icon("bell", P.text_3, 18))
            self.setStyleSheet(f"QPushButton {{ background: transparent; border: 1px solid {P.border};"
                               f" color: {P.text_3}; border-radius: 6px; padding: 6px 12px; }}")


class UserChip(QPushButton):
    """Who is using the station; Admin unlocks station editing and part icons (PIN, station.yaml)."""

    def set_user(self, name: str, admin: bool) -> None:
        self.setText(f"  {name}" + ("  · Admin" if admin else ""))
        self.setIcon(icons.icon("user" if not admin else "lock", P.steel_light, 16))
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Click to sign in as admin (station editing)" if not admin else "Admin - click to sign out")
        self.setStyleSheet(f"QPushButton {{ background: transparent; border: 1px solid {P.border};"
                           f" color: {P.text_2}; border-radius: 6px; padding: 6px 12px; }}"
                           f"QPushButton:hover {{ border-color: {P.steel_dim}; color: {P.text}; }}")


class TopBar(QFrame):
    stop_pressed = Signal()
    alarms_clicked = Signal()
    user_clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setFixedHeight(60)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 8, 14, 8)
        lay.setSpacing(10)
        lay.addWidget(_Mark())
        brand = QVBoxLayout()
        brand.setSpacing(0)
        brand.addWidget(label("APEx 2.0", "Brand"))
        brand.addWidget(label("STATION HMI", "BrandSub"))
        lay.addLayout(brand)
        lay.addSpacing(18)
        self.robot = StatusPill("Robot", "robot")
        self.plc = StatusPill("PLC", "plc")
        self.kuka = StatusPill("KUKA", "arm")
        self.network = StatusPill("Network", "network")
        for w in (self.robot, self.plc, self.kuka, self.network):
            lay.addWidget(w)
        lay.addStretch(1)
        self.mode = ModeBadge()
        self.mode.set_mode(True)
        lay.addWidget(self.mode)
        self.alarms = AlarmButton()
        self.alarms.clicked.connect(self.alarms_clicked.emit)
        lay.addWidget(self.alarms)
        self.user = UserChip()
        self.user.set_user("Operator", False)
        self.user.clicked.connect(self.user_clicked.emit)
        lay.addWidget(self.user)
        lay.addSpacing(6)
        clock = QVBoxLayout()
        clock.setSpacing(0)
        self.clock = label("--:--:--", "Clock")
        self.clock.setAlignment(Qt.AlignRight)
        self.date = label("", "Date")
        self.date.setAlignment(Qt.AlignRight)
        clock.addWidget(self.clock)
        clock.addWidget(self.date)
        lay.addLayout(clock)
        lay.addSpacing(8)
        self.stop = button("STOP", "stop", self.stop_pressed.emit, None,
                           "Software stop of the job and the robot (F12). NOT an emergency stop - "
                           "use the hardware E-stop if anyone is at risk.")
        self.stop.setShortcut(QKeySequence("F12"))
        lay.addWidget(self.stop)
        self.tick()

    def tick(self, now: float | None = None) -> None:
        t = time.localtime(now)
        self.clock.setText(time.strftime("%H:%M:%S", t))
        self.date.setText(time.strftime("%a %d %b %Y", t))


class TabStrip(QFrame):
    """The three main tabs (Ctrl+1..3) plus a right-hand slot for tab-specific actions."""

    changed = Signal(int)

    def __init__(self, tabs: list[tuple[str, str]], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TabStrip")
        self.setFixedHeight(46)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 14, 0)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[QPushButton] = []
        for i, (text, icon_name) in enumerate(tabs):
            b = QPushButton(f"  {text}")
            b.setObjectName("Tab")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIcon(icons.icon(icon_name, P.text_2, 18))
            b.setIconSize(QSize(17, 17))
            b.setShortcut(QKeySequence(f"Ctrl+{i + 1}"))
            b.setToolTip(f"{text}  (Ctrl+{i + 1})")
            self.group.addButton(b, i)
            self.buttons.append(b)
            lay.addWidget(b)
        lay.addStretch(1)
        self.right = QHBoxLayout()
        self.right.setSpacing(8)
        lay.addLayout(self.right)
        self.buttons[0].setChecked(True)
        self.group.idClicked.connect(self.changed.emit)

    def set_badge(self, index: int, count: int) -> None:
        """Small count after a tab name (e.g. deliveries waiting for Part Received)."""
        base = self.buttons[index].text().split("  (")[0]
        self.buttons[index].setText(f"{base}  ({count})" if count else base)
