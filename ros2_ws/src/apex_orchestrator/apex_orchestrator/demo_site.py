"""Headless Room 101 scenarios: the real job machine on the real route graph + zones, kinematic robot.

    python3 -m apex_orchestrator.demo_site                     # all scenarios, summary table
    python3 -m apex_orchestrator.demo_site --video docs/sim     # + an animated GIF per scenario + results.json

No ROS, no Gazebo: the same :class:`JobMachine` as on the robot, the cell simulator behind the
real PLC client (mode D, gravity chute), and :class:`KinematicNav` (follows the route waypoints
at 0.31 m/s, stops ``stop_distance`` = 0.20 m from an obstacle, reports BLOCKED after 20 s
without progress). It checks the orchestrator's logic - routing, rerouting, zone arrival, the
15 s auto receipt, docking + the charge check, clean faults - not Nav2's planner or the
Collision Monitor; those run in Gazebo (``sim.launch.py scenario:=...``).

Scenarios (team brief, 2026-11-29; ``maps/apex_lab/scenarios.yaml``):

1. normal          one order to each of Station 1, 2, 3 (drop-off -> station -> 15 s -> next / dock)
2. blocked_top     top edge closed: Station 2 rerouted round the bottom (+ ``blocked_bottom``, reverse)
3. blocked_both    both sides closed: no route left -> clean NAV_BLOCKED fault  (off-path detour: not yet)
4. blocked_spur    Station 2 spur closed -> clean fault
5. person          a "person" crosses the path in front of the robot: it stops, waits, carries on - no reroute
6. stop_distance   a wall across the bottom edge: measured gap where the robot stopped (rule: 0.20 m)
7. everything      (= 3) all routes closed: fault, blocked edges on the map
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

from apex_bringup.paths import config_file
from apex_cell_sim.cell_model import CellModel, CellTiming, FaultInjection
from apex_orchestrator.config import load_job_config
from apex_orchestrator.job_machine import Job, JobMachine, OrderLine, Step
from apex_orchestrator.sim_nav import Barrier, KinematicNav
from apex_orchestrator.site_setup import load_site
from apex_plc_bridge.client import InProcessBackend, PlcClient
from apex_plc_bridge.tags import TagSpec

DT = 0.1


@dataclass
class Run:
    name: str
    title: str
    obstacles: list[str]
    orders: list[str]
    expect: str                                   # "delivered" | "fault:<CODE>"
    person: bool = False
    damaged: int = 0                              # > 0: the worker reports this many damaged (station receipt)
    frames: list[dict] = field(default_factory=list)
    events: list[tuple[float, str, dict]] = field(default_factory=list)
    result: dict = field(default_factory=dict)


SCENARIOS = [
    Run("normal", "Normal run: Station 1, 2, 3, then the dock", [], ["station_1", "station_2", "station_3"], "delivered"),
    Run("blocked_top", "Top edge blocked: reroute round the bottom", ["barrier_top"], ["station_2"], "delivered"),
    Run("blocked_bottom", "Bottom edge blocked: reroute round the top", ["barrier_bottom"], ["station_1"], "delivered"),
    Run("blocked_both", "Both sides blocked: clean fault", ["barrier_top", "barrier_bottom"], ["station_2"],
        "fault:NAV_BLOCKED"),
    Run("blocked_spur", "Station 2 spur blocked: clean fault", ["barrier_s2"], ["station_2"], "fault:NAV_BLOCKED"),
    Run("person", "Person crosses the path: stop, wait, continue (no reroute)", [], ["station_3"], "delivered",
        person=True),
    Run("stop_distance", "Wall across the bottom edge: stops 20 cm away, then reroutes", ["wall_test"], ["station_1"],
        "delivered"),
    Run("damaged_return", "Damaged part: back to the drop-off, operator takes it off, then the dock", [],
        ["station_2"], "delivered", damaged=1),
]


def run(sc: Run, limit_s: float = 1500.0, record: bool = False) -> Run:
    spec = TagSpec.load(config_file("plc_tags.yaml"))
    timeouts, policy, router_cfg = load_job_config(config_file("job_timeouts.yaml"))
    policy.receipt_mode = "station" if sc.damaged else "auto"
    policy.return_mode = "manual"                     # no tilt tray in this run
    site = load_site("room101", router_cfg)
    stop_d = float(site.site.params.get("stop_distance", 0.20))
    cell = CellModel(spec, "D", CellTiming(pick=1.0, convey=0.5), FaultInjection())
    plc = PlcClient(spec, InProcessBackend(cell))
    plc.connect()
    dx, dy, dyaw = site.dock_pose
    nav = KinematicNav(dx, dy, dyaw, dock_xy=(dx, dy), staging_xy=site.staging, stop_distance=stop_d,
                       radius=site.site.robot_radius, barriers=site.barriers(sc.obstacles))
    events: list[tuple[float, str, dict]] = []
    now = [0.0]
    machine = JobMachine(nav, plc, site.router, dict(site.poses), timeouts, policy,
                         on_event=lambda k, j, d: events.append((now[0], k, dict(d))), in_zone=site.in_zone,
                         return_bin=site.return_is_bin)
    for i, dest in enumerate(sc.orders, 1):
        machine.submit(Job(i, i, dest, [OrderLine("P-1001", 10, 1 + sc.damaged)]))
    returned_at: list[str] = []                  # zone the robot was in when the operator confirmed the return
    person = Barrier("person", 0, 0, 0, 0) if sc.person else None
    person_t0, py0 = None, 0.0
    stops: list[float] = []
    t = 0.0
    while t < limit_s:
        t = round(t + DT, 3)
        now[0] = t
        if person is not None:
            # a person (0.4 m) walks across the right edge (x 17.8) at 1 m/s, once the robot gets close
            x, y, _ = nav.pose()
            if person_t0 is None and machine.step is Step.NAV_TO_STATION and abs(x - 17.8) < 0.1 and 4.0 < y < 4.4:
                person_t0, py0 = t, y + 0.8                     # walks across 0.8 m ahead of the robot
            if person_t0 is not None:
                px = 18.6 - (t - person_t0) * 0.5              # from the east wall objects towards the island, 0.5 m/s
                py = py0
                person.xmin, person.xmax, person.ymin, person.ymax = px - 0.2, px + 0.2, py - 0.2, py + 0.2
                nav.barriers = [person] if px > 16.9 else []
        cell.tick(t)
        nav.stop_gap = None
        moving_before = nav.status().value == "running"
        nav.update(t)
        if nav.stop_gap is not None and moving_before and (not stops or stops[-1][0] < t - 1.0):
            stops.append((t, nav.stop_gap))              # a new stop in front of an obstacle
        elif nav.stop_gap is not None and stops:
            stops[-1] = (t, stops[-1][1])
        machine.tick(t)
        if sc.damaged and machine.job is not None:
            # the worker at the station reports the damaged part(s); the operator takes them off at the return spot
            if machine.step is Step.AWAIT_RECEIPT:
                machine.confirm_receipt(machine.job.job_id, [{"ok": 1, "damaged": sc.damaged, "missing": 0}])
            elif machine.step is Step.AWAIT_RETURN_CONFIRM and t - machine.step_since > 5.0:
                x, y, _ = nav.pose()
                returned_at.append(next((n for n in site.site.zones if site.site.in_zone(x, y, n)), "nowhere"))
                machine.confirm_return(machine.job.job_id, sc.damaged)
        if record and int(round(t * 10)) % 5 == 0:
            x, y, yaw = nav.pose()
            s = machine.snapshot()
            sc.frames.append({"t": t, "x": x, "y": y, "yaw": yaw, "step": s["step"], "route": s["route_xy"],
                              "blocked": list(s.get("blocked_edges", {})), "counted": s["counted"],
                              "person": (person.xmin + 0.2, person.ymin + 0.2) if person and nav.barriers else None})
        if machine.step is Step.FAULT:
            break
        done = [e for e in events if e[1] == "job_done"]
        if len(done) == len(sc.orders) and machine.step is Step.IDLE and nav.is_docked():
            break
    kinds = [e[1] for e in events]
    result = {"scenario": sc.name, "sim_time_s": round(t, 1), "final_step": machine.step.value,
              "fault": machine.fault_code, "delivered": kinds.count("job_done"),
              "reroutes": kinds.count("rerouting"), "blocked": sorted(machine.snapshot().get("blocked_edges", {})),
              "auto_receipts": kinds.count("receipt_auto"), "charging_checked": "charging" in kinds,
              "stop_gaps_m": [round(g, 3) for _, g in stops][:6],
              "returned": sum(e[2].get("count", 0) for e in events if e[1] == "return_confirmed"),
              "returned_at": returned_at,
              "routes": [e[2].get("direction") for e in events if e[1] == "route"]}
    ok = (result["fault"] == sc.expect.split(":")[1]) if sc.expect.startswith("fault:") else \
        (result["delivered"] == len(sc.orders) and result["charging_checked"] and not result["fault"])
    if sc.name == "person":
        ok = ok and result["reroutes"] == 0 and bool(stops)
    if sc.damaged:
        rs = getattr(site.site, "return_spot", None) or "station"
        ok = ok and result["returned"] == sc.damaged and returned_at == [rs] and \
            "return_dump_started" not in kinds
    if sc.name == "stop_distance":
        ok = ok and bool(stops) and all(0.20 <= g <= 0.24 for _, g in stops)
    result["pass"] = bool(ok)
    sc.events, sc.result = events, result
    return sc


# ---------------------------------------------------------------------- pictures
def animate(sc: Run, out: Path, fps: int = 8) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation, PillowWriter
    from matplotlib.patches import Circle, Polygon, Rectangle

    from apex_bringup.align_map import OccMap

    site = load_site("room101")
    s = site.site
    m = OccMap.load(s.map_path)
    fig, ax = plt.subplots(figsize=(9.6, 5.2))
    ox, oy = m.origin[0], m.origin[1]
    ax.imshow(m.data, cmap="gray", vmin=0, vmax=255, extent=(ox, ox + m.w * m.resolution, oy, oy + m.h * m.resolution),
              origin="upper", interpolation="nearest", alpha=0.7)
    for k in s.keepout:
        ax.add_patch(Polygon(k["polygon"], closed=True, fill=False, ec="#f39c12", ls="--", hatch="//", lw=1))
    cols = {"green": "#1e9e3a", "blue": "#1f4fd6", "red": "#d62728", "magenta": "#c71fc7", "grey": "#555"}
    for z in s.zones.values():
        ax.add_patch(Polygon(z.polygon, closed=True, fc=cols.get(z.color, "#555"), alpha=0.2,
                             ec=cols.get(z.color, "#555")))
        ax.text(z.stop[0], z.stop[1] + 0.55, z.label.split(" (")[0], fontsize=7, ha="center",
                color=cols.get(z.color, "#555"), fontweight="bold")
    edge_lines = {}
    for e, (a, b) in s.edges.items():
        pa, pb = s.nodes[a], s.nodes[b]
        edge_lines[e], = ax.plot([pa[0], pb[0]], [pa[1], pb[1]], "-", color="#13b5c8", lw=2)
    for n in sc.obstacles:
        b = site.obstacles[n]
        ax.add_patch(Rectangle((b.xmin, b.ymin), b.xmax - b.xmin, b.ymax - b.ymin, fc="#c0392b", alpha=0.85))
    route_line, = ax.plot([], [], "--", color="#e67e22", lw=2)
    trail, = ax.plot([], [], "-", color="#27ae60", lw=1.2, alpha=0.7)
    robot = Circle((0, 0), s.robot_radius, fc="#27ae60", ec="black", zorder=5)
    ax.add_patch(robot)
    head, = ax.plot([], [], "-", color="black", lw=2, zorder=6)
    person = Circle((0, 0), 0.2, fc="#8e44ad", ec="black", zorder=5, visible=False)
    ax.add_patch(person)
    txt = ax.text(0.01, 0.98, "", transform=ax.transAxes, va="top", fontsize=8,
                  bbox=dict(fc="white", ec="#999", alpha=0.9))
    ax.set_xlim(7.6, 19.9)
    ax.set_ylim(0.0, 8.0)
    ax.set_aspect("equal")
    ax.set_title(f"{sc.title}  -  headless simulation (kinematic robot, real job machine + route graph)", fontsize=8)
    ax.tick_params(labelsize=7)
    xs, ys = [], []
    frames = sc.frames

    def upd(i):
        f = frames[i]
        robot.center = (f["x"], f["y"])
        robot.set_facecolor("#c0392b" if f["step"] == "FAULT" else "#27ae60")
        head.set_data([f["x"], f["x"] + 0.3 * math.cos(f["yaw"])], [f["y"], f["y"] + 0.3 * math.sin(f["yaw"])])
        xs.append(f["x"])
        ys.append(f["y"])
        trail.set_data(xs, ys)
        if f["route"]:
            route_line.set_data([p[0] for p in f["route"]], [p[1] for p in f["route"]])
        for e, ln in edge_lines.items():
            ln.set_color("#e74c3c" if e in f["blocked"] else "#13b5c8")
            ln.set_linewidth(3.5 if e in f["blocked"] else 2)
        if f["person"]:
            person.center = f["person"]
            person.set_visible(True)
        else:
            person.set_visible(False)
        txt.set_text(f"t = {f['t']:6.1f} s   step: {f['step']}" + (f"   parts on board: {f['counted']}"
                                                                     if f["counted"] else ""))
        return robot, head, trail, route_line, txt, person

    # speed up long idle stretches: keep every frame while moving, every 4th otherwise
    keep = [0]
    for i in range(1, len(frames)):
        moved = math.hypot(frames[i]["x"] - frames[keep[-1]]["x"], frames[i]["y"] - frames[keep[-1]]["y"]) > 0.02
        if (moved and i % 2 == 0) or frames[i]["step"] != frames[i - 1]["step"] or i % 10 == 0:
            keep.append(i)
    frames = [frames[i] for i in keep]
    anim = FuncAnimation(fig, upd, frames=len(frames), blit=False)
    out.parent.mkdir(parents=True, exist_ok=True)
    anim.save(out, writer=PillowWriter(fps=fps), dpi=62)
    # last frame as a still
    upd(len(frames) - 1)
    fig.savefig(out.with_suffix(".png"), dpi=110, bbox_inches="tight")
    plt.close(fig)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", help="write <dir>/<scenario>.gif + .png and <dir>/results.json")
    ap.add_argument("--only", nargs="*", help="scenario names")
    args = ap.parse_args(argv)
    todo = [s for s in SCENARIOS if not args.only or s.name in args.only]
    results = []
    for sc in todo:
        run(sc, record=bool(args.video))
        r = sc.result
        results.append(r)
        print(f"{'PASS' if r['pass'] else 'FAIL'}  {sc.name:<15} t={r['sim_time_s']:7.1f} s  delivered={r['delivered']}"
              f"  reroutes={r['reroutes']}  fault={r['fault'] or '-':<12} blocked={r['blocked']}"
              f"  stop gaps={r['stop_gaps_m']}  routes={r['routes']}")
        if args.video:
            animate(sc, Path(args.video) / f"{sc.name}.gif")
    if args.video:
        (Path(args.video) / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    return 0 if all(r["pass"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
