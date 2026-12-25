"""Testing tab: Nav2 test controls on the map, scenarios, mock cell, logs & telemetry, sensors, Drive & Map.

Lightweight on purpose: no Nav2 parameter editing and no RViz rebuild. In Simulation every control runs
in-process; on the Real robot the goal / cancel / start-pose buttons go through orchestrator services and
simulation-only controls (test obstacles, scenarios, fault injection) are disabled.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit, QStackedWidget, QVBoxLayout, QWidget,
)

from apex_station.ui.hmi.components import (
    Badge, KeyValue, Led, Panel, Segmented, Swatch, button, divider, hbox, icon_label, label, side_column,
)
from apex_station.ui.hmi.map_canvas import MapCanvas
from apex_station.ui.hmi.order_receive import PlaceholderView, SubNav
from apex_station.ui.hmi.tokens import P, ZONE, mono_font, rgba, ui_font

SUB_VIEWS = ["Nav2 & map", "Scenarios", "Mock cell", "Logs & telemetry", "Sensors", "Drive & Map"]


class Nav2View(QWidget):
    """Map with click-to-goal + side panel: goals, start pose, overlays, sim obstacles."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.map_panel = Panel("Map · double-click to pick a point", "crosshair", padding=12)
        self.map = MapCanvas()
        self.map_panel.body.addWidget(self.map, 1)
        lay.addWidget(self.map_panel, 1)
        side = QVBoxLayout()
        side.setSpacing(12)
        goals = Panel("Send a Nav2 goal", "target")
        grid = QGridLayout()
        grid.setSpacing(6)
        self.goal_buttons = {}
        for i, z in enumerate(self.map.site.zones.values()):
            b = button(z.label.split(" (")[0], None)
            b.setIcon(_dot(ZONE.get(z.color, ZONE["grey"])))
            grid.addWidget(b, i // 2, i % 2)
            self.goal_buttons[z.name] = b
        goals.body.addLayout(grid)
        self.point = label("Picked point: x 12.40  y 5.50  (double-click the map)", "Faint")
        goals.body.addWidget(self.point)
        goals.body.addLayout(hbox(button("Go to point", "primary", None, "pin"),
                                  button("Set start pose", None, None, "crosshair"), None))
        goals.body.addWidget(button("Cancel goal", "danger", None, "x"))
        g = KeyValue("Goal state")
        g.set("Running · 6.4 m left", P.text)
        goals.body.addWidget(g)
        side.addWidget(goals)
        ov = Panel("Overlays", "layers")
        self.overlay_buttons = {}
        row = QHBoxLayout()
        row.setSpacing(6)
        for key, text, on in (("path", "Planned path", True), ("costmap", "Costmap", False),
                              ("zones", "Stop / slow zones", True)):
            b = button(text, "chip", checkable=True)
            b.setChecked(on)
            row.addWidget(b)
            self.overlay_buttons[key] = b
        row.addStretch(1)
        ov.body.addLayout(row)
        ov.body.addWidget(label("Simulation draws the configured stop (0.39 m) and slow (0.60 m) zones; on the "
                                "real robot the costmap and Collision Monitor topics are shown.", "Faint", wrap=True))
        side.addWidget(ov)
        obs = Panel("Test obstacles", "obstacle", [Badge("SIMULATION ONLY", P.warn)])
        orow = QGridLayout()
        orow.setSpacing(6)
        for i, (name, kind) in enumerate((("Box · top path", "static"), ("Box · bottom path", "static"),
                                          ("Box · Station 1 spur", "static"), ("Person · bottom path", "person"))):
            b = button(name, "chip", checkable=True)
            b.setChecked(i == 0)
            orow.addWidget(b, i // 2, i % 2)
        obs.body.addLayout(orow)
        obs.body.addLayout(hbox(button("Place at picked point", None, None, "plus"),
                                button("Remove all", "ghost", None, "trash"), None))
        side.addWidget(obs)
        side.addStretch(1)
        lay.addWidget(side_column(side, 400))


class ScenarioView(QWidget):
    """The 7 Room 101 scenarios with result and measured values; run one or all (simulation)."""

    ROWS = [
        ("normal", "Three orders, dock, charging confirmed", "PASS", "3 delivered · charging ✓", "1050 s"),
        ("blocked_top", "Top path blocked → reroute", "PASS", "rerouted via bottom · Station 2", "1011 s"),
        ("blocked_bottom", "Bottom path blocked → reroute", "PASS", "rerouted via top · Station 1", "790 s"),
        ("blocked_both", "Both paths blocked", "PASS", "NAV_BLOCKED (expected)", "287 s"),
        ("blocked_spur", "Station spur blocked", "PASS", "NAV_BLOCKED (expected)", "662 s"),
        ("person", "Person on the path", "PASS", "slowed, no reroute", "270 s"),
        ("stop_distance", "Stop gap ≥ 0.20 m", "RUNNING", "head-on 0.23 m · side 0.165 m", "-"),
    ]

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        p = Panel("Scenarios · Room 101", "flask", [button("Run all", "primary", None, "play")])
        head = QHBoxLayout()
        for text, w in (("SCENARIO", 200), ("WHAT IT CHECKS", 0), ("RESULT", 110), ("MEASURED", 280),
                        ("TIME", 80), ("", 90)):
            lb = label(text, "Caption")
            if w:
                lb.setFixedWidth(w)
            head.addWidget(lb, 0 if w else 1)
        p.body.addLayout(head)
        for name, what, res, meas, t in self.ROWS:
            row = QFrame()
            row.setStyleSheet(f"QFrame {{ border-bottom: 1px solid {P.border}; }} QLabel {{ border: none; }}")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 8, 0, 8)
            n = QLabel(name)
            n.setFont(mono_font(9.5))
            n.setFixedWidth(200)
            rl.addWidget(n)
            rl.addWidget(label(what, "Muted"), 1)
            b = Badge(res, {"PASS": P.ok, "FAIL": P.alarm, "RUNNING": P.accent}.get(res))
            holder = QWidget()
            holder.setFixedWidth(110)
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addWidget(b)
            hl.addStretch(1)
            rl.addWidget(holder)
            m = QLabel(meas)
            m.setFixedWidth(280)
            rl.addWidget(m)
            tl = label(t, "Muted")
            tl.setFixedWidth(80)
            rl.addWidget(tl)
            rb = button("Run", None, None, "play")
            rb.setFixedWidth(90)
            rl.addWidget(rb)
            p.body.addWidget(row)
        p.body.addStretch(1)
        p.body.addWidget(label("Runs the headless scenario harness (demo_site) in the background - the GUI stays live. "
                               "Gazebo + Nav2 runs stay command-line tools (ROUTE_LAYOUT.md §8).", "Faint", wrap=True))
        lay.addWidget(p)


class MockCellView(QWidget):
    """Step the simulated PLC / KUKA handshake and inject faults (simulation only; never real safety I/O)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        hs = Panel("Handshake · mode D", "plc", [Badge("SIMULATION ONLY", P.warn)])
        steps = [("Robot at drop-off", "ok"), ("PLC: transfer request", "ok"), ("KUKA: pick part 2 / 3", "info"),
                 ("KUKA: drop in chute", "offline"), ("Tray sensor: part seen", "offline"),
                 ("PLC: transfer done", "offline")]
        for text, st in steps:
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addWidget(Led({"ok": P.ok, "info": P.accent, "offline": P.offline}[st], 9))
            row.addWidget(label(text, None if st != "offline" else "Muted"), 1)
            row.addWidget(button("Trigger", "ghost", None, "play"))
            hs.body.addLayout(row)
        hs.body.addStretch(1)
        hs.body.addWidget(label("Writes only simulated cell tags. Safety state is read-only everywhere - this panel "
                                "cannot set safety_ok.", "Faint", wrap=True))
        lay.addWidget(hs, 1)
        fl = Panel("Inject a fault", "alert")
        for code, text in (("lost_part", "Part lost in the chute"), ("pick_fail_part", "KUKA pick failed"),
                           ("no_ack", "PLC does not acknowledge"), ("agv_not_detected", "Robot not detected at drop-off"),
                           ("tray_jam", "Return tray jammed")):
            row = QHBoxLayout()
            c = QLabel(code)
            c.setFont(mono_font(9))
            c.setFixedWidth(150)
            row.addWidget(c)
            row.addWidget(label(text, "Muted"), 1)
            row.addWidget(button("Inject", "danger"))
            fl.body.addLayout(row)
        fl.body.addLayout(hbox(button("Clear faults", None, None, "check"), None))
        fl.body.addStretch(1)
        lay.addWidget(fl, 1)


class LogsView(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lp = Panel("Live log", "list", [Segmented(["All", "Job", "Nav", "Cell", "Warn+"])])
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(mono_font(9))
        lp.body.addWidget(self.log, 1)
        lay.addWidget(lp, 1)
        tp = Panel("Telemetry", "network")
        self.tele = QPlainTextEdit()
        self.tele.setReadOnly(True)
        self.tele.setFont(mono_font(9))
        tp.body.addWidget(self.tele, 1)
        tp.setFixedWidth(440)
        lay.addWidget(tp)


def _dot(color: str):
    from apex_station.ui.hmi.order_receive import _dot_icon
    return _dot_icon(color)


class TestingTab(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.nav = SubNav(SUB_VIEWS)
        top.addWidget(self.nav, 1)
        top.addWidget(label("MODE", "Caption"))
        self.mode = Segmented(["Simulation", "Real robot"])
        self.mode.setToolTip("Restarts the link after a confirmation; blocked while a job runs")
        top.addWidget(self.mode)
        lay.addLayout(top)
        self.stack = QStackedWidget()
        self.nav2 = Nav2View()
        self.scenarios = ScenarioView()
        self.cell = MockCellView()
        self.logs = LogsView()
        self.sensors = PlaceholderView("Sensors", "Existing Sensors page (lidar, camera, IMU, battery).")
        self.drive = PlaceholderView("Drive & Map", "Existing Drive & Map page (W A S D teleop, SLAM). "
                                                    "Teleop bypasses the collision monitor (⚠ RA).")
        for w in (self.nav2, self.scenarios, self.cell, self.logs, self.sensors, self.drive):
            self.stack.addWidget(w)
        lay.addWidget(self.stack, 1)
        self.nav.changed.connect(self.stack.setCurrentIndex)

    def show_view(self, i: int) -> None:
        self.nav.buttons[i].setChecked(True)
        self.stack.setCurrentIndex(i)
