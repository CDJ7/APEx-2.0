"""Route layout on the real Room 101 map: route graph, zones, clearance check, preferred-path mask.

    ros2 run apex_bringup route_layout                      # check + regenerate mask / labeled image / report
    ros2 run apex_bringup route_layout --check              # exit 1 if a generated file is stale
    ros2 run apex_bringup route_layout --drawing docs/maps/apex_layout_drawn.png   # + measure a hand drawing

Sources (hand-edited, reviewed with the team - the drawing is only the starting point):

    maps/apex_lab/route_graph.yaml   main path as a graph: nodes (corners, junctions, approach poses),
                                     straight edges with ids (edges can be marked blocked later)
    maps/apex_lab/zones.yaml         drop-off, stations, dock: polygon, approach pose, stop pose

Everything is in the frame of the map the robot localises on - the team's merged Room 101 map
(``apex_mapping/Connor_Room101/maps/room101_merged.yaml``, room frame: origin at the floor's
lower-left corner, x along the long wall). That map is **never modified**; everything here is a
separate layer on top of it.

Generated (``maps/apex_lab/``):

    preferred_path_mask.{pgm,yaml}   Nav2 costmap filter mask (KeepoutFilter, mode scale): free along the
                                     main path, a non-lethal cost elsewhere - the planner prefers the path
                                     but may leave it
    apex_lab_labeled.png             for people (docs, station GUI): map + path + zones + labels
    route_report.json                clearance per edge and pose, free-space check

The **drawing measurement** (``--drawing``) registers a screenshot of the merged-map figure (the
``room101_merge.png`` style: matplotlib axes whose extent is the map extent) to the map, checks the
fit, and reports every colour stroke in room coordinates - see docs/ROUTE_LAYOUT.md.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

try:
    from apex_bringup.align_map import OccMap
except ImportError:  # pragma: no cover - run as a plain script
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from apex_bringup.align_map import OccMap
from apex_bringup.paths import package_file, share_dir  # noqa: E402

FREE, UNKNOWN, OCCUPIED = 254, 205, 0
LAYOUT_DIR = share_dir() / "maps" / "apex_lab"
ZONE_COLOURS = {"green": "#1e9e3a", "blue": "#1f4fd6", "red": "#d62728", "magenta": "#c71fc7",
                "grey": "#555555", "cyan": "#13b5c8"}


# ---------------------------------------------------------------------- data
@dataclass
class Graph:
    frame: str
    map_path: Path
    params: dict
    nodes: dict[str, tuple[float, float]]
    node_info: dict[str, dict]
    edges: dict[str, tuple[str, str]]
    edge_info: dict[str, dict]

    def seg(self, eid: str) -> tuple[np.ndarray, np.ndarray]:
        a, b = self.edges[eid]
        return np.array(self.nodes[a], float), np.array(self.nodes[b], float)

    def length(self, eid: str) -> float:
        a, b = self.seg(eid)
        return float(np.linalg.norm(b - a))


def _resolve(entry, base: Path) -> Path:
    if isinstance(entry, dict):
        return package_file(entry["package"], entry["path"])
    p = Path(entry)
    return p if p.is_absolute() else base / p


def load_graph(path: Path | None = None) -> Graph:
    path = Path(path or LAYOUT_DIR / "route_graph.yaml")
    raw = yaml.safe_load(path.read_text())
    nodes = {n: (float(v["xy"][0]), float(v["xy"][1])) for n, v in raw["nodes"].items()}
    edges = {e: (v["from"], v["to"]) for e, v in raw["edges"].items()}
    for e, (a, b) in edges.items():
        if a not in nodes or b not in nodes:
            raise ValueError(f"edge {e}: unknown node {a if a not in nodes else b}")
    return Graph(raw["frame"], _resolve(raw["map"], path.parent), raw.get("params", {}), nodes, raw["nodes"],
                 edges, raw["edges"])


def load_zones(path: Path | None = None) -> dict[str, dict]:
    path = Path(path or LAYOUT_DIR / "zones.yaml")
    return yaml.safe_load(path.read_text())["zones"]


# ---------------------------------------------------------------------- geometry
def distance_field(mask: np.ndarray, res: float, cap: float = 3.0) -> np.ndarray:
    """Euclidean distance (m) from every cell centre to the nearest True cell (exact, chunked brute force
    over the True cells' boundary)."""
    h, w = mask.shape
    pts = np.argwhere(mask).astype(float)
    if not len(pts):
        return np.full(mask.shape, cap)
    # boundary cells only (interior cells are never the nearest)
    pad = np.pad(mask, 1, constant_values=False)
    inner = pad[1:-1, 1:-1] & pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:]
    pts = np.argwhere(mask & ~inner).astype(float)
    rr, cc = np.mgrid[0:h, 0:w]
    grid = np.stack([rr.ravel(), cc.ravel()], -1).astype(float)
    out = np.empty(len(grid))
    for i in range(0, len(grid), 4096):
        g = grid[i:i + 4096]
        d2 = ((g[:, None, :] - pts[None, :, :]) ** 2).sum(-1)
        out[i:i + 4096] = np.sqrt(d2.min(1))
    return np.minimum(out.reshape(h, w) * res, cap)


