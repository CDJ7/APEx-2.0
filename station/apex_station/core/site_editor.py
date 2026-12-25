"""Station editing for the Room 101 site: add, move, rename, recolour and remove delivery stations.

What a station is (``maps/apex_lab``): a zone in ``zones.yaml`` (stop pose where the robot parks, the zone
polygon it must reach, the drawn station mark, an approach pose / node) hung on the route graph in
``route_graph.yaml`` by a spur (junction on a loop edge -> approach node), plus a delivery destination in
``station/config/station.yaml``. This module edits exactly those three files:

* **Never the map.** ``room101_merged`` (the map the robot localises on) is only read - for clearance.
* **Comments stay.** Edits are line / block level on the YAML text, then re-parsed and verified.
* **Version history + undo.** Every save first copies the three files into ``<history>/<n>_<stamp>_<action>_<zone>``;
  :meth:`SiteEditor.undo` puts the newest copy back. A save that fails verification is rolled back at once.
* **Validation** (team rule): the robot's footprint + 0.20 m (= ``robot_radius + stop_distance``, 0.39 m from
  the robot's centre) clear of every mapped object at the stop pose and along the spur; outside the FlexBase
  keepout; not overlapping another zone; the spur 0.6-3 m long and not crossing another path; and the
  router must find a route from the drop-off to the new stop.

Callers (the HMI) also refuse to move / rename / remove a station that has an open delivery, and ask for the
admin PIN. A changed layout reaches the robot only after the orchestrator (or the built-in simulation)
restarts - it loads the files at start.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from apex_station.paths import ensure_apex_packages

ensure_apex_packages()

from apex_bringup.site import SITE_DIR, Site, point_in_polygon  # noqa: E402

Point = tuple[float, float]

COLORS = ["blue", "red", "magenta", "orange", "cyan", "yellow", "green", "grey"]
STOP_TO_APPROACH = 0.40          # approach node this far before the stop pose (as stations 1-3)
ZONE_HALF = 0.35                 # zone polygon: 0.70 m square round the stop (as stations 1-3)
AREA_GAP = 0.05                  # station mark starts robot_radius + stop_distance + this ahead of the stop
AREA_DEPTH, AREA_WIDTH = 0.30, 1.20
MIN_SPUR, MAX_SPUR = 0.60, 3.0
SNAP_NODE = 0.20                 # reuse an existing node when the junction would be this close to it
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,29}$")
FILES = ("route_graph.yaml", "zones.yaml", "station.yaml")


class EditError(ValueError):
    """An edit that cannot be done (message is safe to show)."""


@dataclass
class Station:
    zone: str                    # zones.yaml key, e.g. station_2
    name: str                    # display name / destination, e.g. "Station 2"
    color: str
    stop: tuple[float, float, float]


@dataclass
class Proposal:
    """A station placement worked out from a picked stop point, with everything that would be written."""

    zone: str
    name: str
    color: str
    stop: tuple[float, float, float]
    approach: tuple[float, float, float]
    approach_node: str
    junction: str
    junction_xy: Point
    junction_new: bool
    split_edge: str | None
    spur_edge: str
    polygon: list[Point]
    area: list[Point]
    clearance_m: float = 0.0
    issues: list[str] = field(default_factory=list)      # blocking
    notes: list[str] = field(default_factory=list)       # information

    @property
    def ok(self) -> bool:
        return not self.issues

    def shapes(self, color_hex: str, bad_hex: str) -> list[dict[str, Any]]:
        """Preview for the map (``MapCanvas.set_preview``)."""
        col = color_hex if self.ok else bad_hex
        sx, sy, syaw = self.stop
        return [
            {"kind": "poly", "pts": self.polygon, "color": col, "fill": 0.18, "dashed": not self.ok},
            {"kind": "poly", "pts": self.area, "color": col, "fill": 0.5},
            {"kind": "line", "pts": [self.junction_xy, self.approach[:2], (sx, sy)], "color": col, "width": 3.0,
             "dashed": True},
            {"kind": "line", "pts": [(sx, sy), (sx + 0.3 * math.cos(syaw), sy + 0.3 * math.sin(syaw))], "color": col},
            {"kind": "dot", "pts": [(sx, sy)], "color": col, "r": 0.07, "label": self.name},
            {"kind": "dot", "pts": [self.junction_xy], "color": col, "r": 0.06},
        ]


@dataclass
class Version:
    path: Path
    action: str
    zone: str
    when: str
    who: str


# ---------------------------------------------------------------------------- geometry helpers
def _foot(p: Point, a: Point, b: Point) -> tuple[Point, float, float]:
    """Closest point on segment a-b to p, its distance, and the position along the segment (0..1)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy or 1e-12
    u = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    f = (a[0] + u * dx, a[1] + u * dy)
    return f, math.hypot(p[0] - f[0], p[1] - f[1]), u


