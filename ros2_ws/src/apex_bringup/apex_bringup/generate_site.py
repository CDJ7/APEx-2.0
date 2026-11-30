"""Generate the Gazebo worlds of the real Room 101 from the team's map + route layout.

    python3 ros2_ws/src/apex_bringup/apex_bringup/generate_site.py          # write worlds/apex_room101*.sdf
    python3 .../generate_site.py --check                                   # exit 1 if stale

The world is in the **map frame** of the map the robot localises on (``room101_merged``, room
frame), so AMCL on the real map lines up with the simulation 1:1 and every pose in
``maps/apex_lab/zones.yaml`` / ``route_graph.yaml`` means the same in Gazebo and in the room.
The map's size and origin are never changed; the world is built from it:

* **walls** - occupied cells that are walls / windows / doors in the CAD blueprint, 2.0 m high;
* **furniture** - every other occupied cell of the team's map (benches, tables, shelves), merged
  into boxes 0.75 m high (the RPLIDAR scans at ~0.2 m, so the height only matters for looks);
  specks smaller than ``min_object_cells`` are dropped (map noise);
* **FlexBase** - a clean 1.83 x 1.02 x 2.29 m box at ``lab.yaml`` ``room.flexbase_in_room``
  (the map's cells inside the FlexBase keepout are replaced by it);
* **chute + funnel** - visual only, at the drop-off zone (the robot drives under the funnel);
* **zones** - coloured floor patches (visual only) for the drop-off, stations 1-3 and dock;
* **scenario obstacles** - ``maps/apex_lab/scenarios.yaml``: one world per scenario,
  ``apex_room101_<scenario>.sdf``. The world NAME inside every file is ``apex_room101``.

Pure Python + numpy.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import yaml

try:
    from apex_bringup.align_map import OccMap
except ImportError:  # pragma: no cover
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from apex_bringup.align_map import OccMap
from apex_bringup.lab_model import Box, LabModel  # noqa: E402
from apex_bringup.paths import package_file, share_dir  # noqa: E402
from apex_bringup.site import Site, point_in_polygon  # noqa: E402

PKG = share_dir()
WORLD_NAME = "apex_room101"
WALL_H, FURNITURE_H = 2.0, 0.75
COLOURS = {"wall": "0.80 0.80 0.80 1", "furniture": "0.55 0.45 0.35 1", "flexbase": "0.09 0.20 0.30 1",
           "chute": "0.9 0.7 0.4 1", "funnel": "0.95 0.75 0.3 1", "obstacle": "0.75 0.22 0.17 1",
           "green": "0.18 0.80 0.44 1", "blue": "0.31 0.49 1.0 1", "red": "1.0 0.35 0.35 1",
           "magenta": "0.88 0.34 0.88 1", "grey": "0.6 0.65 0.7 1"}


def merge_rects(mask: np.ndarray) -> list[tuple[int, int, int, int]]:
    """True cells -> rectangles (c0, c1, r0, r1, exclusive ends): row runs merged downwards."""
    h, w = mask.shape
    rects, active = [], {}
    for row in range(h + 1):
        runs = set()
        if row < h:
            line = mask[row]
            c = 0
            while c < w:
                if line[c]:
                    c0 = c
                    while c < w and line[c]:
                        c += 1
                    runs.add((c0, c))
                else:
                    c += 1
        for run in list(active):
            if run not in runs:
                rects.append((run[0], run[1], active.pop(run), row))
        for run in runs:
            active.setdefault(run, row)
    return sorted(rects, key=lambda t: (t[2], t[0]))


def _components_small(mask: np.ndarray, min_cells: int) -> np.ndarray:
    """Mask with 8-connected components smaller than ``min_cells`` removed."""
    h, w = mask.shape
    seen = np.zeros_like(mask)
    keep = np.zeros_like(mask)
    for r0, c0 in zip(*np.nonzero(mask)):
        if seen[r0, c0]:
            continue
        stack, cells = [(r0, c0)], []
        seen[r0, c0] = True
        while stack:
            r, c = stack.pop()
            cells.append((r, c))
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < h and 0 <= cc < w and mask[rr, cc] and not seen[rr, cc]:
                        seen[rr, cc] = True
                        stack.append((rr, cc))
        if len(cells) >= min_cells:
            for r, c in cells:
                keep[r, c] = True
    return keep


def _boxes(m: OccMap, mask: np.ndarray, prefix: str, height: float) -> list[Box]:
    r, (ox, oy, _) = m.resolution, m.origin
    out = []
    for i, (c0, c1, r0, r1) in enumerate(merge_rects(mask)):
        xmin, xmax = ox + c0 * r, ox + c1 * r
        ymax, ymin = oy + (m.h - r0) * r, oy + (m.h - r1) * r
        out.append(Box(f"{prefix}_{i:03d}", (xmin + xmax) / 2, (ymin + ymax) / 2, xmax - xmin, ymax - ymin, height))
    return out


def room_boxes(site: Site, lab: LabModel, min_object_cells: int = 3) -> tuple[list[Box], list[Box], Box]:
    """(walls, furniture, flexbase) in the map frame."""
    real = OccMap.load(site.map_path)
    bp_entry = lab.raw["room"]["blueprint"]
    bp = OccMap.load(package_file(bp_entry["package"], bp_entry["path"]))
    occ = real.data == 0
    cad = (bp.data == 0) if bp.data.shape == real.data.shape else np.zeros_like(occ)
    walls = occ & cad
    furn = occ & ~cad
    # the FlexBase is modelled as a clean box: drop the map's cells inside its keepout
    cols, rows = np.meshgrid(np.arange(real.w), np.arange(real.h))
    xy = real.pixel_to_world(cols, rows)
    for k in site.keepout:
        inside = np.vectorize(lambda x, y, poly=k["polygon"]: point_in_polygon(x, y, poly))(xy[..., 0], xy[..., 1])
        furn &= ~inside
    furn = _components_small(furn, min_object_cells)
    fb = lab.raw["flexbase"]
    x, y, yaw = lab.raw["room"]["flexbase_in_room"]
    if abs(math.remainder(float(yaw), 90.0)) > 1e-6:
        raise ValueError("flexbase_in_room yaw must be a multiple of 90 deg for the box model")
    sx, sy = (fb["width"], fb["depth"]) if round(float(yaw) / 90) % 2 == 0 else (fb["depth"], fb["width"])
    flex = Box("flexbase", float(x), float(y), sx, sy, fb["height"])
    return _boxes(real, walls, "wall", WALL_H), _boxes(real, furn, "furniture", FURNITURE_H), flex


def _box_model(b: Box, colour: str, collide: bool = True, z0: float = 0.0) -> str:
    col = (f'<collision name="collision"><geometry><box><size>{b.sx:.4f} {b.sy:.4f} {b.sz:.4f}</size></box>'
           f'</geometry></collision>') if collide else ""
    return f"""
    <model name="{b.name}">
      <static>true</static>
      <pose>{b.cx:.4f} {b.cy:.4f} {z0 + b.sz / 2:.4f} 0 0 0</pose>
      <link name="link">
        {col}
        <visual name="visual"><geometry><box><size>{b.sx:.4f} {b.sy:.4f} {b.sz:.4f}</size></box></geometry>
          <material><ambient>{colour}</ambient><diffuse>{colour}</diffuse></material></visual>
      </link>
    </model>"""


def boxes_obj(boxes: list[Box]) -> str:
    """All boxes as ONE Wavefront OBJ mesh (a single draw call for every rendered sensor)."""
    v, f = [], []
    for b in boxes:
        x0, x1, y0, y1, z0, z1 = b.xmin, b.xmax, b.ymin, b.ymax, 0.0, b.sz
        base = len(v)
        v += [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
              (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        for q in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            f.append(tuple(base + i + 1 for i in q))
    lines = ["# GENERATED by apex_bringup/generate_site.py - do not edit"]
    lines += [f"v {x:.4f} {y:.4f} {z:.4f}" for x, y, z in v]
    lines += ["f " + " ".join(str(i) for i in q) for q in f]
    return "\n".join(lines) + "\n"


def _merged_model(name: str, boxes: list[Box], colour: str) -> str:
    """Many static boxes as ONE model: box collisions (exact, cheap for physics) and ONE mesh visual
    (``meshes/<name>.obj`` - rendered sensors draw it in one call instead of one per box)."""
    parts = []
    for b in boxes:
        pose = f"<pose>{b.cx:.4f} {b.cy:.4f} {b.sz / 2:.4f} 0 0 0</pose>"
        size = f"<size>{b.sx:.4f} {b.sy:.4f} {b.sz:.4f}</size>"
        parts.append(f'<collision name="{b.name}_c">{pose}<geometry><box>{size}</box></geometry></collision>')
    parts.append(f'<visual name="{name}_v"><geometry><mesh><uri>meshes/{name}.obj</uri></mesh></geometry>'
                 f'<material><ambient>{colour}</ambient><diffuse>{colour}</diffuse></material></visual>')
    body = "\n        ".join(parts)
    return f"""
    <model name="{name}">
      <static>true</static>
      <link name="link">
        {body}
      </link>
    </model>"""


def _chute_funnel(site: Site, lab: LabModel) -> str:
    """Visual chute from the FlexBase end panel to above the drop-off, and the funnel over the tray."""
    drop = next(z for z in site.zones.values() if z.kind == "dropoff")
    xs = [p[0] for p in drop.station_area] or [drop.stop[0]]
    ys = [p[1] for p in drop.station_area] or [drop.stop[1]]
    fx, fy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    ch, fn = lab.raw["chute"], lab.raw["funnel"]
    x, y, _ = lab.raw["room"]["flexbase_in_room"]
    x_top = float(x) + float(ch["x_top"])                  # inlet inside the guarding (lab frame -> room frame)
    dx, dz = fx - x_top, ch["z_exit"] - ch["z_top"]
    dy = fy - float(y)
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    yaw = math.atan2(dy, dx)
    pitch = math.atan2(-dz, math.hypot(dx, dy))
    cx, cy, cz = (x_top + fx) / 2, (float(y) + fy) / 2, (ch["z_top"] + ch["z_exit"]) / 2
    h = fn["z_top"] - fn["z_bottom"]
    r = (fn["d_top"] + fn["d_bottom"]) / 4
    return f"""
    <model name="chute">
      <static>true</static>
      <pose>{cx:.4f} {cy:.4f} {cz:.4f} 0 {pitch:.4f} {yaw:.4f}</pose>
      <link name="link"><visual name="visual"><geometry><box><size>{length:.4f} {ch['width']:.4f} 0.01</size></box></geometry>
        <material><ambient>{COLOURS['chute']}</ambient><diffuse>{COLOURS['chute']}</diffuse></material></visual></link>
    </model>
    <model name="funnel">
      <static>true</static>
      <pose>{fx:.4f} {fy:.4f} {fn['z_bottom'] + h / 2:.4f} 0 0 0</pose>
      <link name="link"><visual name="visual"><geometry><cylinder><radius>{r:.4f}</radius><length>{h:.4f}</length></cylinder></geometry>
        <material><ambient>{COLOURS['funnel']}</ambient><diffuse>{COLOURS['funnel']}</diffuse></material></visual></link>
    </model>"""


def _zone_patches(site: Site) -> str:
    out = []
    for n, z in site.zones.items():
        xs = [p[0] for p in z.polygon]
        ys = [p[1] for p in z.polygon]
        b = Box(f"zone_{n}", (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys),
                0.002)
        out.append(_box_model(b, COLOURS.get(z.color, COLOURS["grey"]), collide=False))
    return "".join(out)


def load_scenarios() -> tuple[dict[str, Box], dict[str, list[str]]]:
    raw = yaml.safe_load((PKG / "maps" / "apex_lab" / "scenarios.yaml").read_text())
    obs = {n: Box(n, o["center"][0], o["center"][1], *o["size"]) for n, o in raw["obstacles"].items()}
    return obs, {k: list(v or []) for k, v in raw["scenarios"].items()}


def world_sdf(site: Site, lab: LabModel, obstacles: list[Box], parts: tuple | None = None) -> str:
    walls, furn, flex = parts or room_boxes(site, lab)
    models = [_merged_model("room101_walls", walls, COLOURS["wall"]),
              _merged_model("room101_furniture", furn, COLOURS["furniture"])]
    models.append(_box_model(flex, COLOURS["flexbase"]))
    models.append(_chute_funnel(site, lab))
    models.append(_zone_patches(site))
    models += [_box_model(o, COLOURS["obstacle"]) for o in obstacles]
    body = "".join(models)
    return f"""<?xml version="1.0"?>