def _sample(a: np.ndarray, b: np.ndarray, step: float) -> np.ndarray:
    n = max(2, int(np.ceil(np.linalg.norm(b - a) / step)) + 1)
    return a + (b - a) * np.linspace(0.0, 1.0, n)[:, None]


def _lookup(m: OccMap, field: np.ndarray, pts: np.ndarray) -> np.ndarray:
    c, r, inside = m.world_to_pixel(pts)
    out = np.zeros(len(pts))
    out[inside] = field[r[inside], c[inside]]
    return out


def _values(m: OccMap, pts: np.ndarray) -> np.ndarray:
    c, r, inside = m.world_to_pixel(pts)
    out = np.full(len(pts), UNKNOWN)
    out[inside] = m.data[r[inside], c[inside]]
    return out


def _nearest_obstacle(m: OccMap, p: np.ndarray, radius: float = 3.0) -> list[float] | None:
    occ = np.argwhere(m.data == OCCUPIED)
    if not len(occ):
        return None
    xy = m.pixel_to_world(occ[:, 1], occ[:, 0])
    d = np.linalg.norm(xy - p, axis=1)
    i = int(d.argmin())
    return [round(float(xy[i, 0]), 2), round(float(xy[i, 1]), 2)] if d[i] <= radius else None


# ---------------------------------------------------------------------- checks
def clearance_report(g: Graph, zones: dict[str, dict], m: OccMap) -> dict:
    """Clearance (m, path centre line to the nearest occupied cell) for every edge and pose; also
    to unseen floor (unknown inside the room). Status per the route's params:
    ok >= need + margin, tight >= need, fail < need, with need = robot radius + stop distance."""
    p = g.params
    need = float(p["robot_radius"]) + float(p["stop_distance"])
    want = need + float(p["clearance_margin"])
    res = m.resolution
    d_occ = distance_field(m.data == OCCUPIED, res)
    d_unk = distance_field(m.data == UNKNOWN, res)

    def status(c: float) -> str:
        return "ok" if c >= want - 1e-9 else ("tight" if c >= need - 1e-9 else "FAIL")

    edges = {}
    for eid in g.edges:
        a, b = g.seg(eid)
        pts = _sample(a, b, res / 2)
        dc = _lookup(m, d_occ, pts)
        du = _lookup(m, d_unk, pts)
        vals = _values(m, pts)
        i = int(dc.argmin())
        edges[eid] = {"from": g.edges[eid][0], "to": g.edges[eid][1], "length_m": round(g.length(eid), 2),
                      "clearance_m": round(float(dc.min()), 2), "at": [round(float(v), 2) for v in pts[i]],
                      "nearest_obstacle": _nearest_obstacle(m, pts[i]),
                      "clearance_to_unseen_m": round(float(du.min()), 2),
                      "on_free_floor": bool((vals == FREE).all()), "status": status(float(dc.min()))}
    poses = {}
    for zname, z in zones.items():
        for kind in ("approach", "stop"):
            if kind not in z:
                continue
            x, y = z[kind][:2]
            pt = np.array([[x, y]], float)
            c = float(_lookup(m, d_occ, pt)[0])
            poses[f"{zname}.{kind}"] = {"pose": z[kind], "clearance_m": round(c, 2),
                                        "nearest_obstacle": _nearest_obstacle(m, pt[0]),
                                        "on_free_floor": bool(_values(m, pt)[0] == FREE),
                                        "status": "dock contact (base docking)" if z.get("kind") == "dock"
                                        and kind == "stop" else status(c)}
    return {"need_m": round(need, 3), "comfortable_m": round(want, 3), "edges": edges, "poses": poses}


