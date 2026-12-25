"""Clean vector geometry for the Home map, built once from the map files (no GUI code here).

The raw occupancy grid (``room101_merged.pgm``) is noisy: lidar speckle, half-seen furniture.
The HMI draws a calmer picture made of three layers, all in the map frame (metres):

* **floor** - the free cells of the CAD blueprint (``room101_blueprint.pgm``), the room's outline;
* **walls** - the blueprint's occupied cells (clean CAD walls);
* **furniture** - occupied cells of the merged map that are not walls, closed (small gaps filled)
  and with specks under ``min_area_m2`` removed.

Each layer is a list of axis-aligned rectangles ``(x0, y0, x1, y1)`` from run-length merging of
grid rows, so the GUI can union them into one smooth path. The original map files are only read.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import yaml

from apex_station.paths import WS_SRC

Rect = tuple[float, float, float, float]


def _mapping_dir() -> Path:
    return WS_SRC / "apex_mapping" / "Connor_Room101"


@dataclass
class Grid:
    data: np.ndarray            # rows top-down as in the PGM
    resolution: float
    origin: tuple[float, float]

    @classmethod
    def load(cls, yaml_path: Path) -> "Grid":
        meta = yaml.safe_load(yaml_path.read_text())
        raw = (yaml_path.parent / meta["image"]).read_bytes()
        # binary PGM (P5) with optional comment lines
        parts, i = [], 0
        while len(parts) < 4:
            j = raw.index(b"\n", i)
            line = raw[i:j].strip()
            i = j + 1
            if line.startswith(b"#") or not line:
                continue
            parts.extend(line.split())
        w, h = int(parts[1]), int(parts[2])
        data = np.frombuffer(raw[i:i + w * h], dtype=np.uint8).reshape(h, w)
        return cls(data, float(meta["resolution"]), (float(meta["origin"][0]), float(meta["origin"][1])))

    def occupied(self) -> np.ndarray:
        return self.data < 100          # trinary: 0 = occupied, 205 = unknown, 254 = free

    def free(self) -> np.ndarray:
        return self.data > 250


def _dilate(mask: np.ndarray, r: int) -> np.ndarray:
    out = mask.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy <= r * r:
                out |= np.roll(np.roll(mask, dy, 0), dx, 1)
    return out


def _erode(mask: np.ndarray, r: int) -> np.ndarray:
    return ~_dilate(~mask, r)


def _components(mask: np.ndarray) -> list[np.ndarray]:
    """4-connected components as index arrays (simple flood fill; maps are small)."""
    seen = np.zeros_like(mask, dtype=bool)
    h, w = mask.shape
    comps = []
    for y0, x0 in zip(*np.nonzero(mask)):
        if seen[y0, x0]:
            continue
        stack, cells = [(y0, x0)], []
        seen[y0, x0] = True
        while stack:
            y, x = stack.pop()
            cells.append((y, x))
            for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        comps.append(np.array(cells))
    return comps


def _rects(mask: np.ndarray, grid: Grid) -> list[Rect]:
    """Run-length rectangles (merged vertically when identical runs repeat)."""
    res, (ox, oy) = grid.resolution, grid.origin
    h = mask.shape[0]
    open_runs: dict[tuple[int, int], int] = {}     # (x0, x1) -> start row
    out: list[Rect] = []

    def close(key: tuple[int, int], start: int, end: int) -> None:
        x0, x1 = key
        # PGM rows go top-down; map y goes up
        out.append((ox + x0 * res, oy + (h - end) * res, ox + x1 * res, oy + (h - start) * res))

    for row in range(h + 1):
        runs = set()
        if row < h:
            r = np.concatenate(([0], mask[row].astype(np.int8), [0]))
            d = np.diff(r)
            runs = set(zip(np.nonzero(d == 1)[0].tolist(), np.nonzero(d == -1)[0].tolist()))
        for key in list(open_runs):
            if key not in runs:
                close(key, open_runs.pop(key), row)
        for key in runs:
            open_runs.setdefault(key, row)
    return out


@dataclass
class MapGeometry:
    floor: list[Rect] = field(default_factory=list)
    walls: list[Rect] = field(default_factory=list)
    furniture: list[Rect] = field(default_factory=list)
    bounds: Rect = (0.0, 0.0, 20.0, 10.0)


@lru_cache(maxsize=2)
def load_geometry(min_area_m2: float = 0.04) -> MapGeometry:
    base = _mapping_dir()
    bp = Grid.load(base / "blueprint" / "room101_blueprint.yaml")
    mg = Grid.load(base / "maps" / "room101_merged.yaml")
    walls = bp.occupied()
    floor = bp.free()
    near_wall = _dilate(walls, 3)
    furn = mg.occupied() & ~near_wall & floor
    furn = _erode(_dilate(furn, 2), 2)              # close small gaps
    keep = np.zeros_like(furn)
    min_cells = min_area_m2 / (mg.resolution ** 2)
    for comp in _components(furn):
        if len(comp) >= min_cells:
            keep[comp[:, 0], comp[:, 1]] = True
    h, w = bp.data.shape
    ox, oy = bp.origin
    return MapGeometry(_rects(floor, bp), _rects(walls, bp), _rects(keep, mg),
                       (ox, oy, ox + w * bp.resolution, oy + h * bp.resolution))
