"""The APEx site in Room 101: route graph + zones, in the map frame the robot localises on.

Pure Python + PyYAML (no numpy), so the orchestrator, the station HMI and the headless simulator
can all load it. Sources (see docs/ROUTE_LAYOUT.md):

    maps/apex_lab/route_graph.yaml   nodes, straight edges with ids (loop / spur), keepout, robot radius
    maps/apex_lab/zones.yaml         drop-off, stations, dock: polygon, approach + stop pose

Map frame = the room frame of ``apex_mapping/Connor_Room101/maps/room101_merged.yaml``.

Pose names used by the orchestrator (``Site.poses()``):

    <zone>              the zone's stop pose, e.g. ``station_1``
    <zone>_approach     the zone's approach pose (a graph node)
    transfer            = dropoff stop        (where the gravity chute loads the robot)
    transfer_staging    = dropoff approach
    dock                = dock approach (staging in front of the dock - the base docks itself from there)
    return_drop         = return_bin stop, only once the team has marked a return-bin zone
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from apex_bringup.paths import package_file, share_dir

SITE_DIR = share_dir() / "maps" / "apex_lab"
Point = tuple[float, float]


def _resolve(entry: Any, base: Path) -> Path:
    if isinstance(entry, dict):
        return package_file(entry["package"], entry["path"])
    p = Path(entry)
    return p if p.is_absolute() else base / p


def _return_spot(raw: dict, zones: dict[str, "Zone"]) -> str | None:
    """Where damaged parts go back (team 2026-12-25): ``return_spot: <zone>`` in zones.yaml (``none`` = taken off
    at the station). Without the key: a ``kind: return_bin`` zone if there is one, else the drop-off."""
    if "return_spot" in raw:
        name = raw["return_spot"]
        if name in (None, "none", "", False):
            return None
        if name not in zones:
            raise ValueError(f"zones.yaml: return_spot '{name}' is not a zone ({', '.join(zones)})")
        if zones[name].kind == "dock":
            raise ValueError("zones.yaml: return_spot cannot be the dock")
        return str(name)
    for kind in ("return_bin", "dropoff"):
        hit = next((n for n, z in zones.items() if z.kind == kind), None)
        if hit:
            return hit
    return None


def point_in_polygon(x: float, y: float, poly: list) -> bool:
    inside = False
    pts = [(float(p[0]), float(p[1])) for p in poly]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside


def _seg_dist(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy or 1e-12
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def circle_overlaps_polygon(x: float, y: float, r: float, poly: list) -> bool:
    """A robot footprint (circle) at (x, y) touches / enters the polygon."""
    if point_in_polygon(x, y, poly):
        return True
    pts = [(float(p[0]), float(p[1])) for p in poly]
    return any(_seg_dist((x, y), a, b) <= r for a, b in zip(pts, pts[1:] + pts[:1]))


@dataclass
class Zone:
    name: str
    label: str
    kind: str                                # dropoff | station | dock | return_bin
    polygon: list[Point]
    approach: tuple[float, float, float]     # x, y, yaw (rad)
    stop: tuple[float, float, float]
    approach_node: str
    color: str = "grey"
    station_area: list[Point] = field(default_factory=list)
    raw: dict = field(default_factory=dict)


@dataclass
class Site:
    frame: str
    map_path: Path
    params: dict
    nodes: dict[str, Point]
    edges: dict[str, tuple[str, str]]
    edge_kind: dict[str, str]
    zones: dict[str, Zone]
    keepout: list[dict]
    return_spot: str | None = None          # zone where damaged parts are taken off (zones.yaml ``return_spot``)

    @classmethod
    def load(cls, graph: str | Path | None = None, zones: str | Path | None = None) -> "Site":
        gpath = Path(graph) if graph else SITE_DIR / "route_graph.yaml"
        zpath = Path(zones) if zones else gpath.parent / "zones.yaml"
        g = yaml.safe_load(gpath.read_text())
        zraw = yaml.safe_load(zpath.read_text())
        z = zraw["zones"]
        nodes = {n: (float(v["xy"][0]), float(v["xy"][1])) for n, v in g["nodes"].items()}
        edges = {e: (v["from"], v["to"]) for e, v in g["edges"].items()}
        kinds = {e: v.get("kind", "loop") for e, v in g["edges"].items()}

        def pose(v: list) -> tuple[float, float, float]:
            return float(v[0]), float(v[1]), math.radians(float(v[2]))

        zones_ = {n: Zone(n, v.get("label", n), v.get("kind", "station"), [tuple(p) for p in v["polygon"]],
                          pose(v["approach"]), pose(v["stop"]), v["approach_node"], v.get("color", "grey"),
                          [tuple(p) for p in v.get("station_area", [])], v) for n, v in z.items()}
        params = g.get("params", {})
        return cls(g.get("frame", "map"), _resolve(g["map"], gpath.parent), params, nodes, edges, kinds, zones_,
                   list(params.get("keepout", [])), _return_spot(zraw, zones_))

    # ------------------------------------------------------------------ poses
    @property
    def robot_radius(self) -> float:
        return float(self.params.get("robot_radius", 0.19))

    def stations(self) -> list[str]:
        return [n for n, z in self.zones.items() if z.kind == "station"]

    def poses(self) -> dict[str, tuple[float, float, float]]:
        out: dict[str, tuple[float, float, float]] = {}
        for n, z in self.zones.items():
            out[n] = z.stop
            out[f"{n}_approach"] = z.approach
        drop = next((z for z in self.zones.values() if z.kind == "dropoff"), None)
        if drop:
            out["transfer"] = drop.stop
            out["transfer_staging"] = drop.approach
        dock = next((z for z in self.zones.values() if z.kind == "dock"), None)
        if dock:
            out["dock"] = dock.approach            # staging: the base docks itself from here
            out["dock_pose"] = dock.stop
        if self.return_spot:
            out["return_drop"] = self.zones[self.return_spot].stop
        return out

    def zone_of_pose(self, pose_name: str) -> Zone | None:
        aliases = {"transfer": "dropoff", "transfer_staging": "dropoff", "dock": "dock", "dock_pose": "dock",
                   "return_drop": self.return_spot or "return_bin"}
        name = pose_name[:-len("_approach")] if pose_name.endswith("_approach") else pose_name
        name = aliases.get(name, name)
        if name in self.zones:
            return self.zones[name]
        kind = {"dropoff": "dropoff", "dock": "dock", "return_bin": "return_bin"}.get(name)
        return next((z for z in self.zones.values() if z.kind == kind), None) if kind else None

    def in_zone(self, x: float, y: float, zone: str | Zone, radius: float | None = None) -> bool:
        """The robot's footprint at (x, y) is in or partly in the zone (team rule, 2026-11-29)."""
        z = self.zones[zone] if isinstance(zone, str) else zone
        return circle_overlaps_polygon(x, y, self.robot_radius if radius is None else radius, z.polygon)

    def in_keepout(self, x: float, y: float) -> bool:
        return any(point_in_polygon(x, y, k["polygon"]) for k in self.keepout)

    def node_for_goal(self, x: float, y: float) -> str | None:
        """The graph node a goal hangs on: the approach node of the zone whose stop / approach pose it is."""
        for z in self.zones.values():
            for p in (z.stop, z.approach):
                if math.hypot(p[0] - x, p[1] - y) < 0.05:
                    return z.approach_node
        return None
