"""Feeds the Home tab from the live station: status snapshots, job events and the order database.

Threading: the job link publishes on a background thread; :class:`~apex_station.ui.bridge.QtBridge` delivers
it to the GUI thread as queued signals, so this class only ever runs on the GUI thread. The snapshot arrives
up to 20 times a second in simulation - the map is updated at most 10 Hz, panels / queue once a second, and
database reads are small indexed queries.
"""

from __future__ import annotations

import logging
import math
import time
from datetime import datetime
from typing import Any, Callable

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QInputDialog

from apex_station.core.states import OrderStatus
from apex_station.ui.bridge import run_in_background
from apex_station.ui.hmi.home import HomeTab, QueueItem
from apex_station.ui.hmi.live_model import (
    alarms, obstacle_cause, obstacles_for_map, reroute_text, return_place, robot_text, route_steps,
)
from apex_station.ui.hmi.wait_estimate import (
    QueueEntry, SpeedMeter, WaitModel, estimate_queue, history_factor, path_remaining, polyline_length,
)

log = logging.getLogger("station.hmi.home")

STALE_S = 3.0                  # no snapshot for this long -> link shown as lost
OPEN = [OrderStatus.PENDING.value, OrderStatus.APPROVED.value, OrderStatus.QUEUED.value,
        OrderStatus.LOADING.value, OrderStatus.IN_TRANSIT.value]


