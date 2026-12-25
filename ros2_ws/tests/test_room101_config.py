"""Room 101 site: the config files agree with each other, the generated worlds are fresh, and the
headless scenarios behave as the team specified (docs/ROUTE_LAYOUT.md)."""

import math
import xml.etree.ElementTree as ET

import numpy as np
import pytest
import yaml

from apex_bringup import generate_site
from apex_bringup.align_map import OccMap
from apex_bringup.lab_model import LabModel
from apex_bringup.nav2_params import deep_merge
from apex_bringup.paths import config_file
from apex_bringup.site import Site


@pytest.fixture(scope="module")
def site():
    return Site.load()


def _stop_zone():
    cm = yaml.safe_load(config_file("nav2_room101.yaml").read_text())["collision_monitor"]["ros__parameters"]
    sz = cm["StopZone"]
    return cm, sz, {n: dict(sz[n], pts=np.array(yaml.safe_load(sz[n]["points"]), float))
                    for n in sz["velocity_polygons"]}


def test_stop_zone_is_footprint_plus_20_cm_in_the_direction_of_travel(site):
    cm, sz, sub = _stop_zone()
    need = site.params["robot_radius"] + site.params["stop_distance"]
    assert sz["action_type"] == "stop" and sz["type"] == "velocity_polygon" and sz["holonomic"] is False
    assert site.params["stop_distance"] == pytest.approx(0.20)
    assert sub["forward"]["pts"][:, 0].max() == pytest.approx(need)        # 20 cm ahead of the body
    assert sub["backward"]["pts"][:, 0].min() == pytest.approx(-need)      # 20 cm behind when backing up
    for s in sub.values():                                                 # every shape is as wide as the body
        assert s["pts"][:, 0].max() > 0.09 and s["pts"][:, 0].min() < -0.09
        assert np.abs(s["pts"][:, 1]).max() > site.params["robot_radius"]
        # ... but stays clear of the walls of the tightest corridor (right_n: 0.42 m from the island),
        # so the robot can still turn and back out there (the circle latched, Gazebo 2026-11-30)
        assert np.abs(s["pts"][:, 1]).max() < 0.40
    turn = sub["turn"]["pts"]
    assert np.hypot(turn[:, 0], turn[:, 1]).max() < 0.40
    assert cm["SlowZone"]["radius"] > need
    assert set(cm["observation_sources"]) == {"scan", "depth"}


def test_stop_zone_velocity_ranges_have_no_gaps():
    """Nav2 keeps the previous shape when a velocity matches no sub-polygon - every command must match one,
    and the first match (Nav2 takes the first) must be the right one."""
    _, sz, sub = _stop_zone()
    order = sz["velocity_polygons"]
    for vx in np.linspace(-0.6, 0.6, 241):
        for wz in np.linspace(-2.5, 2.5, 51):
            hit = next((n for n in order if sub[n]["linear_min"] <= vx <= sub[n]["linear_max"]
                        and sub[n]["theta_min"] <= wz <= sub[n]["theta_max"]), None)
            want = "turn" if abs(vx) <= 0.02 else ("forward" if vx > 0 else "backward")
            assert hit == want, (vx, wz, hit)


def test_room101_overrides_merge_into_turtlebot4_nav2(tmp_path):
    base = {"collision_monitor": {"ros__parameters": {"polygons": ["FootprintApproach"],
                                                      "FootprintApproach": {"type": "polygon"},
                                                      "observation_sources": ["scan"]}}}
    over = yaml.safe_load(config_file("nav2_room101.yaml").read_text())
    out = deep_merge(base, over)["collision_monitor"]["ros__parameters"]
    assert out["polygons"] == ["StopZone", "SlowZone", "FootprintApproach"]
    assert out["FootprintApproach"] == {"type": "polygon"}          # TurtleBot 4's approach polygon kept


def test_worlds_are_fresh_and_valid(site):
    files = generate_site.outputs()
    for path, data in files.items():
        assert path.exists() and path.read_bytes() == data, f"{path.name} stale - run generate_site.py"
    root = ET.fromstring(files[generate_site.PKG / "worlds" / "apex_room101.sdf"])
    names = {m.get("name") for m in root.iter("model")}
    assert {"room101_walls", "room101_furniture", "flexbase", "chute", "funnel", "zone_dock"} <= names
    assert root.find("world").get("name") == "apex_room101"


def test_scenario_barriers_close_their_edge(site):
    m = OccMap.load(site.map_path)
    raw = yaml.safe_load((generate_site.PKG / "maps" / "apex_lab" / "scenarios.yaml").read_text())["obstacles"]
    flex = generate_site.room_boxes(site, LabModel.load())[2]
    for name in ("barrier_top", "barrier_bottom", "barrier_left"):
        (cx, cy), (sx, sy, _) = raw[name]["center"], raw[name]["size"]
        long_y = sy > sx
        ends = ([(cx, cy - sy / 2 - 0.03), (cx, cy + sy / 2 + 0.03)] if long_y
                else [(cx - sx / 2 - 0.03, cy), (cx + sx / 2 + 0.03, cy)])
        for x, y in ends:
            c, r, _ = m.world_to_pixel(np.array([[x, y]]))
            in_flex = flex.contains(x, y, 0.05)
            assert m.data[r[0], c[0]] != 254 or in_flex, (name, x, y)      # touches an object / the FlexBase


def test_dock_pose_is_the_measured_dock(site):
    dock = yaml.safe_load((site.map_path.parents[1] / "blueprint" / "room101_dock.yaml").read_text())["dock"]
    z = site.zones["dock"]
    assert z.stop[:2] == pytest.approx((dock["x"], dock["y"]), abs=0.01)
    assert math.degrees(z.stop[2]) == pytest.approx(dock["yaw_deg"], abs=0.1)


@pytest.mark.parametrize("name", ["blocked_both", "stop_distance", "person", "damaged_return"])
def test_headless_scenarios(name):
    from apex_orchestrator import demo_site
    sc = next(s for s in demo_site.SCENARIOS if s.name == name)
    r = demo_site.run(sc).result
    assert r["pass"], r