def _rect(center: Point, ux: float, uy: float, along: float, across: float) -> list[Point]:
    """Rectangle centred at ``center``: ``along`` m in direction (ux, uy), ``across`` m perpendicular."""
    vx, vy = -uy, ux
    cx, cy = center
    pts = []
    for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        pts.append((round(cx + sa * ux * along / 2 + sb * vx * across / 2, 2),
                    round(cy + sa * uy * along / 2 + sb * vy * across / 2, 2)))
    return pts


def _segments_cross(p1: Point, p2: Point, q1: Point, q2: Point) -> bool:
    def orient(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)
    o1, o2, o3, o4 = orient(p1, p2, q1), orient(p1, p2, q2), orient(q1, q2, p1), orient(q1, q2, p2)
    return o1 != o2 and o3 != o4 and 0 not in (o1, o2, o3, o4)


def _polys_overlap(a: list[Point], b: list[Point]) -> bool:
    if any(point_in_polygon(x, y, b) for x, y in a) or any(point_in_polygon(x, y, a) for x, y in b):
        return True
    ea = list(zip(a, a[1:] + a[:1]))
    eb = list(zip(b, b[1:] + b[:1]))
    return any(_segments_cross(p, q, r, s) for p, q in ea for r, s in eb)


def _fmt(v: float) -> str:
    return f"{v:.2f}"


# ---------------------------------------------------------------------------- YAML text edits (comments kept)
def _section(lines: list[str], key: str) -> tuple[int, int]:
    """Line range [start, end) of the indented body under a top-level ``key:``."""
    start = next((i for i, ln in enumerate(lines) if re.match(rf"^{re.escape(key)}:\s*(#.*)?$", ln)), None)
    if start is None:
        raise EditError(f"'{key}:' not found")
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if lines[i] and not lines[i].startswith((" ", "#")) and lines[i].strip():
            end = i
            break
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return start + 1, end


def _entry_line(lines: list[str], key: str, section: str) -> int | None:
    s, e = _section(lines, section)
    pat = re.compile(rf"^  {re.escape(key)}:\s")
    return next((i for i in range(s, e) if pat.match(lines[i])), None)


def graph_add_node(text: str, name: str, xy: Point, note: str, split_of: str | None = None) -> str:
    lines = text.split("\n")
    _s, e = _section(lines, "nodes")
    extra = f", split_of: {split_of}" if split_of else ""
    pad = " " * max(1, 7 - len(name))
    lines.insert(e, f"  {name}:{pad}{{xy: [{_fmt(xy[0])}, {_fmt(xy[1])}]{extra}, note: \"{note}\"}}")
    return "\n".join(lines)


def graph_add_edge(text: str, eid: str, a: str, b: str, kind: str, note: str = "") -> str:
    lines = text.split("\n")
    _s, e = _section(lines, "edges")
    lines.insert(e, _edge_line(eid, a, b, kind, note))
    return "\n".join(lines)


def _edge_line(eid: str, a: str, b: str, kind: str, note: str = "") -> str:
    pad = " " * max(1, 11 - len(eid))
    return f"  {eid}:{pad}{{from: {a}, to: {b}, kind: {kind}" + (f", note: \"{note}\"" if note else "") + "}"


