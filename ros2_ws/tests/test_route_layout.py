"""Route layout on the Room 101 map: route graph, zones, clearance, preferred-path mask, drawing measurement."""

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("numpy")

from apex_bringup import route_layout as rl  # noqa: E402
from apex_bringup.align_map import OccMap  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def layout():
    g = rl.load_graph()
    zones = rl.load_zones()
    m = OccMap.load(g.map_path)
    return g, zones, m


def test_graph_is_connected_and_axis_parallel(layout):
    g, zones, _ = layout
    adj = {n: set() for n in g.nodes}
    for a, b in g.edges.values():
        adj[a].add(b)
        adj[b].add(a)
    seen, todo = set(), [next(iter(g.nodes))]
    while todo:
        n = todo.pop()
        if n not in seen:
            seen.add(n)
            todo += adj[n]
    assert seen == set(g.nodes)
    for eid in g.edges:
        a, b = g.seg(eid)
        if eid != "dock_spur":                      # the dock spur is straight too, but only by construction
            assert abs(a[0] - b[0]) < 1e-9 or abs(a[1] - b[1]) < 1e-9, eid
    for z in zones.values():                        # every zone hangs on a graph node at its approach pose
        assert z["approach_node"] in g.nodes
        assert tuple(z["approach"][:2]) == pytest.approx(g.nodes[z["approach_node"]], abs=0.06)


def test_loop_and_spurs(layout):
    g, _, _ = layout
    loop = [e for e, i in g.edge_info.items() if i["kind"] == "loop"]
    deg = {}
    for e in loop:
        for n in g.edges[e]:
            deg[n] = deg.get(n, 0) + 1
    assert all(d == 2 for d in deg.values())        # the loop edges form one cycle
    assert len(loop) == len(deg)


def test_every_edge_and_pose_has_clearance_on_free_floor(layout):
    g, zones, m = layout
    rep = rl.clearance_report(g, zones, m)
    assert rep["need_m"] == pytest.approx(0.39)
    for eid, e in rep["edges"].items():
        assert e["on_free_floor"], eid
        assert e["status"] != "FAIL", (eid, e)
    for k, v in rep["poses"].items():
        assert v["on_free_floor"], k
        if not k.startswith("dock.stop"):
            assert v["status"] != "FAIL", (k, v)


def test_stop_poses_keep_20cm_from_the_station(layout):
    g, zones, _ = layout
    r, stop = g.params["robot_radius"], g.params["stop_distance"]
    for name, z in zones.items():
        if "station_area" not in z or z["kind"] == "dropoff":
            continue
        xs = [p[0] for p in z["station_area"]]
        ys = [p[1] for p in z["station_area"]]
        x, y, _ = z["stop"]
        dx = max(min(xs) - x, 0.0, x - max(xs))
        dy = max(min(ys) - y, 0.0, y - max(ys))
        assert np.hypot(dx, dy) >= r + stop - 1e-9, name


def test_mask_prefers_the_path_but_is_never_lethal(layout):
    g, _, m = layout
    mask = rl.preferred_path_mask(g, m)
    assert mask.data.shape == m.data.shape and mask.origin == m.origin
    pct = (255 - mask.data.astype(float)) / 255 * 100
    on = np.array([g.nodes[n] for n in g.nodes])
    c, r, _ = mask.world_to_pixel(on)
    assert (mask.data[r, c] >= 254).all()           # on the path: no extra cost
    keep = np.zeros(mask.data.shape, dtype=bool)
    for k in g.params.get("keepout", []):
        keep |= rl.polygon_mask(m, k["polygon"])
    assert pct[~keep].max() <= g.params["preferred_path"]["off_path_cost_pct"] + 0.5
    assert pct[~keep].max() < 99                    # never lethal outside the keepout


def test_generated_files_are_fresh(layout):
    g, zones, m = layout
    files, _ = rl.outputs(g, zones, m, rl.LAYOUT_DIR)
    for p, data in files.items():
        assert p.exists() and p.read_bytes() == data, f"{p.name} is stale - run route_layout"


def test_drawing_registration(layout):
    g, _, m = layout
    png = REPO / "docs" / "maps" / "apex_layout_drawn.png"
    meas = rl.measure_drawing(png, m)
    assert meas["dark_on_occupied"] > 0.9
    assert meas["px_per_m"] == pytest.approx(57.3, abs=0.5)
    s = rl.stroke_summary(meas["strokes"])
    assert s["green"]["centre"] == pytest.approx([17.11, 3.29], abs=0.05)
    assert s["magenta"]["centre"] == pytest.approx([19.11, 6.95], abs=0.05)


def test_keepout_is_lethal_and_no_edge_or_pose_enters_it(layout):
    g, zones, m = layout
    mask = rl.preferred_path_mask(g, m)
    for k in g.params["keepout"]:
        inside = rl.polygon_mask(m, k["polygon"])
        assert inside.any() and (mask.data[inside] == 0).all()
        for eid in g.edges:
            a, b = g.seg(eid)
            for p in a + (b - a) * np.linspace(0, 1, 50)[:, None]:
                # the robot's body (radius) never touches the keepout
                for dx, dy in ((0, 0), (0.19, 0), (-0.19, 0), (0, 0.19), (0, -0.19)):
                    assert not rl.point_in_polygon(p[0] + dx, p[1] + dy, k["polygon"]), (eid, p)
        for z in zones.values():
            assert not rl.point_in_polygon(*z["stop"][:2], k["polygon"])
