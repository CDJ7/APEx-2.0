"""Built-in simulation link: the whole APEx job loop inside the station process.

Runs the **real** :class:`apex_orchestrator.job_machine.JobMachine`, the **real**
:class:`apex_cell_sim.cell_model.CellModel` (same PLC tags, handshake and fault codes as the
FlexBase) behind the **real** allow-listed :class:`apex_plc_bridge.client.PlcClient`, and the
kinematic TurtleBot stand-in, on a background thread. Nothing here needs ROS, so the station
HMI can be developed, demonstrated and tested on any computer (Windows included).

The site is the Room 101 route graph + zones by default (stations 1-3, drop-off, dock - the same
files the real robot uses, map frame = room frame); ``site="lab"`` gives the original lab.yaml loop.

Simulation-only extras (shown in the GUI's *Simulation* panel only in this mode): inject a
cell fault, place test obstacles (``maps/apex_lab/scenarios.yaml``), break the charger, and **manual nav
tests** (Testing tab): while one runs the job machine is paused - only allowed when it is idle with an empty
queue, so the cell has no job (no heartbeat watchdog) - and orders sent meanwhile wait until the test ends.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from typing import Any

from apex_station.paths import ensure_apex_packages

ensure_apex_packages()

from apex_bringup.paths import config_file  # noqa: E402
from apex_cell_sim.cell_model import CellModel, CellTiming, FaultInjection  # noqa: E402
from apex_orchestrator.config import load_job_config  # noqa: E402
from apex_orchestrator.job_machine import Job, JobMachine, OrderLine  # noqa: E402
from apex_orchestrator.sim_nav import KinematicNav  # noqa: E402
from apex_orchestrator.site_setup import load_site  # noqa: E402
from apex_plc_bridge.client import InProcessBackend, PlcClient  # noqa: E402
from apex_plc_bridge.tags import TagSpec  # noqa: E402
from apex_tilt.port import InProcessTilt  # noqa: E402

from apex_station.links.base import (  # noqa: E402
    CELL_MODES, KUKA_MODES, EventCallback, JobLink, LinkError, StatusCallback, empty_status,
)

log = logging.getLogger("station.link.sim")

CHARGE_PCT_PER_S = 0.25          # simulated charging on the dock
STOP_DISTANCE_M = 0.20           # the 20 cm stop rule (job_timeouts / collision monitor on the robot)


class LocalJobLink(JobLink):
    mode = "sim"

    def __init__(self, time_scale: float = 4.0, timing: CellTiming | None = None, period_s: float = 0.05,
                 site: str = "room101", receipt_mode: str | None = None):
        self.spec = TagSpec.load(config_file("plc_tags.yaml"))
        timeouts, policy, router_cfg = load_job_config(config_file("job_timeouts.yaml"))
        if receipt_mode:
            policy.receipt_mode = receipt_mode
        self.site = load_site(site, router_cfg)
        self.cell = CellModel(self.spec, "D", timing or CellTiming(), FaultInjection())
        self.plc = PlcClient(self.spec, InProcessBackend(self.cell))
        self.plc.connect()
        dx, dy, dyaw = self.site.dock_pose
        self.nav = KinematicNav(dx, dy, dyaw, dock_xy=(dx, dy), staging_xy=self.site.staging,
                                stop_distance=STOP_DISTANCE_M if site == "room101" else 0.0, charge_per_s=0.0)
        self.poses = dict(self.site.poses)
        self.tilt = InProcessTilt()          # the motorised return tray on the robot (simulated)
        self.machine = JobMachine(self.nav, self.plc, self.site.router, self.poses, timeouts, policy,
                                  on_event=self._on_machine_event, tilt=self.tilt, in_zone=self.site.in_zone,
                                  return_bin=self.site.return_is_bin)
        self.time_scale = float(time_scale)
        self.period_s = period_s
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._t0 = time.monotonic()
        self._last_now = 0.0
        self._next_job_id = 1
        self._on_event: EventCallback = lambda k, j, d: None
        self._on_status: StatusCallback = lambda s: None
        self._status = empty_status(self.mode)
        self.obstacles: list[str] = []
        self._test = False                    # manual nav test running (job machine paused)
        self._test_goal: tuple[float, float, float] | None = None
        self._test_route: list[list[float]] = []
        self._test_pending: tuple[list, tuple[float, float, float]] | None = None   # route after undocking
        self._test_state = ""

    # ------------------------------------------------------------------ lifecycle
    def start(self, on_event: EventCallback, on_status: StatusCallback) -> None:
        self._on_event, self._on_status = on_event, on_status
        self._thread = threading.Thread(target=self._run, name="sim-link", daemon=True)
        self._thread.start()
        log.info("built-in simulation started (time x%.1f)", self.time_scale)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def now(self) -> float:
        return (time.monotonic() - self._t0) * self.time_scale

    def step(self, now: float) -> None:
        """Advance the simulation to ``now`` (simulated seconds). Called by the thread, or by tests."""
        with self._lock:
            dt = max(0.0, now - self._last_now)
            self._last_now = now
            self.cell.tick(now)
            self.nav.update(now)
            if self.nav.is_charging():
                self.nav.battery = min(100.0, self.nav.battery + CHARGE_PCT_PER_S * dt)
            self.tilt.update(now, moving=self.nav.status().value == "running")
            if self._test:
                self._test_tick()
            else:
                self.machine.tick(now)
            self._status = self._snapshot()
        self._on_status(self._status)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.step(self.now())
            except Exception:  # noqa: BLE001 - keep the simulation alive, the log shows the problem
                log.exception("simulation step failed")
            self._stop.wait(self.period_s)

    @property
    def connected(self) -> bool:
        return self._last_now > 0           # the simulation has run at least one step

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._status

    def publish_status(self) -> None:
        """Push a fresh snapshot now (the HMI calls it after a test button so the screen does not wait a tick)."""
        with self._lock:
            self._status = self._snapshot()
        self._on_status(self._status)

    # ------------------------------------------------------------------ requests
    def _call(self, fn, *args):
        with self._lock:
            try:
                return fn(*args)
            except (ValueError, RuntimeError, KeyError) as exc:
                raise LinkError(str(exc)) from exc

    def submit(self, order_id: int, destination: str, lines: list[tuple[str, int, int]]) -> int:
        with self._lock:
            job_id = self._next_job_id
            job = Job(job_id, int(order_id), destination, [OrderLine(pn, int(code), int(q)) for pn, code, q in lines])
            self._call(self.machine.submit, job)
            self._next_job_id += 1
            return job_id

    def confirm_receipt(self, job_id: int, lines: list[dict[str, int]]) -> None:
        self._call(self.machine.confirm_receipt, int(job_id), lines)

    def confirm_return(self, job_id: int, count: int) -> None:
        self._call(self.machine.confirm_return, int(job_id), int(count))

    def resolve_shortfall(self, job_id: int, action: str) -> None:
        self._call(self.machine.resolve_shortfall, int(job_id), action)

    def operator(self, action: str, who: str, job_id: int = 0) -> None:
        fns = {"stop": lambda: self.machine.stop(who), "reset": lambda: self.machine.reset_fault(who),
               "resume": lambda: self.machine.resume(who), "cancel": lambda: self.machine.cancel(int(job_id)),
               "tray_home": lambda: self.machine.tray_home(who)}
        if action not in fns:
            raise LinkError(f"unknown operator action {action!r}")
        self._call(fns[action])

    # ------------------------------------------------------------------ simulation-only controls
    def inject_fault(self, name: str, value: Any) -> None:
        """``no_ack`` / ``agv_not_detected`` (bool), ``pick_fail_part`` / ``lost_part`` (unit number or None),
        ``tray_jam`` (bool: the return tray's motor stalls)."""
        with self._lock:
            if name == "tray_jam":
                self.tilt.ctrl.backend.jam = bool(value)
                log.warning("SIM fault injection: tray_jam = %r", value)
                return
            if not hasattr(self.cell.faults, name):
                raise LinkError(f"unknown fault {name!r}")
            setattr(self.cell.faults, name, value)
        log.warning("SIM fault injection: %s = %r", name, value)

    def clear_faults(self) -> None:
        with self._lock:
            self.cell.faults = FaultInjection()
            self.tilt.ctrl.backend.jam = False
            self.nav.charger_ok = True

    def set_charger(self, ok: bool) -> None:
        """Simulate a dock that does not charge (the robot must notice, re-dock, then fault)."""
        with self._lock:
            self.nav.charger_ok = bool(ok)

    def obstacle_names(self) -> list[str]:
        return sorted(self.site.obstacles)

    def set_obstacles(self, names: list[str]) -> None:
        """Place test obstacles (``scenarios.yaml``, e.g. ``barrier_top``) in the simulated room."""
        with self._lock:
            unknown = set(names) - set(self.site.obstacles)
            if unknown:
                raise LinkError(f"unknown obstacles {sorted(unknown)}")
            self.obstacles = list(names)
            self.nav.barriers = self.site.barriers(self.obstacles)
        log.warning("SIM obstacles: %s", self.obstacles or "none")

    def place_box(self, x: float, y: float, size: float = 0.40) -> str:
        """Add a test box at (x, y) for this session (not written to scenarios.yaml). Returns its name."""
        from apex_orchestrator.sim_nav import Barrier
        with self._lock:
            n = 1 + sum(1 for k in self.site.obstacles if k.startswith("picked_box_"))
            name = f"picked_box_{n}"
            h = size / 2
            self.site.obstacles[name] = Barrier(name, x - h, x + h, y - h, y + h)
            if math.hypot(x - self.nav.x, y - self.nav.y) < self.nav.radius + h:
                del self.site.obstacles[name]
                raise LinkError("That is where the robot is - pick another point")
        self.set_obstacles(self.obstacles + [name])
        return name

    # ------------------------------------------------------------------ manual nav tests (Testing tab)
    def test_begin(self) -> None:
        """Pause the job machine for manual goals. Only when it is idle with nothing queued."""
        with self._lock:
            if self._test:
                return
            if self.machine.step.value != "IDLE" or self.machine.queue:
                raise LinkError("A job is running or queued - manual tests need an idle robot")
            self._test, self._test_state = True, "ready"
        log.warning("SIM manual nav test started (job machine paused)")

    def test_end(self) -> None:
        with self._lock:
            if not self._test:
                return
            self.nav.cancel()
            self._test, self._test_goal, self._test_route, self._test_pending = False, None, [], None
            self._test_state = ""
        log.warning("SIM manual nav test ended (job machine resumed)")

    def test_goto(self, x: float, y: float, yaw: float) -> float:
        """Drive to (x, y, yaw) along the route graph (as a job would). Returns the route length (m)."""
        with self._lock:
            if not self._test:
                raise LinkError("Start a manual test first")
            routes = self.site.router.candidates(self.nav.pose()[:2] if not self.nav.is_docked()
                                                 else self.site.staging, (x, y), self._last_now)
            if not routes:
                raise LinkError("No route to that point (blocked or off the route graph)")
            way = [tuple(p) for p in routes[0].waypoints]
            self._test_goal = (x, y, yaw)
            self._test_route = [list(p) for p in way] + [[x, y]]
            self.nav.cancel()
            if self.nav.is_docked():
                self._test_pending = (way, (x, y, yaw))
                self.nav.start_undock()
                self._test_state = "undocking"
            else:
                self.nav.start_route(way, (x, y, yaw))
                self._test_state = "running"
            return float(routes[0].length)

    def test_cancel(self) -> None:
        with self._lock:
            self.nav.cancel()
            self._test_pending, self._test_route = None, []
            self._test_state = "cancelled" if self._test else ""

    def test_set_pose(self, x: float, y: float, yaw: float) -> None:
        """Put the simulated robot at a pose (like Nav2's "2D pose estimate"); not while it moves."""
        with self._lock:
            if not self._test:
                raise LinkError("Start a manual test first")
            if self.nav.status().value == "running":
                raise LinkError("The robot is moving - cancel the goal first")
            self.nav.x, self.nav.y, self.nav.yaw = float(x), float(y), float(yaw)
            self.nav.docked = False
            self._test_state = "pose set"

    def _test_tick(self) -> None:
        st = self.nav.status().value
        if self._test_pending and st == "succeeded":            # undocked: now drive the route
            way, goal = self._test_pending
            self._test_pending = None
            self.nav.start_route(way, goal)
            self._test_state = "running"
            return
        if self._test_state in ("running", "undocking"):
            self._test_state = {"succeeded": "reached" if not self._test_pending else "undocking",
                                "blocked": "blocked", "failed": "failed"}.get(st, self._test_state)

    def _test_snapshot(self) -> dict[str, Any]:
        x, y, _ = self.nav.pose()
        left = 0.0
        if self._test_state == "running" and self._test_route:
            pts = [(x, y)] + [tuple(p) for p in self.nav._path]
            left = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
        return {"active": self._test, "state": self._test_state, "goal": list(self._test_goal or []),
                "left_m": round(left, 2), "stop_gap": self.nav.stop_gap}

    # ------------------------------------------------------------------ internals
    def _on_machine_event(self, kind: str, job: Job | None, data: dict[str, Any]) -> None:
        try:
            self._on_event(kind, job.job_id if job else 0, dict(data))
        except Exception:  # noqa: BLE001 - a booking problem must not stop the simulation
            log.exception("event handler failed for %s", kind)

    def _snapshot(self) -> dict[str, Any]:
        s = self.machine.snapshot()
        t = self.machine.tags
        x, y, yaw = self.nav.pose()
        code = int(t.get("Fault_Code", 0))
        if self._test:                                           # the map shows the manual route
            s = dict(s, route_xy=[list(p) for p in self._test_route] if self._test_state in
                     ("running", "undocking") else [], route="manual test")
        return {
            "test": self._test_snapshot(), "odometer": round(self.nav.odometer, 2),
            "mode": self.mode, "connected": True,
            "job": {"step": s["step"], "since_s": s["since_s"], "job_id": s["job_id"], "destination": s["destination"],
                    "expected": s["expected"], "counted": s["counted"], "queue": s["queue"],
                    "fault_code": s["fault_code"], "fault_text": s["fault_text"], "route": s["route"],
                    "route_xy": s["route_xy"], "blocked_xy": s["blocked_xy"], "not_loaded": s["not_loaded"],
                    "blocked_edges": s.get("blocked_edges", {})},
            "robot": {"x": x, "y": y, "yaw": yaw, "battery": self.nav.battery_pct(), "docked": self.nav.is_docked(),
                      "charging": self.nav.is_charging(),
                      "tray": self.tilt.state(), "tray_fault": self.tilt.fault_text()},
            "cell": {"connected": bool(t), "backend": "sim", "mode": int(t.get("Cell_Mode", 0)),
                     "mode_name": CELL_MODES.get(int(t.get("Cell_Mode", 0)), "?"),
                     "safety_ok": bool(t.get("Safety_OK")), "safety_simulated": bool(t.get("Safety_Simulated")),
                     "transfer_mode": int(t.get("Transfer_Mode", 0)), "chute_count": int(t.get("Chute_PartCount", 0)),
                     "load_complete": bool(t.get("Load_Complete")), "job_fault": bool(t.get("Job_Fault")),
                     "fault_code": code, "fault_text": self.spec.fault_text(code),
                     "stack": {"red": bool(t.get("StackLight_Red")), "amber": bool(t.get("StackLight_Amber")),
                               "green": bool(t.get("StackLight_Green"))}},
            "arm": {"mode": int(t.get("KUKA_Mode", 0)), "mode_name": KUKA_MODES.get(int(t.get("KUKA_Mode", 0)), ""),
                    "ready": bool(t.get("KUKA_Ready")), "busy": bool(t.get("KUKA_Busy")),
                    "fault": bool(t.get("KUKA_Fault")), "program_no": int(t.get("KUKA_ProgramNo", 0))},
        }