def graph_replace_edge(text: str, eid: str, new_lines: list[str]) -> str:
    """Replace the edge line ``eid`` in place (keeps the file's order)."""
    lines = text.split("\n")
    i = _entry_line(lines, eid, "edges")
    if i is None:
        raise EditError(f"edges.{eid} not found")
    lines[i:i + 1] = new_lines
    return "\n".join(lines)


def graph_remove(text: str, section: str, key: str) -> str:
    lines = text.split("\n")
    i = _entry_line(lines, key, section)
    if i is None:
        raise EditError(f"{section}.{key} not found")
    del lines[i]
    return "\n".join(lines)


def zones_block(lines: list[str], name: str) -> tuple[int, int]:
    s, e = _section(lines, "zones")
    start = next((i for i in range(s, e) if re.match(rf"^  {re.escape(name)}:\s*(#.*)?$", lines[i])), None)
    if start is None:
        raise EditError(f"zone {name} not found")
    end = e
    for i in range(start + 1, e):
        if re.match(r"^  \S", lines[i]):
            end = i
            break
    return start, end


def zones_set(text: str, name: str, key: str, value: str) -> str:
    lines = text.split("\n")
    s, e = zones_block(lines, name)
    for i in range(s + 1, e):
        m = re.match(rf"^(    {re.escape(key)}:\s*)(\"[^\"]*\"|[^#\s][^#]*?)?(\s*#.*)?$", lines[i])
        if m:
            lines[i] = f"{m.group(1)}{value}{m.group(3) or ''}"
            return "\n".join(lines)
    raise EditError(f"zone {name}: {key} not found")


def zones_remove(text: str, name: str) -> str:
    lines = text.split("\n")
    s, e = zones_block(lines, name)
    del lines[s:e]
    return "\n".join(lines)


def zones_add(text: str, p: Proposal, note: str) -> str:
    lines = text.split("\n")
    _s, e = _section(lines, "zones")
    poly = ", ".join(f"[{_fmt(x)}, {_fmt(y)}]" for x, y in p.polygon)
    area = ", ".join(f"[{_fmt(x)}, {_fmt(y)}]" for x, y in p.area)
    ax, ay, ayaw = p.approach
    sx, sy, syaw = p.stop
    ux, uy = math.cos(syaw), math.sin(syaw)                  # label just beyond the station mark
    beyond = (sum(x for x, _ in p.area) / 4 + 0.40 * ux, sum(y for _, y in p.area) / 4 + 0.40 * uy)
    lx, ly = beyond
    block = [
        f"  {p.zone}:                  # {note}",
        f"    label: \"{p.name} ({p.color})\"",
        f"    color: {p.color}",
        "    kind: station",
        f"    station_area: [{area}]",
        f"    polygon: [{poly}]",
        f"    approach_node: {p.approach_node}",
        f"    approach: [{_fmt(ax)}, {_fmt(ay)}, {math.degrees(ayaw):.0f}]",
        f"    stop: [{_fmt(sx)}, {_fmt(sy)}, {math.degrees(syaw):.0f}]",
        f"    label_at: [{_fmt(lx)}, {_fmt(ly)}]",
    ]
    lines[e:e] = block
    return "\n".join(lines)


def dest_lines(text: str) -> tuple[list[str], int, int]:
    lines = text.split("\n")
    s, e = _section(lines, "destinations")
    return lines, s, e


def dest_set(text: str, name: str, zone: str) -> str:
    """Add or replace the destination that points at ``zone``."""
    lines, s, e = dest_lines(text)
    new = f"  {name}: {zone}"
    for i in range(s, e):
        m = re.match(r"^  ([^#:][^:]*):\s*(\S+)", lines[i])
        if m and m.group(2) == zone:
            lines[i] = new
            return "\n".join(lines)
    lines.insert(e, new)
    return "\n".join(lines)


