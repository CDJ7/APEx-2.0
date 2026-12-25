"""Wires the Testing tab to the job link.

* **Nav2 & map** - manual nav tests in the built-in simulation (``LocalJobLink.test_*``): goals to zones or a
  picked point along the route graph, start pose, cancel; stop / slow zone overlay; test obstacles.
* **Scenarios** - the 7 headless Room 101 scenarios (``apex_orchestrator.demo_site``) in the background, with
  results and a replay on the map.
* **Mock cell** - live, read-only cell / KUKA tags; fault injection and a broken charger (simulation only).
* **Logs & telemetry** - the existing Logs page + live telemetry (status rate, pose, measured speed, battery).
* **Simulation / Real robot** - restarts the station with the other link after a confirmation; refused while
  a job runs or deliveries are open.

Simulation-only controls are disabled on the real robot. Nothing here writes a safety value.
"""

from __future__ import annotations

import math
import os
import sys
import time
from typing import Any, Callable

from PySide6.QtCore import QObject, QProcess, QTimer
from PySide6.QtWidgets import QApplication

from apex_station.links.base import LinkError
from apex_station.ui.bridge import run_in_background
from apex_station.ui.hmi.live_model import obstacles_for_map, route_steps
from apex_station.ui.hmi.testing import ScenarioRow, TestingTab
from apex_station.ui.hmi.tokens import P
from apex_station.ui.hmi.wait_estimate import SpeedMeter
from apex_station.ui.widgets import confirm, error

OBSTACLE_TEXT = {"box_top": "Box · top path", "barrier_top": "Barrier · top path",
                 "barrier_bottom": "Barrier · bottom path", "barrier_s2": "Barrier · Station 2 spur",
                 "barrier_left": "Barrier · left path", "wall_test": "Wall · bottom (stop test)"}
TEST_STATE = {"ready": "Ready - pick a goal", "undocking": "Undocking", "running": "Driving",
              "reached": "Goal reached", "blocked": "Blocked - no progress for 20 s", "failed": "Failed",
              "cancelled": "Cancelled", "pose set": "Start pose set", "": "-"}
OPEN_JOB = ["Pending", "Approved", "Queued", "Loading", "InTransit", "Delivered"]


def restart_command(link: str) -> tuple[str, list[str]]:
    """The command line that restarts this station with ``--link <link>`` (other arguments kept)."""
    argv = list(getattr(sys, "orig_argv", []) or [sys.executable, *sys.argv])
    prog, args = argv[0], argv[1:]
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        if a == "--link":
            skip = True
            continue
        if a.startswith("--link="):
            continue
        out.append(a)
    return prog, out + ["--link", link]


