"""Testing tab widgets: Nav2 test controls on the map, scenarios, mock cell, logs & telemetry (+ the existing
Sensors, Drive & Map and Robot & cell pages as sub-views).

Lightweight on purpose: no Nav2 parameter editing and no RViz rebuild. In **Simulation** every control runs
in-process (``LocalJobLink``). On the **real robot** the simulation-only controls (test obstacles, scenarios,
fault injection, manual goals) are disabled - manual goals on the real robot need orchestrator test services
that are not built yet. The widgets only collect input and show state; ``testing_controller.py`` acts.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QSlider, QStackedWidget, QVBoxLayout, QWidget,
)

from apex_station.ui.hmi.components import (
    Badge, KeyValue, Led, Panel, Segmented, Sparkline, button, hbox, label, side_column,
)
from apex_station.ui.hmi.map_canvas import MapCanvas
from apex_station.ui.hmi.order_receive import PlaceholderView, SubNav, _clear, _dot_icon
from apex_station.ui.hmi.tokens import P, ZONE, mono_font

SUB_VIEWS = ["Nav2 & map", "Scenarios", "Mock cell", "Logs & telemetry", "Sensors", "Drive & Map", "Robot & cell"]
SIM_ONLY = "SIMULATION ONLY"


def _sim_badge() -> Badge:
    return Badge(SIM_ONLY, P.warn)


# ----------------------------------------------------------------- Nav2 & map
class Nav2View(QWidget):
    """Map with double-click to pick a point + side panel: manual test, goals, start pose, overlays, obstacles."""

    test_toggled = Signal(bool)
    goto_zone = Signal(str)
    goto_point = Signal()
    set_pose = Signal()
    cancel = Signal()
    obstacle_toggled = Signal(str, bool)
    place_box = Signal()
    clear_obstacles = Signal()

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

        goals = Panel("Manual Nav2 test", "target", [_sim_badge()])
        self.test_btn = button("Start manual test", "primary", None, "play", checkable=True)
        self.test_btn.toggled.connect(self._toggled)
        goals.body.addWidget(self.test_btn)
        self.test_note = label("Pauses the job machine while you drive the robot - only when it is idle with no "
                               "orders queued. Orders sent meanwhile wait until you end the test.", "Faint", wrap=True)
        goals.body.addWidget(self.test_note)
        self.zone_grid = QGridLayout()
        self.zone_grid.setSpacing(6)
        goals.body.addLayout(self.zone_grid)
        self.zone_buttons: dict[str, object] = {}
        self.point = label("Picked point: - (double-click the map)", "Faint")
        goals.body.addWidget(self.point)
        self.b_goto = button("Go to point", None, self.goto_point.emit, "pin")
        self.b_pose = button("Set start pose", None, self.set_pose.emit, "crosshair",
                             "Put the simulated robot at the picked point, facing along the nearest path")
        goals.body.addLayout(hbox(self.b_goto, self.b_pose, None))
        self.b_cancel = button("Cancel goal", "danger", self.cancel.emit, "x")
        goals.body.addWidget(self.b_cancel)
        self.state = KeyValue("Goal state")
        self.gap = KeyValue("Last stop gap")
        goals.body.addWidget(self.state)
        goals.body.addWidget(self.gap)
        side.addWidget(goals)

        ov = Panel("Overlays", "layers")
        row = QHBoxLayout()
        row.setSpacing(6)
        self.ov_path = button("Planned path", "chip", checkable=True)
        self.ov_zones = button("Stop / slow zones", "chip", checkable=True)
        self.ov_cost = button("Costmap", "chip", checkable=True)
        self.ov_path.setChecked(True)
        self.ov_zones.setChecked(True)
        self.ov_cost.setEnabled(False)
        self.ov_cost.setToolTip("Real robot only (costmap topic) - not wired yet")
        for b in (self.ov_path, self.ov_zones, self.ov_cost):
            row.addWidget(b)
        row.addStretch(1)
        ov.body.addLayout(row)
        ov.body.addWidget(label("Simulation draws the configured stop box (0.39 m ahead) and slow circle (0.60 m) "
                                "from nav2_room101.yaml round the robot.", "Faint", wrap=True))
        side.addWidget(ov)

        obs = Panel("Test obstacles", "obstacle", [_sim_badge()])
        self.obs_grid = QGridLayout()
        self.obs_grid.setSpacing(6)
        obs.body.addLayout(self.obs_grid)
        self.obs_buttons: dict[str, object] = {}
        self.b_place = button("Box at picked point", None, self.place_box.emit, "plus")
        obs.body.addLayout(hbox(self.b_place, button("Remove all", "ghost", self.clear_obstacles.emit, "trash"),
                                None))
        side.addWidget(obs)
        self.sim_panels = [goals, obs]
        self.real_note = label("Real robot: manual goals need orchestrator test services (not built yet); test "
                               "obstacles are simulation-only.", "Faint", wrap=True)
        self.real_note.hide()
        side.addWidget(self.real_note)
        side.addStretch(1)
        lay.addWidget(side_column(side, 400))

    def _toggled(self, on: bool) -> None:
        self.test_btn.setText("End manual test" if on else "Start manual test")
        self.test_toggled.emit(on)

    def set_zones(self, zones: list[tuple[str, str, str]]) -> None:
        """``[(zone name, label, colour key)]`` -> one goal button each."""
        _clear(self.zone_grid)
        self.zone_buttons = {}
        for i, (name, text, color) in enumerate(zones):
            b = button(text, None, lambda _c=False, n=name: self.goto_zone.emit(n))
            b.setIcon(_dot_icon(ZONE.get(color, ZONE["grey"])))
            self.zone_grid.addWidget(b, i // 2, i % 2)
            self.zone_buttons[name] = b

    def set_obstacle_names(self, names: list[tuple[str, str]]) -> None:
        """``[(name, label)]`` -> a toggle chip each."""
        _clear(self.obs_grid)
        self.obs_buttons = {}
        for i, (name, text) in enumerate(names):
            b = button(text, "chip", checkable=True)
            b.toggled.connect(lambda on, n=name: self.obstacle_toggled.emit(n, on))
            self.obs_grid.addWidget(b, i // 2, i % 2)
            self.obs_buttons[name] = b

    def set_test_active(self, on: bool, can_start: bool) -> None:
        self.test_btn.blockSignals(True)
        self.test_btn.setChecked(on)
        self.test_btn.setText("End manual test" if on else "Start manual test")
        self.test_btn.blockSignals(False)
        self.test_btn.setEnabled(on or can_start)
        for b in [*self.zone_buttons.values(), self.b_goto, self.b_pose, self.b_cancel]:
            b.setEnabled(on)

    def set_real(self, real: bool) -> None:
        for p in self.sim_panels:
            p.setEnabled(not real)
        self.real_note.setVisible(real)


# ----------------------------------------------------------------- scenarios
@dataclass
class ScenarioRow:
    name: str
    title: str
    result: str = ""              # "" | RUNNING | PASS | FAIL
    measured: str = ""
    sim_time: str = ""


class ScenarioView(QWidget):
    """The 7 Room 101 scenarios (headless harness) with result, measured values and a replay on the map."""

    run = Signal(str)                    # scenario name, "" = all
    replay = Signal(str)
    frame = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.run_all = button("Run all", "primary", lambda: self.run.emit(""), "play")
        p = Panel("Scenarios · Room 101", "flask", [_sim_badge(), self.run_all])
        head = QHBoxLayout()
        for text, w in (("SCENARIO", 130), ("WHAT IT CHECKS", 0), ("RESULT", 84), ("MEASURED", 230),
                        ("SIM TIME", 70), ("", 150)):
            lb = label(text, "Caption")
            if w:
                lb.setFixedWidth(w)
            head.addWidget(lb, 0 if w else 1)
        p.body.addLayout(head)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        p.body.addLayout(self.rows)
        p.body.addStretch(1)
        p.body.addWidget(label("Runs the headless scenario harness (apex_orchestrator.demo_site: real job machine, "
                               "route graph and zones, kinematic robot) in the background - the GUI stays live. It "
                               "checks the orchestrator's logic, not Nav2; Gazebo + Nav2 runs stay command-line tools "
                               "(ROUTE_LAYOUT.md §8).", "Faint", wrap=True))
        lay.addWidget(p, 3)
        rp = Panel("Replay", "play", padding=12)
        self.replay_title = label("Run a scenario, then press Replay.", "Muted", wrap=True)
        rp.body.addWidget(self.replay_title)
        self.map = MapCanvas(overlays=False)
        rp.body.addWidget(self.map, 1)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setEnabled(False)
        self.slider.valueChanged.connect(self.frame.emit)
        self.play_btn = button("Play", None, None, "play", checkable=True)
        self.play_btn.setEnabled(False)
        self.replay_info = label("", "Faint")
        rp.body.addLayout(hbox(self.play_btn, self.slider))
        rp.body.addWidget(self.replay_info)
        lay.addWidget(rp, 2)
        self._widgets: dict[str, dict] = {}

    def set_rows(self, rows: list[ScenarioRow], busy: bool) -> None:
        _clear(self.rows)
        self._widgets = {}
        for r in rows:
            row = QFrame()
            row.setObjectName("ScRow")
            row.setStyleSheet(f"QFrame#ScRow {{ border-bottom: 1px solid {P.border}; }}")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 8, 0, 8)
            n = QLabel(r.name)
            n.setFont(mono_font(9.5))
            n.setFixedWidth(130)
            rl.addWidget(n)
            what = label(r.title, "Muted", wrap=True)
            rl.addWidget(what, 1)
            holder = QWidget()
            holder.setFixedWidth(84)
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(0, 0, 0, 0)
            if r.result:
                hl.addWidget(Badge(r.result, {"PASS": P.ok, "FAIL": P.alarm, "RUNNING": P.accent}.get(r.result)))
            else:
                hl.addWidget(label("-", "Faint"))
            hl.addStretch(1)
            rl.addWidget(holder)
            m = label(r.measured, None, wrap=True)
            m.setFixedWidth(230)
            rl.addWidget(m)
            tl = label(r.sim_time, "Muted")
            tl.setFixedWidth(70)
            rl.addWidget(tl)
            rb = button("Run", None, lambda _c=False, nm=r.name: self.run.emit(nm), "play")
            rb.setEnabled(not busy)
            pb = button("Replay", "ghost", lambda _c=False, nm=r.name: self.replay.emit(nm), "history")
            pb.setEnabled(r.result in ("PASS", "FAIL") and not busy)
            rl.addWidget(rb)
            rl.addWidget(pb)
            self.rows.addWidget(row)
            self._widgets[r.name] = {"run": rb, "replay": pb}
        self.run_all.setEnabled(not busy)


# ----------------------------------------------------------------- mock cell
class MockCellView(QWidget):
    """Live, read-only view of the simulated PLC / KUKA handshake + fault injection (simulation only)."""

    inject = Signal(str)
    clear = Signal()
    charger = Signal(bool)

    FAULTS = [("lost_part", "Part lost in the chute (unit 1)"), ("pick_fail_part", "KUKA pick fails (unit 1)"),
              ("no_ack", "PLC does not acknowledge the job"), ("agv_not_detected", "Robot not detected at the drop-off"),
              ("tray_jam", "Return tray motor stalls")]

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        hs = Panel("Cell handshake · mode D (read-only)", "plc")
        self.leds: dict[str, tuple[Led, QLabel]] = {}
        for key, text in (("connected", "PLC connected"), ("auto", "Cell in AUTO"), ("request", "Job requested"),
                          ("ack", "PLC accepted the job"), ("in_position", "Robot in position at the drop-off"),
                          ("kuka_busy", "KUKA picking"), ("load_complete", "Load complete"),
                          ("job_fault", "Cell job fault")):
            row = QHBoxLayout()
            row.setSpacing(10)
            led = Led(P.offline, 9)
            row.addWidget(led)
            lb = label(text, "Muted")
            row.addWidget(lb, 1)
            hs.body.addLayout(row)
            self.leds[key] = (led, lb)
        self.kv = {k: KeyValue(t) for k, t in (("mode", "Cell mode"), ("kuka", "KUKA"), ("program", "KRL program"),
                                                ("chute", "Parts counted in the bin"), ("fault", "Cell fault"),
                                                ("safety", "Safety (read-only)"), ("stack", "Stack light"))}
        for w in self.kv.values():
            hs.body.addWidget(w)
        hs.body.addStretch(1)
        hs.body.addWidget(label("Shows simulated cell tags only. Safety state is read-only everywhere - nothing here "
                                "can set Safety_OK or any safety I/O.", "Faint", wrap=True))
        lay.addWidget(hs, 1)
        self.fault_panel = Panel("Inject a fault", "alert", [_sim_badge()])
        for code, text in self.FAULTS:
            row = QHBoxLayout()
            c = QLabel(code)
            c.setFont(mono_font(9))
            c.setFixedWidth(150)
            row.addWidget(c)
            row.addWidget(label(text, "Muted", wrap=True), 1)
            row.addWidget(button("Inject", "danger", lambda _c=False, f=code: self.inject.emit(f)))
            self.fault_panel.body.addLayout(row)
        self.charger_btn = button("Charger broken", "chip", checkable=True)
        self.charger_btn.setToolTip("The dock does not charge: the robot must notice, re-dock, then fault")
        self.charger_btn.toggled.connect(lambda on: self.charger.emit(not on))
        self.fault_panel.body.addLayout(hbox(button("Clear faults", None, self.clear.emit, "check"),
                                             self.charger_btn, None))
        self.fault_panel.body.addWidget(label("A fault stops the job; Home shows it in red with Reset. Clear faults "
                                              "only removes the injection - the operator still resets.", "Faint",
                                              wrap=True))
        self.fault_panel.body.addStretch(1)
        lay.addWidget(self.fault_panel, 1)

    def set_led(self, key: str, on: bool, alarm: bool = False) -> None:
        led, lb = self.leds[key]
        led.set_color((P.alarm if alarm else P.ok) if on else P.offline)
        lb.setObjectName("" if on else "Muted")
        lb.style().unpolish(lb)
        lb.style().polish(lb)


# ----------------------------------------------------------------- telemetry (next to the existing Logs page)
class TelemetryPanel(Panel):
    def __init__(self, parent: QWidget | None = None):
        super().__init__("Telemetry", "network", parent=parent)
        self.setFixedWidth(400)
        self.kv = {k: KeyValue(t) for k, t in (
            ("rate", "Status updates"), ("age", "Last update"), ("step", "Job step"), ("pose", "Pose (map)"),
            ("speed", "Speed (measured)"), ("battery", "Battery"), ("odo", "Distance driven"),
            ("dock", "Dock / charging"), ("route", "Route"), ("blocked", "Blocked edges"))}
        for w in self.kv.values():
            self.body.addWidget(w)
        self.body.addWidget(label("SPEED  (m/s, last 2 min)", "Caption"))
        self.speed = Sparkline(P.accent, 120, 40, 0.0, 0.35)
        self.body.addWidget(self.speed)
        self.body.addWidget(label("BATTERY  (%)", "Caption"))
        self.battery = Sparkline(P.ok, 120, 40)
        self.body.addWidget(self.battery)
        self.body.addStretch(1)


class LogsTelemetryView(QWidget):
    def __init__(self, logs_page: QWidget | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.logs = logs_page or PlaceholderView("Logs", "Audit log, job events and the live application log.")
        if hasattr(self.logs, "root"):
            self.logs.root.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.logs, 1)
        self.tele = TelemetryPanel()
        lay.addWidget(self.tele)

    def on_show(self) -> None:
        if hasattr(self.logs, "on_show"):
            self.logs.on_show()


# ----------------------------------------------------------------- the tab
class TestingTab(QWidget):
    """Sub-views + the Simulation / Real robot switch."""

    shown = Signal()
    mode_requested = Signal(bool)                # True = simulation

    def __init__(self, logs: QWidget | None = None, sensors: QWidget | None = None, drive: QWidget | None = None,
                 robot: QWidget | None = None, parent: QWidget | None = None):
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
        self.mode.setToolTip("Restarts the station with the other link after a confirmation; blocked while a job "
                             "runs")
        self.mode.changed.connect(lambda i: self.mode_requested.emit(i == 0))
        top.addWidget(self.mode)
        lay.addLayout(top)
        self.stack = QStackedWidget()
        self.nav2 = Nav2View()
        self.scenarios = ScenarioView()
        self.cell = MockCellView()
        self.logs = LogsTelemetryView(logs)
        self.sensors = sensors or PlaceholderView("Sensors", "Lidar, camera, IMU, battery (existing page).")
        self.drive = drive or PlaceholderView("Drive & Map", "W A S D teleop and SLAM (existing page). Teleop "
                                                             "bypasses the collision monitor (⚠ RA).")
        self.robot = robot or PlaceholderView("Robot & cell", "Job, robot and cell summary (existing page).")
        for w in (self.nav2, self.scenarios, self.cell, self.logs, self.sensors, self.drive, self.robot):
            if hasattr(w, "root") and w not in (self.logs,):
                w.root.setContentsMargins(0, 0, 0, 0)
            self.stack.addWidget(w)
        lay.addWidget(self.stack, 1)
        self.nav.changed.connect(self.show_view)

    def set_mode(self, simulation: bool) -> None:
        self.mode.blockSignals(True)
        self.mode.set_index(0 if simulation else 1)
        self.mode.blockSignals(False)

    def show_view(self, i: int) -> None:
        self.nav.buttons[i].setChecked(True)
        self.stack.setCurrentIndex(i)
        w = self.stack.widget(i)
        if hasattr(w, "on_show"):
            w.on_show()
        self.shown.emit()

    def on_show(self) -> None:
        w = self.stack.currentWidget()
        if hasattr(w, "on_show"):
            w.on_show()
        self.shown.emit()