<!-- GENERATED from the Room 101 map + apex_bringup/maps/apex_lab by generate_site.py - do not edit. -->
<!-- Map frame = room frame of room101_merged.yaml: {len(walls)} wall boxes, {len(furn)} furniture boxes. -->
<sdf version="1.8">
  <world name="{WORLD_NAME}">
    <physics name="1ms" type="ignored">
      <max_step_size>0.003</max_step_size>
      <real_time_factor>1</real_time_factor>
      <real_time_update_rate>1000</real_time_update_rate>
    </physics>
    <plugin name="gz::sim::systems::Physics" filename="gz-sim-physics-system"/>
    <plugin name="gz::sim::systems::UserCommands" filename="gz-sim-user-commands-system"/>
    <plugin name="gz::sim::systems::SceneBroadcaster" filename="gz-sim-scene-broadcaster-system"/>
    <plugin name="gz::sim::systems::Contact" filename="gz-sim-contact-system"/>
    <light name="sun" type="directional">
      <cast_shadows>1</cast_shadows>
      <pose>10 5 10 0 0 0</pose>
      <diffuse>0.8 0.8 0.8 1</diffuse>
      <specular>0.2 0.2 0.2 1</specular>
      <direction>-0.5 0.1 -0.9</direction>
    </light>
    <gravity>0 0 -9.8</gravity>
    <scene><ambient>0.4 0.4 0.4 1</ambient><background>0.7 0.7 0.7 1</background><shadows>1</shadows></scene>
    <model name="ground_plane">
      <static>true</static>
      <link name="link">
        <collision name="collision"><geometry><plane><normal>0 0 1</normal><size>60 60</size></plane></geometry></collision>
        <visual name="visual"><geometry><plane><normal>0 0 1</normal><size>60 60</size></plane></geometry>
          <material><ambient>0.85 0.85 0.85 1</ambient><diffuse>0.85 0.85 0.85 1</diffuse></material></visual>
      </link>
    </model>
{body}
  </world>
</sdf>
"""


def outputs(site: Site | None = None, lab: LabModel | None = None) -> dict[Path, bytes]:
    site = site or Site.load()
    lab = lab or LabModel.load()
    parts = room_boxes(site, lab)
    obs, scen = load_scenarios()
    files = {PKG / "worlds" / f"{WORLD_NAME}.sdf": world_sdf(site, lab, [], parts).encode(),
             PKG / "worlds" / "meshes" / "room101_walls.obj": boxes_obj(parts[0]).encode(),
             PKG / "worlds" / "meshes" / "room101_furniture.obj": boxes_obj(parts[1]).encode()}
    for name, names in scen.items():
        if names:
            files[PKG / "worlds" / f"{WORLD_NAME}_{name}.sdf"] = world_sdf(site, lab, [obs[n] for n in names],
                                                                         parts).encode()
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if a world is out of date")
    args = ap.parse_args(argv)
    stale = []
    for path, data in outputs().items():
        if args.check:
            if not path.exists() or path.read_bytes() != data:
                stale.append(path)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        print("wrote", path.relative_to(PKG))
    for p in stale:
        print("STALE", p.relative_to(PKG))
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