class HomeController(QObject):
    """Owns no widgets; reads ``ctx`` (core, bridge, cfg) and writes into a :class:`HomeTab`."""

    def __init__(self, ctx: Any, tab: HomeTab, open_receive: Callable[[], None],
                 notify: Callable[[str, str], None] | None = None, on_alarms: Callable[[list], None] | None = None):
        super().__init__(tab)
        self.ctx, self.tab, self.open_receive = ctx, tab, open_receive
        self.notify = notify or (lambda level, text: None)
        self.on_alarms = on_alarms or (lambda a: None)
        core = ctx.core
        self.core = core
        self.zone_of = dict(core.destinations)                       # "Station 2" -> "station_2"
        self.label_of = {v: k for k, v in self.zone_of.items()}
        self.site = tab.map.site
        self.router_site = self._load_router()
        scale = float(ctx.cfg.get("link.sim_time_scale", 4.0)) if core.simulation else 1.0
        speed = float(getattr(getattr(core.link, "nav", None), "speed", 0) or ctx.cfg.get("hmi.wait.speed_mps", 0.22))
        self.model = WaitModel(speed_mps=speed,
                               load_s_per_part=float(ctx.cfg.get("hmi.wait.load_s_per_part", 8.0)),
                               station_dwell_s=float(ctx.cfg.get("hmi.wait.station_dwell_s", 15.0)),
                               time_scale=scale)
        self.speed = SpeedMeter()
        self._legs: dict[tuple[str, str], float] = {}
        self._st: dict[str, Any] = core.status()
        self._st_t = 0.0
        self._map_t = 0.0
        self._pending_cause = ""
        self._last_alarm_keys: tuple = ()
        ctx.bridge.job_status.connect(self._on_status)
        ctx.bridge.job_event.connect(self._on_event)
        ctx.bridge.orders_changed.connect(self.refresh)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(1000)
        self.refresh_history_factor()
        self.refresh()

    # ------------------------------------------------------------------ routing helpers
    def _load_router(self):
        try:
            from apex_orchestrator.site_setup import load_site
            return load_site(str(self.ctx.cfg.get("link.sim_site", "room101")))
        except Exception as exc:  # noqa: BLE001 - estimates fall back to straight lines
            log.warning("route graph not available for wait estimates: %s", exc)
            return None

    def _xy(self, zone: str) -> tuple[float, float]:
        z = self.site.zones.get(zone)
        return (z.stop[0], z.stop[1]) if z else (0.0, 0.0)

    def _route_m(self, a: tuple[float, float], b: tuple[float, float]) -> float:
        if self.router_site is not None:
            try:
                cands = self.router_site.router.candidates(a, b, 0.0)
                if cands:
                    return float(cands[0].length)
            except Exception:  # noqa: BLE001
                pass
        return math.dist(a, b) * 1.3

    def leg_m(self, a: str, b: str) -> float:
        key = (a, b)
        if key not in self._legs:
            self._legs[key] = self._route_m(self._xy(a), self._xy(b))
        return self._legs[key]

    def refresh_history_factor(self) -> None:
        """Measured drop-off -> station times of the last 30 closed orders vs the model."""
        try:
            rows = self.core.db.query("SELECT destination, in_transit_at, delivered_at FROM orders WHERE status='Closed' "
                                      "AND in_transit_at IS NOT NULL AND delivered_at IS NOT NULL "
                                      "ORDER BY id DESC LIMIT 30")
        except Exception:  # noqa: BLE001
            return
        samples = []
        for r in rows:
            try:
                dt = (datetime.fromisoformat(r["delivered_at"]) - datetime.fromisoformat(r["in_transit_at"])).total_seconds()
            except (TypeError, ValueError):
                continue
            zone = self.zone_of.get(r["destination"])
            if zone and dt > 0:
                samples.append((dt * self.model.time_scale, self.leg_m("dropoff", zone) / self.model.speed_mps))
        self.model.history_factor = history_factor(samples)

    # ------------------------------------------------------------------ live status
    def _on_status(self, st: dict) -> None:
        self._st = st
        now = time.monotonic()
        self._st_t = now
        r = st.get("robot", {}) or {}
        if "x" in r:
            v = self.speed.update(float(r["x"]), float(r["y"]), now)
            self.model.measured_speed = (v / self.model.time_scale) if v > 0.03 else None
        if now - self._map_t >= 0.1:
            self._map_t = now
            self._update_map(st)

    def _update_map(self, st: dict) -> None:
        m = self.tab.map
        r = st.get("robot", {}) or {}
        job = st.get("job", {}) or {}
        if "x" in r:
            m.set_robot(float(r["x"]), float(r["y"]), float(r.get("yaw", 0.0)), True)
            route = job.get("route_xy") or []
            if route and job.get("step") not in ("IDLE", "AWAIT_RECEIPT", "CHARGE_CHECK", "FAULT"):
                m.set_path(_trim(route, (float(r["x"]), float(r["y"]))))
            else:
                m.set_path([])
        cause = obstacle_cause(self.core.link, self.core.simulation).replace("a ", "", 1).replace("an ", "", 1)
        blocked = {e: cause for e in (job.get("blocked_edges") or {})}
        if blocked != getattr(self, "_blocked", None):
            if not blocked and getattr(self, "_blocked", None):
                m.clear_reroute()                    # blockage expired / cleared
            self._blocked = blocked
            m.set_blocked(blocked)
        obs = obstacles_for_map(self.core.link) if self.core.simulation else []
        if obs != getattr(self, "_obs", None):
            self._obs = obs
            m.set_obstacles(obs)

    def _on_event(self, ev: dict) -> None:
        kind, data = ev.get("kind"), ev.get("data", {}) or {}
        stamp = time.strftime("%H:%M:%S")
        if kind == "direction_blocked":
            self._pending_block = (list(data.get("blocked_edges") or []), tuple(data.get("at") or ()) or None)
        elif kind == "rerouting":
            edges, at = getattr(self, "_pending_block", ([], None))
            text = reroute_text(edges, obstacle_cause(self.core.link, self.core.simulation), data.get("direction"))
            self.tab.map.show_reroute(text, at, stamp)      # the core also sends a toast for the reroute
        elif kind == "fault" and str(data.get("code", "")).startswith("NAV_BLOCKED"):
            edges, at = getattr(self, "_pending_block", ([], None))
            text = reroute_text(edges, obstacle_cause(self.core.link, self.core.simulation), None)
            self.tab.map.show_reroute(text, at, stamp)
        elif kind == "job_done":
            self.refresh_history_factor()

    # ------------------------------------------------------------------ panels (1 Hz)
    def refresh(self) -> None:
        st = self._st or {}
        stale = self._st_t > 0 and time.monotonic() - self._st_t > STALE_S
        job, robot, cell, arm = (st.get(k, {}) or {} for k in ("job", "robot", "cell", "arm"))
        active = self.core.orders.by_job(job["job_id"]) if job.get("job_id") else None
        dest = active["destination"] if active else self.label_of.get(job.get("destination", ""), "")
        ret = return_place(self.site) if self.site.return_spot else (dest or "the station")
        head, badge, badge_key = robot_text(st if not stale else {}, dest, ret)
        detail = self._detail(job, robot, active)
        self.tab.status.set_robot(head, detail, badge, float(robot.get("battery", 0) or 0), bool(robot.get("docked")),
                                  (self.speed.value or 0.0) / max(self.model.time_scale, 1e-6)
                                  if not robot.get("docked") else 0.0,
                                  f"#{active['id']}" if active else "")
        self.tab.status.step.set(badge, _color(badge_key))
        sim = self.core.simulation
        self.tab.status.set_link("robot", "alarm" if stale or not st.get("connected") else "ok",
                                 ("Simulation" if sim else "ROS 2") + (" · no status" if stale else " · live"))
        self.tab.status.set_link("plc", "ok" if cell.get("connected") else "alarm",
                                 ("Mock PLC" if cell.get("safety_simulated") or sim else "PLC")
                                 + f" · {cell.get('mode_name', '-')}")
        self.tab.status.set_link("kuka", "alarm" if arm.get("fault") else "ok" if arm.get("ready") else "warn",
                                 "Fault" if arm.get("fault") else ("Busy" if arm.get("busy") else
                                                                   "Ready" if arm.get("ready") else "Not ready")
                                 + (f" · program {arm['program_no']}" if arm.get("program_no") else ""))
        al = alarms(st, stale)
        k = self.core.kpis()
        self.tab.status.set_counts(int(k.get("closed_today", 0)), int(k.get("quarantine_units", 0)), len(al))
        keys = tuple(a.key for a in al)
        if keys != self._last_alarm_keys:
            self._last_alarm_keys = keys
        self.on_alarms(al)
        self._refresh_queue(job, robot, active)
        self._refresh_action(job, active)

    def _detail(self, job: dict, robot: dict, active: dict | None) -> str:
        step = job.get("step", "")
        if step == "NAV_TO_STATION" and job.get("route_xy") and "x" in robot:
            left = path_remaining(job["route_xy"], (robot["x"], robot["y"]))
            return f"{route_steps(job.get('route') or '') or 'On the route'} · {left:.1f} m left"
        if step == "LOADING":
            return f"{job.get('counted', 0)} of {job.get('expected', 0)} parts in the tray"
        if step == "FAULT":
            return job.get("fault_text") or job.get("fault_code") or "Fault"
        if robot.get("charging"):
            return "On the dock · charging"
        if robot.get("docked"):
            return "On the dock"
        if active:
            return f"Order #{active['id']} for {active['destination']}"
        return "Waiting for orders"

    def _refresh_queue(self, job: dict, robot: dict, active: dict | None) -> None:
        orders = self.core.orders.list(status=OPEN, limit=50)
        job_pos = {jid: i for i, jid in enumerate(job.get("queue") or [])}
        rank = {OrderStatus.LOADING.value: 0, OrderStatus.IN_TRANSIT.value: 0, OrderStatus.QUEUED.value: 1,
                OrderStatus.APPROVED.value: 2, OrderStatus.PENDING.value: 3}
        orders.sort(key=lambda o: (0 if active and o["id"] == active["id"] else 1, rank.get(o["status"], 4),
                                   job_pos.get(o.get("job_id") or -1, 999), -int(o.get("priority") or 0), o["id"]))
        if active and active["status"] == OrderStatus.DELIVERED.value and job.get("step") == "AWAIT_RECEIPT":
            orders.insert(0, dict(active, unit_count=sum(l["qty_ordered"] for l in active["lines"])))
        pos = (float(robot.get("x", 0)), float(robot.get("y", 0)))
        to_drop = self._route_m(pos, self._xy("dropoff"))
        entries = []
        for o in orders:
            is_active = bool(active and o["id"] == active["id"])
            remaining = None
            if is_active and job.get("route_xy") and job.get("step") == "NAV_TO_STATION":
                remaining = path_remaining(job["route_xy"], pos)
            entries.append(QueueEntry(o["id"], self.zone_of.get(o["destination"], ""), int(o.get("unit_count") or 0),
                                      is_active, job.get("step", "") if is_active else "",
                                      int(job.get("counted", 0) or 0) if is_active else 0, remaining))
        est = {e.key: e for e in estimate_queue(entries, self.model, self.leg_m, to_drop)}
        items = []
        for o in orders:
            full = self.core.orders.get(o["id"]) or {}
            parts = [(l["qty_ordered"], l["part_name"]) for l in full.get("lines", [])]
            zone = self.site.zones.get(self.zone_of.get(o["destination"], ""))
            e = est.get(o["id"])
            status = "At station" if o["status"] == OrderStatus.DELIVERED.value else OrderStatus(o["status"]).label
            note = ""
            if active and o["id"] == active["id"] and job.get("route"):
                note = route_steps(job["route"])
            items.append(QueueItem(o["id"], o["destination"], zone.color if zone else "grey", parts, status,
                                   e.wait_s if e else None, e.progress if e else 0.0, note))
        basis = (f"Wait ≈ route ÷ {self.model.speed:.2f} m/s + {self.model.load_s_per_part:.0f} s per part + "
                 f"{self.model.station_dwell_s:.0f} s at each station"
                 + (f" · history ×{self.model.history_factor:.2f}" if self.model.history_factor != 1.0 else
                    " · refines from history once orders close"))
        key = tuple((i.order_id, i.status, round(i.wait_s or 0, -1) if i.wait_s else None, i.progress) for i in items)
        if key != getattr(self, "_queue_key", None):
            self._queue_key = key
            self.tab.queue.set_queue(items, basis)

    # ------------------------------------------------------------------ "needs you"
    def _refresh_action(self, job: dict, active: dict | None) -> None:
        step = job.get("step", "")
        oid = active["id"] if active else None
        a = self.tab.action
        if step == "FAULT":
            code = job.get("fault_code", "")
            acts = [("Reset fault", lambda: self._operator("reset"), "primary")]
            if code in ("TRAY_NOT_FLAT", "TILT_FAILED", "TILT_TIMEOUT"):
                acts.insert(0, ("Tray flat", lambda: self._operator("tray_home"), ""))
            a.show_action(f"Fault: {code}", f"{job.get('fault_text') or ''} Fix the cause, then reset.".strip(),
                          acts, "alarm", "alert")
            return
        if step == "RESUME_WAIT":
            a.show_action("Fault cleared", "Make sure the path and the cell are clear, then resume.",
                          [("Resume", lambda: self._operator("resume"), "primary")], "warn", "play")
            return
        if step == "LOAD_SHORTFALL" and oid:
            a.show_action(f"Order #{oid}: only {job.get('counted')} of {job.get('expected')} parts loaded",
                          "Send the robot with what is in the tray, or cancel the order.",
                          [("Send what's loaded", lambda: self._shortfall(oid, "send"), "primary"),
                           ("Cancel order", lambda: self._shortfall(oid, "cancel"), "danger")], "warn", "alert")
            return
        if step == "AWAIT_RETURN_CONFIRM" and oid:
            where = return_place(self.site) if self.site.return_spot else (active["destination"] if active else
                                                                            "the station")
            a.show_action(f"Order #{oid}: damaged parts at {where}",
                          "The robot is stopped. Take the damaged parts off its tray, then enter how many.",
                          [("Enter count…", lambda: self._return(oid), "primary")], "warn", "inbox")
            return
        delivered = self.core.orders.list(status=OrderStatus.DELIVERED.value, limit=10)
        if delivered:
            d = delivered[-1]
            more = f"  (+{len(delivered) - 1} more)" if len(delivered) > 1 else ""
            here = step == "AWAIT_RECEIPT" and active and active["id"] == d["id"]
            a.show_action(f"Order #{d['id']} at {d['destination']} needs receiving{more}",
                          "The robot is waiting - check the parts and press Part Received." if here else
                          "Check the parts and confirm the receipt.",
                          [("Receive", self.open_receive, "primary")], "warn", "inbox")
            return
        a.clear()

    def _bg(self, fn, ok_text: str) -> None:
        run_in_background(fn, lambda _r: self.notify("success", ok_text),
                          lambda msg: self.notify("error", f"Not accepted: {msg}"))

    def _operator(self, action: str) -> None:
        self._bg(lambda: self.core.operator_command(action, self.ctx.operator), f"{action.replace('_', ' ').title()} sent")

    def _shortfall(self, oid: int, action: str) -> None:
        from apex_station.ui.widgets import confirm
        text = ("Send the robot with the parts in the tray? Missing parts are logged as NOT LOADED." if action == "send"
                else "Cancel the order? Unload the tray by hand - counted parts go back to stock.")
        if confirm(self.tab, "Load shortfall", text, danger=action == "cancel"):
            self._bg(lambda: self.core.resolve_shortfall(oid, action, self.ctx.operator),
                     "Shortfall: " + ("robot sent" if action == "send" else "order cancelled"))

    def _return(self, oid: int) -> None:
        expected = sum(d["quantity"] for d in self.core.orders.pending_returns(oid))
        n, ok = QInputDialog.getInt(self.tab, "Damaged parts", f"Damaged parts reported: {expected}\n"
                                    "How many did you take off the robot's tray?", expected, 0, expected)
        if ok:
            self._bg(lambda: self.core.confirm_return(oid, n, self.ctx.operator),
                     f"{n} damaged part(s) booked into quarantine")


def _trim(route: list, pos: tuple[float, float]) -> list[tuple[float, float]]:
    """The part of the route still ahead of the robot, starting at the robot."""
    pts = [(float(p[0]), float(p[1])) for p in route]
    if len(pts) < 2:
        return pts
    best_i, best_d = 0, math.inf
    for i in range(len(pts) - 1):
        (ax, ay), (bx, by) = pts[i], pts[i + 1]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((pos[0] - ax) * dx + (pos[1] - ay) * dy) / L2))
        d = math.hypot(ax + t * dx - pos[0], ay + t * dy - pos[1])
        if d < best_d:
            best_i, best_d = i, d
    return [pos] + pts[best_i + 1:]


def _color(key: str) -> str:
    from apex_station.ui.hmi.tokens import P, STATUS
    return STATUS.get(key, P.text_2)


__all__ = ["HomeController", "polyline_length"]