def dest_remove(text: str, zone: str) -> str:
    lines, s, e = dest_lines(text)
    for i in range(s, e):
        m = re.match(r"^  ([^#:][^:]*):\s*(\S+)", lines[i])
        if m and m.group(2) == zone:
            del lines[i]
            return "\n".join(lines)
    return text


# ---------------------------------------------------------------------------- the editor
class SiteEditor:
    def __init__(self, station_yaml: Path, history_dir: Path, graph: Path | None = None, zones: Path | None = None,
                 who: str = "admin"):
        self.paths = {"route_graph.yaml": Path(graph or SITE_DIR / "route_graph.yaml"),
                      "zones.yaml": Path(zones or SITE_DIR / "zones.yaml"),
                      "station.yaml": Path(station_yaml)}
        self.history_dir = Path(history_dir)
        self.who = who
        self._occ: np.ndarray | None = None
        self._free_check = None
        self.reload()

    # ------------------------------------------------------------------ reading
    def texts(self) -> dict[str, str]:
        return {k: p.read_text() for k, p in self.paths.items()}

    def reload(self) -> None:
        self.site = Site.load(self.paths["route_graph.yaml"], self.paths["zones.yaml"])
        cfg = yaml.safe_load(self.paths["station.yaml"].read_text()) or {}
        self.destinations: dict[str, str] = dict(cfg.get("destinations", {}) or {})

    @property
    def need(self) -> float:
        p = self.site.params
        return float(p.get("robot_radius", 0.19)) + float(p.get("stop_distance", 0.20))

    def stations(self) -> list[Station]:
        by_zone = {v: k for k, v in self.destinations.items()}
        return [Station(n, by_zone.get(n, z.label.split(" (")[0]), z.color, z.stop)
                for n, z in self.site.zones.items() if z.kind == "station"]

    def name_of(self, zone: str) -> str:
        return next((s.name for s in self.stations() if s.zone == zone), zone)

    def _occupied(self) -> np.ndarray:
        """World coordinates of the map's occupied cells (read once; the map file is never written)."""
        if self._occ is None:
            from apex_bringup.align_map import FREE, OccMap
            m = OccMap.load(self.site.map_path)
            self._occ = m.occupied_points()
            self._map = m
            self._free_value = FREE
        return self._occ

    def clearance(self, pts: list[Point]) -> float:
        occ = self._occupied()
        if not len(occ):
            return 9.0
        best = 9.0
        for x, y in pts:
            near = occ[(np.abs(occ[:, 0] - x) < 1.5) & (np.abs(occ[:, 1] - y) < 1.5)]
            if len(near):
                best = min(best, float(np.sqrt(((near - (x, y)) ** 2).sum(1)).min()))
        return best

    def on_free_floor(self, x: float, y: float) -> bool:
        self._occupied()
        c, r, inside = self._map.world_to_pixel(np.array([[x, y]], float))
        return bool(inside[0]) and int(self._map.data[r[0], c[0]]) == self._free_value

    # ------------------------------------------------------------------ proposals
    def next_zone(self) -> tuple[str, int]:
        used = {int(m.group(1)) for n in self.site.zones if (m := re.match(r"station_(\d+)$", n))}
        n = 1
        while n in used:
            n += 1
        return f"station_{n}", n

    def propose(self, x: float, y: float, zone: str | None = None, name: str | None = None,
                color: str | None = None) -> Proposal:
        """Work out a station whose robot stop pose is (x, y). ``zone`` = an existing station being moved."""
        site = self.site
        if zone:                                   # moving: plan against the layout without this station
            site = self._site_from(self._remove_texts(self.texts(), zone))
        num = int(zone.split("_")[1]) if zone and re.match(r"station_\d+$", zone) else self.next_zone()[1]
        zone = zone or f"station_{num}"
        name = name or self.name_of(zone) if zone in self.site.zones else (name or f"Station {num}")
        used = [z.color for z in site.zones.values()]
        color = color or (self.site.zones[zone].color if zone in self.site.zones else
                          next((c for c in COLORS if c not in used), "grey"))
        # junction: closest point on a loop edge
        best = None
        for eid, (a, b) in site.edges.items():
            if site.edge_kind.get(eid, "loop") != "loop":
                continue
            f, d, u = _foot((x, y), site.nodes[a], site.nodes[b])
            if best is None or d < best[1]:
                best = (eid, d, f, u, a, b)
        if best is None:
            raise EditError("The route graph has no loop edges")
        eid, d, f, u, a, b = best
        issues, notes = [], []
        jx, jy = f
        junction, jnew, split = f"S{num}_J", True, eid
        for n in (a, b):
            if math.hypot(site.nodes[n][0] - jx, site.nodes[n][1] - jy) <= SNAP_NODE:
                junction, jnew, split = n, False, None
                jx, jy = site.nodes[n]
        d = math.hypot(x - jx, y - jy)
        ux, uy = ((x - jx) / d, (y - jy) / d) if d > 1e-6 else (0.0, 1.0)
        yaw = math.atan2(uy, ux)
        r = float(site.params.get("robot_radius", 0.19))
        need = self.need
        ax, ay = x - STOP_TO_APPROACH * ux, y - STOP_TO_APPROACH * uy
        polygon = _rect((x, y), ux, uy, 2 * ZONE_HALF, 2 * ZONE_HALF)
        ahead = need + AREA_GAP + AREA_DEPTH / 2
        area = _rect((x + ahead * ux, y + ahead * uy), ux, uy, AREA_DEPTH, AREA_WIDTH)
        p = Proposal(zone, name, color, (round(x, 2), round(y, 2), yaw), (round(ax, 2), round(ay, 2), yaw),
                     f"S{num}_A", junction, (round(jx, 2), round(jy, 2)), jnew, split, f"s{num}_spur", polygon, area,
                     issues=issues, notes=notes)
        # ---- checks
        if not NAME_RE.match(name):
            issues.append("Name: 1-30 letters, digits, space . _ -")
        others = {s.name.lower() for s in self.stations() if s.zone != zone}
        if name.lower() in others:
            issues.append(f"Another station is already called '{name}'")
        if color not in COLORS:
            issues.append(f"Colour must be one of {', '.join(COLORS)}")
        if d < MIN_SPUR:
            issues.append(f"Too close to the main path ({d:.2f} m) - the stop must be at least {MIN_SPUR:.1f} m "
                          "off the path so the robot can turn into it")
        if d > MAX_SPUR:
            issues.append(f"Too far from the main path ({d:.2f} m, at most {MAX_SPUR:.0f} m) - pick a point nearer "
                          "the loop")
        spur_pts = [(jx + (x - jx) * t / 40, jy + (y - jy) * t / 40) for t in range(41)]
        if any(site.in_keepout(px, py) for px, py in spur_pts + polygon + area):
            issues.append("Overlaps the FlexBase keepout (the robot never enters the guarding)")
        if not self.on_free_floor(x, y):
            issues.append("The stop is not on mapped free floor")
        stop_c = self.clearance([(x, y)])
        spur_c = self.clearance(spur_pts[2:-1]) if d > 0.2 else 9.0
        p.clearance_m = round(min(stop_c, spur_c), 2)
        if stop_c < need:
            issues.append(f"Stop: {stop_c:.2f} m from a mapped object - needs {need:.2f} m (robot {r:.2f} m + 0.20 m)")
        if spur_c < need:
            issues.append(f"Spur passes {spur_c:.2f} m from a mapped object - needs {need:.2f} m")
        for zn, z in site.zones.items():
            if zn == zone:
                continue
            if _polys_overlap(polygon, z.polygon) or _polys_overlap(area, z.polygon):
                issues.append(f"Overlaps {z.label.split(' (')[0]}")
            elif math.hypot(z.stop[0] - x, z.stop[1] - y) < 0.8:
                issues.append(f"Too close to {z.label.split(' (')[0]} (stops < 0.8 m apart)")
        for oe, (oa, ob) in site.edges.items():
            if oe == eid:
                continue
            pa, pb = site.nodes[oa], site.nodes[ob]
            if junction in (oa, ob):
                continue
            if _segments_cross((jx, jy), (x, y), pa, pb):
                issues.append(f"The spur would cross path '{oe}'")
        if not issues:
            if not self._routable(p):
                issues.append("The router finds no route from the drop-off to this stop")
        side = {"bottom": "bottom", "top": "top", "left": "left", "right": "right"}.get(eid.split("_")[0], eid)
        notes.append(f"Hangs on the {side} path ({eid}) at ({jx:.2f}, {jy:.2f})" +
                     ("" if jnew else f" - uses the existing node {junction}") + f"; spur {d:.2f} m")
        notes.append(f"Clearance {p.clearance_m:.2f} m (needs {need:.2f}, comfortable {need + 0.10:.2f})")
        notes.append(f"Robot faces {('east', 'north', 'west', 'south')[round(((math.degrees(yaw) % 360) / 90)) % 4]}"
                     " - toward the station mark")
        return p

    def _routable(self, p: Proposal) -> bool:
        try:
            texts = self._add_texts(self._remove_texts(self.texts(), p.zone) if p.zone in self.site.zones
                                    else self.texts(), p)
            site = self._site_from(texts)
            from apex_orchestrator.graph_router import GraphRouter
            router = GraphRouter.from_site(site)
            drop = next(z for z in site.zones.values() if z.kind == "dropoff")
            return bool(router.candidates(drop.stop[:2], p.stop[:2], 0.0))
        except Exception:  # noqa: BLE001 - shown as "no route"
            return False

    # ------------------------------------------------------------------ text transforms (pure)
    def _add_texts(self, texts: dict[str, str], p: Proposal) -> dict[str, str]:
        g, z, s = texts["route_graph.yaml"], texts["zones.yaml"], texts["station.yaml"]
        site = self._site_from(texts)
        stamp = time.strftime("%Y-%m-%d")
        if p.junction_new and p.split_edge:
            a, b = site.edges[p.split_edge]
            kind = site.edge_kind.get(p.split_edge, "loop")
            second = next(f"{p.split_edge}_{k}" for k in range(2, 99) if f"{p.split_edge}_{k}" not in site.edges)
            g = graph_add_node(g, p.junction, p.junction_xy, f"junction for {p.name} (station editor {stamp})",
                               split_of=p.split_edge)
            note = str(yaml.safe_load(g)["edges"][p.split_edge].get("note", ""))
            g = graph_replace_edge(g, p.split_edge, [_edge_line(p.split_edge, a, p.junction, kind, note),
                                                     _edge_line(second, p.junction, b, kind,
                                                                f"split at {p.junction} by the station editor")])
        g = graph_add_node(g, p.approach_node, p.approach[:2], f"{p.name} approach (station editor {stamp})")
        g = graph_add_edge(g, p.spur_edge, p.junction, p.approach_node, "spur")
        z = zones_add(z, p, f"added by the station editor {stamp}")
        s = dest_set(s, p.name, p.zone)
        return {"route_graph.yaml": g, "zones.yaml": z, "station.yaml": s}

    def _remove_texts(self, texts: dict[str, str], zone: str) -> dict[str, str]:
        site = self._site_from(texts)
        zn = site.zones.get(zone)
        if zn is None or zn.kind != "station":
            raise EditError(f"{zone} is not a delivery station")
        g = texts["route_graph.yaml"]
        graph = yaml.safe_load(g)
        nodes, edges = dict(graph["nodes"]), dict(graph["edges"])
        other_approach = {z.approach_node for n, z in site.zones.items() if n != zone}

        def degree(n: str) -> list[str]:
            return [e for e, v in edges.items() if n in (v["from"], v["to"])]

        # drop the approach node and walk back along spur-only dead ends
        todo = [zn.approach_node]
        while todo:
            n = todo.pop()
            if n not in nodes or n in other_approach:
                continue
            es = degree(n)
            if n != zn.approach_node and (len(es) != 1 or edges[es[0]].get("kind") != "spur"):
                continue
            for e in es:
                other = edges[e]["to"] if edges[e]["from"] == n else edges[e]["from"]
                g = graph_remove(g, "edges", e)
                del edges[e]
                todo.append(other)
            g = graph_remove(g, "nodes", n)
            del nodes[n]
        # merge a junction the editor split back into one edge
        for n, v in list(nodes.items()):
            split = v.get("split_of")
            es = degree(n)
            if split and len(es) == 2 and all(edges[e].get("kind", "loop") == "loop" for e in es):
                e1 = next((e for e in es if edges[e]["to"] == n), None)
                e2 = next((e for e in es if edges[e]["from"] == n), None)
                if not e1 or not e2:
                    continue
                a, b = edges[e1]["from"], edges[e2]["to"]
                keep = e1 if e1 == split else e2
                note = str(edges[keep].get("note", ""))
                g = graph_replace_edge(g, keep, [_edge_line(split, a, b, "loop", note)])
                g = graph_remove(g, "edges", e2 if keep == e1 else e1)
                for e in (e1, e2):
                    del edges[e]
                g = graph_remove(g, "nodes", n)
                del nodes[n]
                edges[split] = {"from": a, "to": b, "kind": "loop", "note": note}
        return {"route_graph.yaml": g, "zones.yaml": zones_remove(texts["zones.yaml"], zone),
                "station.yaml": dest_remove(texts["station.yaml"], zone)}

    def _site_from(self, texts: dict[str, str]) -> Site:
        with tempfile.TemporaryDirectory() as d:
            gp, zp = Path(d) / "route_graph.yaml", Path(d) / "zones.yaml"
            gp.write_text(texts["route_graph.yaml"])
            zp.write_text(texts["zones.yaml"])
            return Site.load(gp, zp)

    # ------------------------------------------------------------------ saving
    def _snapshot(self, action: str, zone: str) -> Path:
        self.history_dir.mkdir(parents=True, exist_ok=True)
        seq = 1 + max((int(x.name.split("_")[0]) for x in self.history_dir.iterdir()
                       if x.is_dir() and x.name.split("_")[0].isdigit()), default=0)
        d = self.history_dir / f"{seq:05d}_{time.strftime('%Y%m%d-%H%M%S')}_{action}_{zone}"
        d.mkdir(parents=True)
        for k, p in self.paths.items():
            shutil.copy2(p, d / k)
        (d / "meta.json").write_text(json.dumps({"action": action, "zone": zone, "who": self.who,
                                                 "when": time.strftime("%Y-%m-%d %H:%M:%S")}) + "\n")
        return d

    def _write(self, texts: dict[str, str], action: str, zone: str, expect: dict[str, Any]) -> Version:
        snap = self._snapshot(action, zone)
        try:
            for k, t in texts.items():
                self.paths[k].write_text(t)
            self.reload()
            self._verify(expect)
        except Exception as exc:
            for k in FILES:
                shutil.copy2(snap / k, self.paths[k])
            shutil.rmtree(snap, ignore_errors=True)
            self.reload()
            raise EditError(f"Not saved - the result did not check out ({exc}); files restored") from exc
        return self._version(snap)

    def _verify(self, expect: dict[str, Any]) -> None:
        zone = expect["zone"]
        if expect.get("removed"):
            if zone in self.site.zones or zone in self.destinations.values():
                raise EditError(f"{zone} still present")
            return
        z = self.site.zones.get(zone)
        if z is None:
            raise EditError(f"{zone} missing after the edit")
        if self.destinations.get(expect["name"]) != zone:
            raise EditError("destination not written")
        if z.color != expect["color"]:
            raise EditError("colour not written")
        if "stop" in expect:
            from apex_orchestrator.graph_router import GraphRouter
            drop = next(q for q in self.site.zones.values() if q.kind == "dropoff")
            if not GraphRouter.from_site(self.site).candidates(drop.stop[:2], z.stop[:2], 0.0):
                raise EditError("no route to the station")

    def add(self, p: Proposal) -> Version:
        if not p.ok:
            raise EditError("; ".join(p.issues))
        if p.zone in self.site.zones:
            raise EditError(f"{p.zone} exists - use move")
        return self._write(self._add_texts(self.texts(), p), "add", p.zone,
                           {"zone": p.zone, "name": p.name, "color": p.color, "stop": p.stop})

    def move(self, p: Proposal) -> Version:
        if not p.ok:
            raise EditError("; ".join(p.issues))
        texts = self._add_texts(self._remove_texts(self.texts(), p.zone), p)
        return self._write(texts, "move", p.zone, {"zone": p.zone, "name": p.name, "color": p.color, "stop": p.stop})

    def remove(self, zone: str) -> Version:
        if len(self.stations()) <= 1:
            raise EditError("The last station cannot be removed")
        if zone == self.site.return_spot:
            raise EditError(f"{self.name_of(zone)} is where damaged parts go back (return_spot in zones.yaml) - "
                            "change return_spot first")
        return self._write(self._remove_texts(self.texts(), zone), "remove", zone, {"zone": zone, "removed": True})

    def rename(self, zone: str, name: str) -> Version:
        name = name.strip()
        if not NAME_RE.match(name):
            raise EditError("Name: 1-30 letters, digits, space . _ -")
        if any(s.name.lower() == name.lower() for s in self.stations() if s.zone != zone):
            raise EditError(f"Another station is already called '{name}'")
        z = self.site.zones.get(zone)
        if z is None or z.kind != "station":
            raise EditError(f"{zone} is not a delivery station")
        t = self.texts()
        t["zones.yaml"] = zones_set(t["zones.yaml"], zone, "label", f"\"{name} ({z.color})\"")
        t["station.yaml"] = dest_set(t["station.yaml"], name, zone)
        return self._write(t, "rename", zone, {"zone": zone, "name": name, "color": z.color})

    def recolour(self, zone: str, color: str) -> Version:
        if color not in COLORS:
            raise EditError(f"Colour must be one of {', '.join(COLORS)}")
        z = self.site.zones.get(zone)
        if z is None or z.kind != "station":
            raise EditError(f"{zone} is not a delivery station")
        name = self.name_of(zone)
        t = self.texts()
        t["zones.yaml"] = zones_set(zones_set(t["zones.yaml"], zone, "color", color), zone, "label",
                                    f"\"{name} ({color})\"")
        return self._write(t, "recolour", zone, {"zone": zone, "name": name, "color": color})

    # ------------------------------------------------------------------ history
    def _version(self, d: Path) -> Version:
        try:
            meta = json.loads((d / "meta.json").read_text())
        except (OSError, ValueError):
            meta = {}
        return Version(d, meta.get("action", "?"), meta.get("zone", "?"), meta.get("when", ""),
                       meta.get("who", ""))

    def history(self) -> list[Version]:
        if not self.history_dir.exists():
            return []
        dirs = sorted((d for d in self.history_dir.iterdir() if d.is_dir() and (d / "meta.json").exists()),
                      key=lambda d: d.name, reverse=True)
        return [self._version(d) for d in dirs]

    def undo(self) -> Version:
        """Put the files back as they were before the newest saved edit."""
        hist = self.history()
        if not hist:
            raise EditError("Nothing to undo")
        v = hist[0]
        for k in FILES:
            shutil.copy2(v.path / k, self.paths[k])
        shutil.rmtree(v.path, ignore_errors=True)
        self.reload()
        return v


def regenerate_outputs(graph: Path | None = None) -> list[str]:
    """Rebuild what is generated from the route graph + zones (preferred-path mask, labelled picture, report,
    Room 101 Gazebo worlds) so their --check stays green. Never touches the map itself."""
    from apex_bringup import generate_site, route_layout
    done = []
    args = ["--graph", str(graph)] if graph else []
    try:
        import matplotlib  # noqa: F401 - only for the labelled picture
    except ImportError:
        args.append("--no-images")
    route_layout.main(args)
    done.append("route_layout")
    if not graph:                                     # worlds only for the package's own files
        generate_site.main([])
        done.append("generate_site")
    return done
