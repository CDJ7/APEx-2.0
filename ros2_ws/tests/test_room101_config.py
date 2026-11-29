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


def test_stop_zone_is_footprint_plus_20_cm(site):
    cm = yaml.safe_load(config_file("nav2_room101.yaml").read_text())["collision_monitor"]["ros__parameters"]
    assert cm["StopZone"]["action_type"] == "stop"
    assert cm["StopZone"]["radius"] == pytest.approx(site.params["robot_radius"] + site.params["stop_distance"])
    assert site.params["stop_distance"] == pytest.approx(0.20)
    assert cm["SlowZone"]["radius"] > cm["StopZone"]["radius"]
    assert set(cm["observation_sources"]) == {"scan", "depth"}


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


@pytest.mark.parametrize("name", ["blocked_both", "stop_distance", "person"])
def test_headless_scenarios(name):
    from apex_orchestrator import demo_site
    sc = next(s for s in demo_site.SCENARIOS if s.name == name)
    r = demo_site.run(sc).result
    assert r["pass"], r