def polygon_mask(m: OccMap, poly: list) -> np.ndarray:
    """Cells of ``m`` whose centre lies inside the polygon (any simple polygon, even-odd rule)."""
    cols, rows = np.meshgrid(np.arange(m.w), np.arange(m.h))
    xy = m.pixel_to_world(cols, rows)
    x, y = xy[..., 0], xy[..., 1]
    inside = np.zeros(x.shape, dtype=bool)
    pts = [tuple(map(float, p)) for p in poly]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        crosses = ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1)
        inside ^= crosses
    return inside


def point_in_polygon(x: float, y: float, poly: list) -> bool:
    inside = False
    pts = [tuple(map(float, p)) for p in poly]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside


# ---------------------------------------------------------------------- preferred-path mask
def preferred_path_mask(g: Graph, m: OccMap) -> OccMap:
    """KeepoutFilter mask (map_server ``mode: scale``): 0 % along the path corridor, rising to
    ``off_path_cost_pct`` away from it. Never lethal - leaving the path is allowed, just dearer - except the
    ``keepout`` polygons (the FlexBase guarding + clearance), which are lethal.

    Nav2 (jazzy): map_server scale mode turns a grey p (with free_thresh 0, occupied_thresh 1) into
    occupancy 100·(255-p)/255; CostmapFilter::getMaskCost turns occupancy o into cost o·254/100;
    KeepoutFilter writes it where it is higher than the existing cost. 35 % -> cost 89 (lethal 254)."""
    p = g.params["preferred_path"]
    half, ramp, pct = float(p["corridor_half_width"]), float(p["ramp"]), float(p["off_path_cost_pct"])
    cols, rows = np.meshgrid(np.arange(m.w), np.arange(m.h))
    xy = m.pixel_to_world(cols, rows).reshape(-1, 2)
    d = np.full(len(xy), np.inf)
    for eid in g.edges:
        a, b = g.seg(eid)
        ab = b - a
        t = np.clip(((xy - a) @ ab) / max(ab @ ab, 1e-12), 0.0, 1.0)
        d = np.minimum(d, np.linalg.norm(xy - (a + t[:, None] * ab), axis=1))
    occ_pct = np.clip((d - half) / ramp, 0.0, 1.0) * pct                       # 0..pct %
    pix = np.round(255.0 - occ_pct / 100.0 * 255.0).astype(np.uint8)
    pix = np.minimum(pix, 254)                                                 # 254 = 0 %
    data = pix.reshape(m.h, m.w)
    for k in g.params.get("keepout", []):                                      # FlexBase etc.: lethal
        data[polygon_mask(m, k["polygon"])] = 0
    # (no "unknown" cells: map_server's scale mode only knows unknown from a transparent pixel, and
    #  outside the room the localisation map's walls already stop the planner)
    return OccMap(data, m.resolution, m.origin,
                  {"mode": "scale", "negate": 0, "occupied_thresh": 1.0, "free_thresh": 0.0})


