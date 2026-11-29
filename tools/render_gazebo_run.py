#!/usr/bin/env python3
"""Render a Gazebo scenario recording (``gazebo_scenario`` JSON) as a top-down GIF + PNG over the
Room 101 map: path, zones, keepout, scenario obstacles, the robot's AMCL pose over time, its route,
the person (if any) and the measured stop gaps.

    python3 tools/render_gazebo_run.py /tmp/apex_gz_runs/blocked_top.json      # -> blocked_top.gif / .png
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "ros2_ws" / "src").glob("apex_*"):
    sys.path.insert(0, str(p))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import yaml  # noqa: E402
from matplotlib.animation import FuncAnimation, PillowWriter  # noqa: E402
from matplotlib.patches import Circle, Polygon, Rectangle  # noqa: E402

from apex_bringup.align_map import OccMap  # noqa: E402
from apex_bringup.site import SITE_DIR, Site  # noqa: E402

COLS = {"green": "#1e9e3a", "blue": "#1f4fd6", "red": "#d62728", "magenta": "#c71fc7", "grey": "#555"}


def render(path: Path, fps: int = 8) -> None:
    rec = json.loads(path.read_text())
    res, traj = rec["result"], rec["trajectory"]
    site = Site.load()
    scen = yaml.safe_load((SITE_DIR / "scenarios.yaml").read_text())
    names = scen["scenarios"].get(res["scenario"], []) or []
    m = OccMap.load(site.map_path)
    fig, ax = plt.subplots(figsize=(9.6, 5.2))
    ox, oy = m.origin[0], m.origin[1]
    ax.imshow(m.data, cmap="gray", vmin=0, vmax=255, extent=(ox, ox + m.w * m.resolution, oy, oy + m.h * m.resolution),
              origin="upper", interpolation="nearest", alpha=0.7)
    for k in site.keepout:
        ax.add_patch(Polygon(k["polygon"], closed=True, fill=False, ec="#f39c12", ls="--", hatch="//", lw=1))
    for z in site.zones.values():
        c = COLS.get(z.color, "#555")
        ax.add_patch(Polygon(z.polygon, closed=True, fc=c, alpha=0.2, ec=c))
        ax.text(z.stop[0], z.stop[1] + 0.55, z.label.split(" (")[0], fontsize=7, ha="center", color=c,
                fontweight="bold")
    for e, (a, b) in site.edges.items():
        pa, pb = site.nodes[a], site.nodes[b]
        ax.plot([pa[0], pb[0]], [pa[1], pb[1]], "-", color="#13b5c8", lw=2)
    for n in names:
        (cx, cy), (sx, sy) = scen["obstacles"][n]["center"], scen["obstacles"][n]["size"][:2]
        ax.add_patch(Rectangle((cx - sx / 2, cy - sy / 2), sx, sy, fc="#c0392b", alpha=0.85))
    for s in res.get("stops", []):
        ax.annotate(f"stop {s['gap_m'] * 100:.0f} cm", (s["x"], s["y"]), xytext=(6, -12), textcoords="offset points",
                    fontsize=7, color="#c0392b", fontweight="bold")
    route_line, = ax.plot([], [], "--", color="#e67e22", lw=2)
    trail, = ax.plot([], [], "-", color="#27ae60", lw=1.2, alpha=0.8)
    robot = Circle((0, 0), site.robot_radius, fc="#27ae60", ec="black", zorder=5)
    ax.add_patch(robot)
    head, = ax.plot([], [], "-", color="black", lw=2, zorder=6)
    person = Circle((0, 0), 0.2, fc="#8e44ad", ec="black", zorder=5, visible=False)
    ax.add_patch(person)
    txt = ax.text(0.01, 0.98, "", transform=ax.transAxes, va="top", fontsize=8, bbox=dict(fc="white", ec="#999"))
    ax.set_xlim(7.6, 19.9)
    ax.set_ylim(0.0, 8.0)
    ax.set_aspect("equal")
    verdict = "PASS" if res.get("pass") else "FAIL"
    ax.set_title(f"Gazebo + Nav2: {res['scenario']} - {verdict} (robot = AMCL pose; TurtleBot 4 sim, Room 101 world)",
                 fontsize=8)
    ax.tick_params(labelsize=7)
    keep = [0]
    for i in range(1, len(traj)):
        moved = math.hypot(traj[i]["x"] - traj[keep[-1]]["x"], traj[i]["y"] - traj[keep[-1]]["y"]) > 0.03
        if moved or traj[i]["step"] != traj[i - 1]["step"] or i % 10 == 0:
            keep.append(i)
    frames = [traj[i] for i in keep]
    xs, ys = [], []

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
        if f.get("person"):
            person.center = tuple(f["person"])
            person.set_visible(True)
        else:
            person.set_visible(False)
        txt.set_text(f"sim t = {f['t'] - frames[0]['t']:6.1f} s   step: {f['step']}")
        return robot,

    anim = FuncAnimation(fig, upd, frames=len(frames), blit=False)
    anim.save(path.with_suffix(".gif"), writer=PillowWriter(fps=fps), dpi=62)
    xs.clear()
    ys.clear()
    for i in range(len(frames)):
        upd(i) if i == len(frames) - 1 else (xs.append(frames[i]["x"]), ys.append(frames[i]["y"]))
    fig.savefig(path.with_suffix(".png"), dpi=110, bbox_inches="tight")
    plt.close(fig)
    print("wrote", path.with_suffix(".gif"), path.with_suffix(".png"))


if __name__ == "__main__":
    for a in sys.argv[1:]:
        render(Path(a))
