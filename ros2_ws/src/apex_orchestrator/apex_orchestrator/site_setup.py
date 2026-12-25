"""Everything the job machine needs for one site, built from the config files.

``site="room101"`` (default): the Room 101 route graph + zones (``apex_bringup/maps/apex_lab``),
map frame = room frame of the team's merged map. ``site="lab"``: the original lab.yaml loop round the
FlexBase (lab frame) - kept for the RL training environment and the old headless demos.

Used by the orchestrator node, the station's built-in simulation and the headless demos, so all of
them route, name stations and decide "arrived" the same way.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

import yaml

from apex_orchestrator.sim_nav import Barrier

SITES = ("room101", "lab")


@dataclass
class SiteSetup:
    name: str
    router: Any
    poses: dict[str, tuple[float, float, float]]
    stations: list[str]                                  # pose names of the delivery stations
    labels: dict[str, str]                               # pose name -> "Station 1" ...
    in_zone: Callable[[str, float, float], bool] | None
    dock_pose: tuple[float, float, float]                # where the robot sits when docked
    staging: tuple[float, float]                         # where undocking leaves it
    obstacles: dict[str, Barrier] = field(default_factory=dict)
    scenarios: dict[str, list[str]] = field(default_factory=dict)
    site: Any = None                                     # apex_bringup.site.Site (room101) or LabModel (lab)
    return_is_bin: bool = True                           # return spot has a bin the tilt tray may tip into

    def barriers(self, names: list[str]) -> list[Barrier]:
        return [self.obstacles[n] for n in names]


def load_site(name: str = "room101", router_cfg: dict[str, Any] | None = None) -> SiteSetup:
    router_cfg = dict(router_cfg or {})
    if name == "room101":
        from apex_bringup.site import SITE_DIR, Site
        from apex_orchestrator.graph_router import GraphRouter

        site = Site.load()
        poses = site.poses()
        router = GraphRouter.from_site(site, **router_cfg)
        stations = site.stations()
        labels = {n: site.zones[n].label.split(" (")[0] for n in site.zones}

        def in_zone(pose_name: str, x: float, y: float) -> bool:
            z = site.zone_of_pose(pose_name)
            return z is not None and site.in_zone(x, y, z)

        dock = site.zones[next(n for n, z in site.zones.items() if z.kind == "dock")]
        obstacles, scenarios = {}, {}
        scen_file = SITE_DIR / "scenarios.yaml"
        if scen_file.exists():
            raw = yaml.safe_load(scen_file.read_text())
            for n, o in raw.get("obstacles", {}).items():
                (cx, cy), (sx, sy) = o["center"], o["size"][:2]
                obstacles[n] = Barrier(n, cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2)
            scenarios = {k: list(v or []) for k, v in raw.get("scenarios", {}).items()}
        rs = site.return_spot
        return SiteSetup("room101", router, poses, stations, labels, in_zone, dock.stop,
                         (dock.approach[0], dock.approach[1]), obstacles, scenarios, site,
                         return_is_bin=bool(rs) and site.zones[rs].kind == "return_bin")
    if name == "lab":
        from apex_bringup.lab_model import LabModel
        from apex_orchestrator.router import LoopRouter

        lab = LabModel.load()
        poses = {n: (p.x, p.y, p.yaw) for n, p in lab.poses.items()}
        router = LoopRouter(list(lab.corners.values()), **router_cfg)
        stations = [n for n in poses if n.startswith("station_")]
        labels = {n: n.replace("_", " ").title() for n in poses}
        d = lab.poses["dock"]
        obstacles = {n: Barrier(n, b.xmin, b.xmax, b.ymin, b.ymax) for n, b in lab.obstacles.items()}
        return SiteSetup("lab", router, poses, stations, labels, None, (d.x, d.y, d.yaw), (d.x, d.y),
                         obstacles, {}, lab)
    raise ValueError(f"unknown site {name!r} (choose from {SITES})")


def heading(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.atan2(b[1] - a[1], b[0] - a[0])
