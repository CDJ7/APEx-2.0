"""Approximate wait times for the order queue (pure Python, no Qt - unit tested).

Model (all times in robot seconds; divided by the simulation time scale for display):

* **driving** = route length along the route graph ÷ robot speed (measured while moving, else nominal);
* **loading** = parts still to load × seconds per part (KUKA pick + chute drop);
* **at the station** = the receipt wait (auto receipt 15 s until the stations have laptops);
* **queue position**: each later order adds station → drop-off, its loading and drop-off → station.

Once enough orders are closed, a **history factor** (measured / modelled drop-off → station time, clamped
0.5 … 2) scales the driving terms, so wall-clock reality (slow zones, people, reroutes) pulls the estimate in.
Everything is shown as approximate (``≈``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Sequence

Point = tuple[float, float]

# job steps before the robot is loaded / while it drives to the station
TO_DROPOFF = {"IDLE", "WAIT_PLC_ACK", "UNDOCKING", "NAV_TO_TRANSFER", "FINAL_APPROACH", "WAIT_IN_POSITION",
              "NAV_TO_DOCK", "DOCKING", "CHARGE_CHECK", "NAV_TO_RETURN", "RETURN_DUMP", "AWAIT_RETURN_CONFIRM"}


@dataclass
class WaitModel:
    speed_mps: float = 0.22                 # nominal average incl. slow zones (real robot, 2026-12-02)
    load_s_per_part: float = 8.0            # KUKA pick + chute drop per part [TBD measured at commissioning]
    load_overhead_s: float = 10.0           # PLC handshake + final approach under the funnel
    station_dwell_s: float = 15.0           # receipt_auto_s (job_timeouts.yaml)
    undock_s: float = 20.0                  # leaving the dock before the first leg
    time_scale: float = 1.0                 # built-in simulation runs faster than real time
    history_factor: float = 1.0             # measured / modelled driving time (1 = no history yet)
    measured_speed: float | None = None     # robot speed while moving (EMA), replaces the nominal speed

    @property
    def speed(self) -> float:
        v = self.measured_speed if self.measured_speed and self.measured_speed > 0.05 else self.speed_mps
        return max(0.05, v)

    def drive_s(self, metres: float) -> float:
        return metres / self.speed * self.history_factor

    def load_s(self, parts: int) -> float:
        return self.load_overhead_s + max(0, parts) * self.load_s_per_part


@dataclass
class QueueEntry:
    """One order to estimate (active order first)."""

    key: int                                 # order id
    station_zone: str                        # zones.yaml name, e.g. station_2
    parts: int                               # units on the order
    active: bool = False                     # the robot is working on it now
    step: str = ""                           # job step (active order)
    counted: int = 0                         # parts already in the tray (LOADING)
    remaining_route_m: float | None = None   # metres left on the current leg (active order)


@dataclass
class Estimate:
    key: int
    wait_s: float                            # display seconds until the robot reaches the station
    progress: float = 0.0                    # 0..1 of the active order's trip (for the bar)
    basis: str = ""


def path_remaining(route_xy: Sequence[Sequence[float]], pos: Point) -> float:
    """Metres left along a polyline from the point on it closest to ``pos``."""
    pts = [(float(p[0]), float(p[1])) for p in route_xy]
    if len(pts) < 2:
        return 0.0
    best_i, best_t, best_d = 0, 0.0, math.inf
    for i in range(len(pts) - 1):
        (ax, ay), (bx, by) = pts[i], pts[i + 1]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((pos[0] - ax) * dx + (pos[1] - ay) * dy) / L2))
        d = math.hypot(ax + t * dx - pos[0], ay + t * dy - pos[1])
        if d < best_d:
            best_i, best_t, best_d = i, t, d
    seg = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    return seg[best_i] * (1 - best_t) + sum(seg[best_i + 1:])


def polyline_length(route_xy: Sequence[Sequence[float]]) -> float:
    pts = [(float(p[0]), float(p[1])) for p in route_xy]
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def estimate_queue(entries: list[QueueEntry], model: WaitModel, leg_m: Callable[[str, str], float],
                   robot_to_dropoff_m: float) -> list[Estimate]:
    """Wait for each entry. ``leg_m(a, b)`` = route length between two zones ("dropoff", "station_2", …)."""
    out: list[Estimate] = []
    t = 0.0                                   # robot seconds from now until the previous order's arrival
    last_station: str | None = None
    for i, e in enumerate(entries):
        to_station = leg_m("dropoff", e.station_zone)
        if e.active:
            if e.step == "AWAIT_RECEIPT":
                arrive, prog = 0.0, 1.0
            elif e.step == "NAV_TO_STATION" or (e.step not in TO_DROPOFF and e.step != "LOADING"
                                                and e.remaining_route_m is not None):
                left = e.remaining_route_m if e.remaining_route_m is not None else to_station
                arrive = model.drive_s(left)
                prog = 0.6 + 0.4 * (1 - min(1.0, left / max(to_station, 0.1)))
            elif e.step == "LOADING" or e.step == "LOAD_SHORTFALL":
                arrive = (e.parts - e.counted) * model.load_s_per_part + model.drive_s(to_station)
                prog = 0.35 + 0.25 * (e.counted / max(e.parts, 1))
            else:                             # still on the way to the drop-off
                extra = model.undock_s if e.step in ("IDLE", "WAIT_PLC_ACK", "UNDOCKING") else 0.0
                arrive = extra + model.drive_s(robot_to_dropoff_m) + model.load_s(e.parts) + model.drive_s(to_station)
                prog = 0.05 + 0.3 * (1 - min(1.0, robot_to_dropoff_m / 20.0))
            t = arrive
        else:
            if i == 0:                        # nothing active: the robot starts from where it is
                t = model.undock_s + model.drive_s(robot_to_dropoff_m) + model.load_s(e.parts) + model.drive_s(to_station)
            else:
                back = leg_m(last_station, "dropoff") if last_station else robot_to_dropoff_m
                t += model.station_dwell_s + model.drive_s(back) + model.load_s(e.parts) + model.drive_s(to_station)
            prog = 0.0
        last_station = e.station_zone
        out.append(Estimate(e.key, t / max(model.time_scale, 1e-6), round(max(0.0, min(1.0, prog)), 3)))
    return out


def history_factor(samples: list[tuple[float, float]], minimum: int = 3) -> float:
    """``samples`` = (measured s, modelled s) for closed orders' drop-off → station legs. Median ratio, clamped."""
    ratios = sorted(m / p for m, p in samples if p > 0 and m > 0)
    if len(ratios) < minimum:
        return 1.0
    mid = ratios[len(ratios) // 2] if len(ratios) % 2 else 0.5 * (ratios[len(ratios) // 2 - 1] + ratios[len(ratios) // 2])
    return max(0.5, min(2.0, mid))


@dataclass
class SpeedMeter:
    """Robot speed from successive poses (wall clock), smoothed; ``None`` until it has moved."""

    alpha: float = 0.3
    value: float | None = None
    _last: tuple[float, float, float] | None = field(default=None, repr=False)

    def update(self, x: float, y: float, t: float) -> float:
        if self._last is not None:
            lx, ly, lt = self._last
            dt = t - lt
            if dt > 0.05:
                v = math.hypot(x - lx, y - ly) / dt
                self.value = v if self.value is None else self.alpha * v + (1 - self.alpha) * self.value
                self._last = (x, y, t)
        else:
            self._last = (x, y, t)
        return self.value or 0.0