class TestingController(QObject):
    def __init__(self, ctx: Any, tab: TestingTab, notify: Callable[[str, str], None],
                 restart: Callable[[str], None] | None = None):
        super().__init__(tab)
        self.ctx, self.tab, self.notify = ctx, tab, notify
        self.core = ctx.core
        self.link = ctx.core.link
        self.sim = hasattr(self.link, "test_begin")
        self.restart = restart or self._restart
        self.pick: tuple[float, float] | None = None
        self.speed = SpeedMeter()
        self._status_n, self._rate_t0, self._rate = 0, time.monotonic(), 0.0
        self._last_st: dict = {}
        self._last_map = 0.0
        self._last_sample = 0.0
        self.scen_rows: list[ScenarioRow] = []
        self.scen_runs: dict[str, Any] = {}
        self._scen_busy = False
        self._replay: list[dict] = []

        n, sc, cell = tab.nav2, tab.scenarios, tab.cell
        tab.set_mode(self.core.simulation)
        tab.mode_requested.connect(self.request_mode)
        n.set_real(not self.sim)
        cell.fault_panel.setEnabled(self.sim)
        sc.setEnabled(True)
        self.refresh_site()
        n.map.pointClicked.connect(self._picked)
        n.test_toggled.connect(self.toggle_test)
        n.goto_zone.connect(self.goto_zone)
        n.goto_point.connect(self.goto_point)
        n.set_pose.connect(self.set_pose)
        n.cancel.connect(lambda: self._call(self.link.test_cancel))
        n.obstacle_toggled.connect(self.toggle_obstacle)
        n.place_box.connect(self.place_box)
        n.clear_obstacles.connect(self.clear_obstacles)
        n.ov_path.toggled.connect(lambda on: n.map.set_layer_visible("path", on))
        n.ov_zones.toggled.connect(lambda _on: self._update_nav(self._last_st))
        cell.inject.connect(self.inject)
        cell.clear.connect(lambda: self._call(self.link.clear_faults, "Fault injection cleared"))
        cell.charger.connect(lambda ok: self._call(lambda: self.link.set_charger(ok),
                                                   "Charger OK" if ok else "Charger broken (simulation)"))
        sc.run.connect(self.run_scenarios)
        sc.replay.connect(self.show_replay)
        sc.frame.connect(self._replay_frame)
        sc.play_btn.toggled.connect(self._play)
        self._play_timer = QTimer(self)
        self._play_timer.timeout.connect(self._play_step)
        self._init_scenarios()
        ctx.bridge.job_status.connect(self._on_status)
        tab.shown.connect(lambda: self._on_status(self.core.status(), force=True))

    # ------------------------------------------------------------------ helpers
    def _call(self, fn, ok_text: str = "") -> Any:
        try:
            out = fn()
        except (LinkError, AttributeError) as exc:
            self.notify("warning", str(exc) or "Not available on this link")
            return None
        self._refresh()
        if ok_text:
            self.notify("info", ok_text)
        return out

    def _refresh(self) -> None:
        """Ask the link for a fresh status (built-in simulation) so the screen shows the change at once."""
        push = getattr(self.link, "publish_status", None)
        if push:
            try:
                push()
            except Exception:  # noqa: BLE001 - only a display refresh
                pass

    def refresh_site(self) -> None:
        """Zone goal buttons and obstacle chips from the current site (also after station editing)."""
        site = self.tab.nav2.map.site
        self.tab.nav2.set_zones([(z.name, z.label.split(" (")[0], z.color) for z in site.zones.values()])
        names = self.link.obstacle_names() if self.sim else []
        self.tab.nav2.set_obstacle_names([(nm, OBSTACLE_TEXT.get(nm, nm.replace("_", " "))) for nm in names
                                          if not nm.startswith("picked_box_")])

    # ------------------------------------------------------------------ status
    def _on_status(self, st: dict, force: bool = False) -> None:
        self._status_n += 1
        now = time.monotonic()
        if now - self._rate_t0 >= 2.0:
            self._rate = self._status_n / (now - self._rate_t0)
            self._status_n, self._rate_t0 = 0, now
        self._last_st = st or {}
        robot = self._last_st.get("robot") or {}
        if "x" in robot:
            self.speed.update(float(robot["x"]), float(robot["y"]), now)
        if now - self._last_sample >= 1.0:              # trend lines collect even while hidden (last 2 min)
            self._last_sample = now
            tele = self.tab.logs.tele
            tele.speed.add(self._speed_mps())
            bat = robot.get("battery")
            if isinstance(bat, (int, float)):
                tele.battery.add(bat)
        if not self.tab.isVisible() or (not force and now - self._last_map < 0.1):
            return
        self._last_map = now
        i = self.tab.stack.currentIndex()
        if i == 0:
            self._update_nav(self._last_st)
        elif i == 2:
            self._update_cell(self._last_st)
        elif i == 3:
            self._update_tele(self._last_st)

    def _update_nav(self, st: dict) -> None:
        n = self.tab.nav2
        robot, job, test = st.get("robot") or {}, st.get("job") or {}, st.get("test") or {}
        if "x" in robot:
            n.map.set_robot(float(robot["x"]), float(robot["y"]), float(robot.get("yaw", 0.0)))
            n.map.set_safety_zones((float(robot["x"]), float(robot["y"]), float(robot.get("yaw", 0.0)))
                                   if n.ov_zones.isChecked() and self.core.simulation else None)
        route = [tuple(p) for p in job.get("route_xy") or []]
        n.map.set_path(route if n.ov_path.isChecked() else [])
        n.map.set_blocked({e: "blocked" for e in job.get("blocked_edges") or {}})
        n.map.set_obstacles(obstacles_for_map(self.link) if self.sim else [])
        idle = job.get("step") == "IDLE" and not job.get("queue")
        n.set_test_active(bool(test.get("active")), idle and self.sim)
        state = TEST_STATE.get(test.get("state", ""), test.get("state", ""))
        if test.get("state") == "running" and test.get("left_m"):
            state += f" · {test['left_m']:.1f} m left"
        waiting = len(job.get("queue") or [])
        if test.get("active") and waiting:
            state += f" · {waiting} order(s) wait for the test to end"
        n.state.set(state if test.get("active") else ("Job running - manual tests need an idle robot"
                                                     if not idle else "Start a manual test"),
                    {"blocked": P.alarm, "reached": P.ok}.get(test.get("state", ""), None))
        gap = test.get("stop_gap")
        n.gap.set(f"{gap * 100:.0f} cm from the obstacle" if isinstance(gap, (int, float)) else "-")
        for name, b in n.obs_buttons.items():
            b.blockSignals(True)
            b.setChecked(name in (getattr(self.link, "obstacles", []) or []))
            b.blockSignals(False)

    def _update_cell(self, st: dict) -> None:
        c, cell, arm, job = self.tab.cell, st.get("cell") or {}, st.get("arm") or {}, st.get("job") or {}
        step = job.get("step", "")
        c.set_led("connected", bool(cell.get("connected")))
        c.set_led("auto", cell.get("mode_name") == "AUTO")
        c.set_led("request", step not in ("", "IDLE", "FAULT") and bool(job.get("job_id")))
        c.set_led("ack", step in ("UNDOCKING", "NAV_TO_TRANSFER", "FINAL_APPROACH", "WAIT_IN_POSITION", "LOADING"))
        c.set_led("in_position", step == "LOADING")
        c.set_led("kuka_busy", bool(arm.get("busy")))
        c.set_led("load_complete", bool(cell.get("load_complete")))
        c.set_led("job_fault", bool(cell.get("job_fault")), alarm=True)
        c.kv["mode"].set(cell.get("mode_name") or "-")
        c.kv["kuka"].set("Fault" if arm.get("fault") else "Busy" if arm.get("busy") else
                         "Ready" if arm.get("ready") else "Not ready", P.alarm if arm.get("fault") else None)
        c.kv["program"].set(str(arm.get("program_no") or "-"))
        c.kv["chute"].set(f"{cell.get('chute_count', 0)} of {job.get('expected', 0)}" if job.get("expected")
                          else str(cell.get("chute_count", 0)))
        code = cell.get("fault_code") or 0
        c.kv["fault"].set(f"{code} · {cell.get('fault_text')}" if code else "None", P.alarm if code else None)
        c.kv["safety"].set(("OK" if cell.get("safety_ok") else "NOT OK") +
                           (" (simulated cell)" if cell.get("safety_simulated") else ""),
                           None if cell.get("safety_ok") else P.alarm)
        stack = cell.get("stack") or {}
        c.kv["stack"].set(" ".join(k for k in ("red", "amber", "green") if stack.get(k)) or "off")

    def _update_tele(self, st: dict) -> None:
        t = self.tab.logs.tele
        robot, job = st.get("robot") or {}, st.get("job") or {}
        scale = self._scale()
        v = self._speed_mps()
        t.kv["rate"].set(f"{self._rate:.1f} /s")
        t.kv["age"].set("live" if st.get("connected") else "no status")
        t.kv["step"].set(job.get("step") or "-")
        if "x" in robot:
            t.kv["pose"].set(f"x {robot['x']:.2f}  y {robot['y']:.2f}  {math.degrees(robot.get('yaw', 0)):.0f}°")
        t.kv["speed"].set(f"{v:.2f} m/s" + (f"  (sim ×{scale:g})" if scale != 1 else ""))
        bat = robot.get("battery")
        t.kv["battery"].set(f"{bat:.1f} %" if isinstance(bat, (int, float)) else "-")
        t.kv["odo"].set(f"{st.get('odometer', 0):.1f} m" if "odometer" in st else "-")
        t.kv["dock"].set(("docked" if robot.get("docked") else "off the dock") +
                         (" · charging" if robot.get("charging") else ""))
        t.kv["route"].set(route_steps(job.get("route") or "") or "-")
        t.kv["blocked"].set(", ".join(job.get("blocked_edges") or {}) or "none")

    def _scale(self) -> float:
        return float(getattr(self.link, "time_scale", 1.0) or 1.0) if self.core.simulation else 1.0

    def _speed_mps(self) -> float:
        """Measured speed in robot metres per second (the simulation runs ``time_scale`` × faster)."""
        return (self.speed.value or 0.0) / self._scale()

    # ------------------------------------------------------------------ Nav2 & map actions
    def _picked(self, x: float, y: float) -> None:
        self.pick = (x, y)
        self.tab.nav2.map.set_pick(self.pick)
        self.tab.nav2.point.setText(f"Picked point: x {x:.2f}  y {y:.2f}")

    def toggle_test(self, on: bool) -> None:
        if on:
            try:
                self.link.test_begin()
            except (LinkError, AttributeError) as exc:
                self.notify("warning", str(exc) or "Manual tests need the built-in simulation")
                n = self.tab.nav2
                n.test_btn.blockSignals(True)
                n.test_btn.setChecked(False)
                n.test_btn.blockSignals(False)
                return
            self._refresh()
            self.notify("info", "Manual test: the job machine is paused - orders wait until you end the test")
        else:
            self._call(self.link.test_end, "Manual test ended - the robot returns to normal operation")
        self._on_status(self.core.status(), force=True)

    def goto_zone(self, zone: str) -> None:
        z = self.tab.nav2.map.site.zones.get(zone)
        if z is None:
            return
        length = self._call(lambda: self.link.test_goto(*z.stop))
        if length is not None:
            self.notify("info", f"Driving to {z.label.split(' (')[0]} · {length:.1f} m along the route graph")

    def _yaw_at(self, x: float, y: float) -> float:
        """Heading along the nearest route edge (for a picked goal / start pose)."""
        site = self.tab.nav2.map.site
        best, yaw = 1e9, 0.0
        for a, b in site.edges.values():
            (ax, ay), (bx, by) = site.nodes[a], site.nodes[b]
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy or 1e-9
            u = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / L2))
            d = math.hypot(ax + u * dx - x, ay + u * dy - y)
            if d < best:
                best, yaw = d, math.atan2(dy, dx)
        return yaw

    def goto_point(self) -> None:
        if not self.pick:
            self.notify("info", "Double-click the map to pick a point first")
            return
        x, y = self.pick
        length = self._call(lambda: self.link.test_goto(x, y, self._yaw_at(x, y)))
        if length is not None:
            self.notify("info", f"Driving to ({x:.2f}, {y:.2f}) · {length:.1f} m along the route graph")

    def set_pose(self) -> None:
        if not self.pick:
            self.notify("info", "Double-click the map to pick a point first")
            return
        site = self.tab.nav2.map.site
        x, y = self.pick
        if site.in_keepout(x, y):
            self.notify("warning", "That point is inside the FlexBase keepout")
            return
        self._call(lambda: self.link.test_set_pose(x, y, self._yaw_at(x, y)), "Start pose set")

    def toggle_obstacle(self, name: str, on: bool) -> None:
        cur = list(getattr(self.link, "obstacles", []) or [])
        new = sorted(set(cur) | {name}) if on else [n for n in cur if n != name]
        self._call(lambda: self.link.set_obstacles(new))
        self._on_status(self.core.status(), force=True)

    def place_box(self) -> None:
        if not self.pick:
            self.notify("info", "Double-click the map to pick a point first")
            return
        name = self._call(lambda: self.link.place_box(*self.pick))
        if name:
            self.notify("info", "Test box placed (this session only)")
        self._on_status(self.core.status(), force=True)

    def clear_obstacles(self) -> None:
        self._call(lambda: self.link.set_obstacles([]), "Test obstacles removed")
        self._on_status(self.core.status(), force=True)

    def inject(self, name: str) -> None:
        value: Any = 1 if name in ("lost_part", "pick_fail_part") else True
        self._call(lambda: self.link.inject_fault(name, value), f"Injected: {name} (simulation)")

    # ------------------------------------------------------------------ scenarios
    def _init_scenarios(self) -> None:
        try:
            from apex_orchestrator import demo_site
        except Exception:  # noqa: BLE001 - shown in the view
            self.tab.scenarios.replay_title.setText("Scenario harness not found (apex_orchestrator).")
            return
        self.scen_rows = [ScenarioRow(s.name, s.title) for s in demo_site.SCENARIOS]
        self.tab.scenarios.set_rows(self.scen_rows, False)

    def run_scenarios(self, name: str) -> None:
        if self._scen_busy:
            return
        from apex_orchestrator import demo_site
        todo = [r for r in self.scen_rows if not name or r.name == name]
        for r in todo:
            r.result, r.measured, r.sim_time = "RUNNING", "", ""
        self._scen_busy = True
        self.tab.scenarios.set_rows(self.scen_rows, True)

        def work() -> list:
            import copy
            out = []
            for r in todo:
                sc = copy.deepcopy(next(s for s in demo_site.SCENARIOS if s.name == r.name))
                demo_site.run(sc, record=True)
                out.append(sc)
            return out

        def done(runs: list) -> None:
            self._scen_busy = False
            for sc in runs:
                self.scen_runs[sc.name] = sc
                r = next(x for x in self.scen_rows if x.name == sc.name)
                res = sc.result
                r.result = "PASS" if res["pass"] else "FAIL"
                r.sim_time = f"{res['sim_time_s']:.0f} s"
                bits = []
                if res["delivered"]:
                    bits.append(f"{res['delivered']} delivered")
                if res["reroutes"]:
                    bits.append(f"{res['reroutes']} reroute(s)")
                if res["fault"]:
                    bits.append(res["fault"])
                if res.get("returned"):
                    at = ", ".join(res.get("returned_at") or [])
                    bits.append(f"{res['returned']} damaged back at {at.replace('dropoff', 'drop-off')}")
                if res["charging_checked"]:
                    bits.append("charging ✓")
                if res["stop_gaps_m"]:
                    bits.append("stop " + ", ".join(f"{g * 100:.0f}" for g in res["stop_gaps_m"][:3]) + " cm")
                r.measured = " · ".join(bits)
            self.tab.scenarios.set_rows(self.scen_rows, False)
            ok = sum(1 for sc in runs if sc.result["pass"])
            self.notify("success" if ok == len(runs) else "warning", f"Scenarios: {ok} / {len(runs)} pass")

        def fail(msg: str) -> None:
            self._scen_busy = False
            for r in todo:
                r.result = "FAIL"
                r.measured = msg[:80]
            self.tab.scenarios.set_rows(self.scen_rows, False)
            error(self.tab, "Scenario run failed", msg)

        run_in_background(work, done, fail)

    def show_replay(self, name: str) -> None:
        sc = self.scen_runs.get(name)
        if not sc or not sc.frames:
            return
        v = self.tab.scenarios
        self._replay = sc.frames
        self._replay_obstacles = [{"x": (b.xmin + b.xmax) / 2, "y": (b.ymin + b.ymax) / 2, "kind": "static",
                                   "size": (b.xmax - b.xmin, b.ymax - b.ymin), "label": n.replace("_", " ")}
                                  for n in sc.obstacles for b in [self._barrier(n)] if b is not None]
        v.replay_title.setText(f"{sc.name}: {sc.title} - {'PASS' if sc.result['pass'] else 'FAIL'}")
        v.slider.setEnabled(True)
        v.play_btn.setEnabled(True)
        v.slider.setRange(0, len(self._replay) - 1)
        v.slider.setValue(0)
        self._replay_frame(0)

    def _barrier(self, name: str):
        table = getattr(getattr(self.link, "site", None), "obstacles", {}) or {}
        if name in table:
            return table[name]
        try:
            from apex_orchestrator.site_setup import load_site
            return load_site("room101").obstacles.get(name)
        except Exception:  # noqa: BLE001
            return None

    def _replay_frame(self, i: int) -> None:
        if not self._replay:
            return
        f = self._replay[max(0, min(i, len(self._replay) - 1))]
        m = self.tab.scenarios.map
        m.set_robot(f["x"], f["y"], f["yaw"])
        m.set_path([tuple(p) for p in f["route"]] if f["route"] else [])
        m.set_blocked({e: "blocked" for e in f["blocked"]})
        obs = list(self._replay_obstacles)
        if f.get("person"):
            obs.append({"x": f["person"][0], "y": f["person"][1], "kind": "person", "label": "Person"})
        m.set_obstacles(obs)
        self.tab.scenarios.replay_info.setText(f"t = {f['t']:.0f} s · {f['step']}"
                                               + (f" · {f['counted']} part(s) on board" if f["counted"] else ""))

    def _play(self, on: bool) -> None:
        if on:
            self._play_timer.start(60)
        else:
            self._play_timer.stop()

    def _play_step(self) -> None:
        s = self.tab.scenarios.slider
        if s.value() >= s.maximum():
            self.tab.scenarios.play_btn.setChecked(False)
            return
        s.setValue(s.value() + 1)

    # ------------------------------------------------------------------ simulation / real robot
    def busy_reason(self) -> str:
        job = (self.core.status().get("job") or {})
        if job.get("step") not in (None, "", "IDLE") or job.get("queue"):
            return "a job is running"
        if (self.core.status().get("test") or {}).get("active"):
            return "a manual test is running"
        n = len(self.core.orders.list(status=OPEN_JOB, limit=50))
        return f"{n} order(s) are still open (waiting, with the robot or waiting for a receipt)" if n else ""

    def request_mode(self, simulation: bool) -> None:
        if simulation == self.core.simulation:
            return
        target = "sim" if simulation else "ros"
        why = self.busy_reason()
        if why:
            self.tab.set_mode(self.core.simulation)
            self.notify("warning", f"Mode not changed: {why}. Finish it first.")
            return
        text = ("Switch to the <b>real robot</b>? The station restarts and connects to apex_orchestrator over "
                "ROS 2 (apex.launch.py must be running)." if not simulation else
                "Switch to the <b>built-in simulation</b>? The station restarts; nothing is sent to the real "
                "robot or cell.")
        if not confirm(self.tab, "Change mode", text, danger=not simulation):
            self.tab.set_mode(self.core.simulation)
            return
        self.restart(target)

    def _restart(self, link: str) -> None:
        prog, args = restart_command(link)
        if not QProcess.startDetached(prog, args, os.getcwd()):
            error(self.tab, "Restart failed", f"Could not start: {prog} {' '.join(args)}")
            self.tab.set_mode(self.core.simulation)
            return
        QApplication.instance().quit()