# ---------------------------------------------------------------------- pictures
def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def draw_labeled(g: Graph, zones: dict[str, dict], m: OccMap, png: Path, title: str | None = None,
                 drawn: dict[str, np.ndarray] | None = None, ax=None, report: dict | None = None) -> None:
    plt = _plt()
    from matplotlib.patches import FancyArrowPatch, Polygon
    own = ax is None
    if own:
        fig, ax = plt.subplots(figsize=(14, 7.6))
    ox, oy = m.origin[0], m.origin[1]
    ext = (ox, ox + m.w * m.resolution, oy, oy + m.h * m.resolution)
    ax.imshow(m.data, cmap="gray", vmin=0, vmax=255, extent=ext, origin="upper", interpolation="nearest")
    if drawn:
        for colour, pts in drawn.items():
            ax.scatter(pts[::7, 0], pts[::7, 1], s=1, color=ZONE_COLOURS.get(colour, colour), alpha=0.25)
    for eid, (a, b) in g.edges.items():
        pa, pb = g.nodes[a], g.nodes[b]
        info = g.edge_info[eid]
        st = (report or {}).get("edges", {}).get(eid, {}).get("status", "ok")
        col = {"ok": ZONE_COLOURS["cyan"], "tight": "#f39c12", "FAIL": "#e74c3c"}[st]
        ax.plot([pa[0], pb[0]], [pa[1], pb[1]], "-", color=col, lw=3 if info.get("kind") != "spur" else 2,
                solid_capstyle="round", zorder=3)
        mx, my = (pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2
        ax.annotate(eid, (mx, my), fontsize=6, color="#0b5560", ha="center", va="center", zorder=5,
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8))
    for n, (x, y) in g.nodes.items():
        ax.plot(x, y, "o", ms=4, color="#0b5560", zorder=4)
    for zname, z in zones.items():
        col = ZONE_COLOURS.get(z.get("color", "grey"), "#555")
        if "polygon" in z:
            ax.add_patch(Polygon(z["polygon"], closed=True, fc=col, ec=col, alpha=0.18, lw=1.5, zorder=2))
            ax.add_patch(Polygon(z["polygon"], closed=True, fill=False, ec=col, lw=1.5, zorder=2))
        if "station_area" in z:
            ax.add_patch(Polygon(z["station_area"], closed=True, fc=col, ec="black", alpha=0.75, lw=0.8, zorder=2))
        for kind, mk in (("approach", "s"), ("stop", "o")):
            if kind in z:
                x, y, yaw = z[kind]
                ax.plot(x, y, mk, ms=6 if kind == "stop" else 4, color=col, mec="black", mew=0.6, zorder=6)
                if kind == "stop":
                    ax.add_patch(FancyArrowPatch((x, y), (x + 0.35 * math.cos(math.radians(yaw)),
                                                          y + 0.35 * math.sin(math.radians(yaw))),
                                                 arrowstyle="-|>", mutation_scale=10, color="black", zorder=7))
        lx, ly = z.get("label_at", z["stop"][:2])
        ax.annotate(z["label"], (lx, ly), fontsize=8, fontweight="bold", color=col, ha="center", va="center",
                    zorder=8, bbox=dict(boxstyle="round,pad=0.2", fc="white", ec=col, alpha=0.9))
    for k in g.params.get("keepout", []):
        ax.add_patch(Polygon(k["polygon"], closed=True, fill=False, ec="#f39c12", lw=1.6, ls="--", hatch="//",
                             zorder=2))
    for lab in g.params.get("labels", []):
        ax.annotate(lab["text"], lab["at"], fontsize=7.5, ha="center", va="center", color="#333",
                    zorder=8, bbox=dict(boxstyle="round,pad=0.2", fc="#fff8dc", ec="#999", alpha=0.9))
    ax.set_xlim(ext[0], ext[1])
    ax.set_ylim(ext[2], ext[3])
    ax.set_aspect("equal")
    ax.set_xlabel("x (m, room frame = map frame of room101_merged)")
    ax.set_ylabel("y (m)")
    ax.set_title(title or "APEx main path and zones on the Room 101 map (cyan ok, orange tight, red fail)",
                 fontsize=10)
    if own:
        fig.savefig(png, dpi=140, bbox_inches="tight")
        plt.close(fig)


def side_by_side(drawing: Path, g: Graph, zones: dict, m: OccMap, report: dict, png: Path) -> None:
    """The team's drawing (left) next to the cleaned, labeled layout (right)."""
    plt = _plt()
    import matplotlib.image as mpimg
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(22, 6.4), gridspec_kw={"width_ratios": [1, 1.12]})
    a1.imshow(mpimg.imread(drawing))
    a1.set_axis_off()
    a1.set_title("as drawn (docs/maps/apex_layout_drawn.png)", fontsize=11)
    draw_labeled(g, zones, m, png, ax=a2, report=report,
                 title="cleaned: straightened path, zones, stop poses (arrows) - DRAFT for checkpoint 1")
    fig.tight_layout()
    fig.savefig(png, dpi=110, bbox_inches="tight")
    plt.close(fig)


def mask_preview(g: Graph, m: OccMap, png: Path) -> None:
    plt = _plt()
    mask = preferred_path_mask(g, m)
    fig, ax = plt.subplots(figsize=(12, 6.4))
    ox, oy = m.origin[0], m.origin[1]
    ext = (ox, ox + m.w * m.resolution, oy, oy + m.h * m.resolution)
    pct = (255.0 - mask.data.astype(float)) / 255.0 * 100.0
    pct = np.where(mask.data >= 254, 0.0, pct)
    im = ax.imshow(pct, cmap="magma_r", vmin=0, vmax=100, extent=ext, origin="upper", interpolation="nearest")
    occ = np.where(m.data == OCCUPIED, 1.0, np.nan)
    ax.imshow(occ, cmap="Greys", vmin=0, vmax=1, extent=ext, origin="upper", alpha=0.6, interpolation="nearest")
    fig.colorbar(im, ax=ax, label="extra cost (% of lethal) from the preferred-path mask")
    ax.set_title("preferred-path mask (walls / objects from the map in grey for reference; never lethal)", fontsize=10)
    ax.set_aspect("equal")
    fig.savefig(png, dpi=110, bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------------- the hand drawing
def measure_drawing(png: Path, m: OccMap, colours: dict[str, tuple[int, int, int]] | None = None) -> dict:
    """Register a screenshot of a matplotlib figure of ``m`` (axes extent = map extent) and return the
    colour strokes in map coordinates, plus the registration quality."""
    import matplotlib.image as mpimg
    im = mpimg.imread(png)[..., :3]
    im = (im * 255).astype(int) if im.max() <= 1.0 else im.astype(int)
    r, gch, b = im[..., 0], im[..., 1], im[..., 2]
    dark = im.sum(-1) < 150
    # axes frame = the dark rows / columns that run (almost) the full plot width / height (the spines)
    def spines(counts: np.ndarray) -> tuple[float, float]:
        idx = np.nonzero(counts >= 0.9 * counts.max())[0]
        groups = np.split(idx, np.nonzero(np.diff(idx) > 3)[0] + 1)
        if len(groups) < 2:
            raise ValueError("cannot find the plot frame in the drawing")
        return float(groups[0].mean()), float(groups[-1].mean())
    yt, yb = spines(dark.sum(1))
    xl, xr = spines(dark.sum(0))
    ox, oy = m.origin[0], m.origin[1]
    W, H = m.w * m.resolution, m.h * m.resolution
    inner = dark.copy()
    inner[: int(yt) + 6] = False
    inner[int(yb) - 5:] = False
    inner[:, : int(xl) + 6] = False
    inner[:, int(xr) - 5:] = False
    ys, xs = np.nonzero(inner)

    def tf(dx: float, dy: float):
        return lambda px, py: (ox + (px - xl - dx) / (xr - xl) * W, oy + H - (py - yt - dy) / (yb - yt) * H)

    best = (-1.0, 0.0, 0.0)
    for dx in np.arange(-3, 3.01, 0.5):
        for dy in np.arange(-3, 3.01, 0.5):
            X, Y = tf(dx, dy)(xs, ys)
            c, rr, ins = m.world_to_pixel(np.stack([X, Y], -1))
            s = float((m.data[rr[ins], c[ins]] == OCCUPIED).mean())
            if s > best[0]:
                best = (s, float(dx), float(dy))
    f = tf(best[1], best[2])
    colours = colours or {"cyan": ((r < 80) & (gch > 200) & (b > 200)),
                          "red": ((r > 200) & (gch < 60) & (b < 60)),
                          "blue": ((r < 40) & (gch < 60) & (b > 200)),
                          "magenta": ((r > 200) & (gch < 100) & (b > 200)),
                          "green": ((r < 60) & (gch > 180) & (b < 60))}
    strokes = {}
    for name, mask in colours.items():
        py, px = np.nonzero(mask)
        if len(px):
            X, Y = f(px, py)
            strokes[name] = np.stack([X, Y], -1)
    px_per_m = (xr - xl) / W
    return {"frame_px": {"left": xl, "right": xr, "top": yt, "bottom": yb},
            "shift_px": [best[1], best[2]], "px_per_m": round(px_per_m, 2),
            "dark_on_occupied": round(best[0], 3), "strokes": strokes}


def stroke_summary(strokes: dict[str, np.ndarray]) -> dict:
    out = {}
    for k, p in strokes.items():
        out[k] = {"pixels": int(len(p)), "x": [round(float(p[:, 0].min()), 2), round(float(p[:, 0].max()), 2)],
                  "y": [round(float(p[:, 1].min()), 2), round(float(p[:, 1].max()), 2)],
                  "centre": [round(float(p[:, 0].mean()), 2), round(float(p[:, 1].mean()), 2)]}
    return out


# ---------------------------------------------------------------------- CLI
def outputs(g: Graph, zones: dict, m: OccMap, out_dir: Path) -> tuple[dict[Path, bytes], dict]:
    import io
    files: dict[Path, bytes] = {}
    mask = preferred_path_mask(g, m)
    buf = io.BytesIO()
    h, w = mask.data.shape
    buf.write(f"P5\n# generated by apex_bringup/route_layout.py from route_graph.yaml\n{w} {h}\n255\n".encode())
    buf.write(mask.data.tobytes())
    files[out_dir / "preferred_path_mask.pgm"] = buf.getvalue()
    meta = {"image": "preferred_path_mask.pgm", "mode": "scale", "resolution": float(m.resolution),
            "origin": [round(float(m.origin[0]), 4), round(float(m.origin[1]), 4), 0.0], "negate": 0,
            "occupied_thresh": 1.0, "free_thresh": 0.0}
    files[out_dir / "preferred_path_mask.yaml"] = (
        "# GENERATED by route_layout.py from route_graph.yaml - Nav2 KeepoutFilter mask (preferred path).\n"
        "# Same grid as the localisation map. 254 = on the path (no extra cost), darker = dearer, never lethal.\n"
        + yaml.safe_dump(meta, sort_keys=False)).encode()
    report = clearance_report(g, zones, m)
    files[out_dir / "route_report.json"] = (json.dumps(report, indent=2) + "\n").encode()
    return files, report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--graph", help="route_graph.yaml (default: the package's maps/apex_lab/)")
    ap.add_argument("--zones", help="zones.yaml")
    ap.add_argument("--out-dir", help="where generated files go (default: next to route_graph.yaml)")
    ap.add_argument("--check", action="store_true", help="exit 1 if the mask / report are stale")
    ap.add_argument("--drawing", help="a hand-drawn screenshot of the map figure to measure")
    ap.add_argument("--no-images", action="store_true", help="skip the PNG pictures")
    args = ap.parse_args(argv)
    gpath = Path(args.graph) if args.graph else LAYOUT_DIR / "route_graph.yaml"
    g = load_graph(gpath)
    zones = load_zones(Path(args.zones) if args.zones else gpath.parent / "zones.yaml")
    m = OccMap.load(g.map_path)
    out_dir = Path(args.out_dir) if args.out_dir else gpath.parent
    files, report = outputs(g, zones, m, out_dir)
    if args.check:
        stale = [p for p, d in files.items() if not p.exists() or p.read_bytes() != d]
        for p in stale:
            print("STALE", p)
        return 1 if stale else 0
    out_dir.mkdir(parents=True, exist_ok=True)
    for p, d in files.items():
        p.write_bytes(d)
        print("wrote", p)
    print(f"clearance needed (robot radius + stop distance): {report['need_m']} m, comfortable: {report['comfortable_m']} m")
    for eid, e in report["edges"].items():
        print(f"  {eid:<14} {e['length_m']:5.2f} m  clearance {e['clearance_m']:.2f} m  {e['status']:<5}"
              f"  at {e['at']}  obstacle {e['nearest_obstacle']}{'' if e['on_free_floor'] else '  NOT ALL ON FREE FLOOR'}")
    for k, v in report["poses"].items():
        print(f"  {k:<20} clearance {v['clearance_m']:.2f} m  {v['status']}{'' if v['on_free_floor'] else '  NOT ON FREE FLOOR'}")
    if not args.no_images:
        draw_labeled(g, zones, m, out_dir / "apex_lab_labeled.png", report=report)
        print("wrote", out_dir / "apex_lab_labeled.png")
    if args.drawing:
        meas = measure_drawing(Path(args.drawing), m)
        summ = {k: v for k, v in meas.items() if k != "strokes"}
        summ["strokes"] = stroke_summary(meas["strokes"])
        stem = Path(args.drawing).with_suffix("")
        Path(f"{stem}_measured.json").write_text(json.dumps(summ, indent=2) + "\n")
        print("drawing registration: dark pixels on occupied map cells", meas["dark_on_occupied"],
              "shift", meas["shift_px"], "px,", meas["px_per_m"], "px/m ->", f"{stem}_measured.json")
        if not args.no_images:
            draw_labeled(g, zones, m, Path(f"{stem}_overlay.png"), drawn=meas["strokes"], report=report,
                         title="hand drawing (faint dots, registered to the map) vs the straightened path / zones")
            print("wrote", f"{stem}_overlay.png")
            side_by_side(Path(args.drawing), g, zones, m, report, Path(f"{stem}_side_by_side.png"))
            print("wrote", f"{stem}_side_by_side.png")
    if not args.no_images:
        mask_preview(g, m, out_dir / "preferred_path_mask_preview.png")
        print("wrote", out_dir / "preferred_path_mask_preview.png")
    return 0 if all(e["status"] != "FAIL" for e in report["edges"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
