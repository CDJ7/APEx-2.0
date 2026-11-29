"""Route-graph routing on the Room 101 site (apex_orchestrator.graph_router + apex_bringup.site)."""

import math

import pytest

from apex_bringup.site import Site, circle_overlaps_polygon
from apex_orchestrator.graph_router import GraphRouter


@pytest.fixture()
def site():
    return Site.load()


@pytest.fixture()
def router(site):
    return GraphRouter.from_site(site, blocked_ttl_s=60.0)


def _xy(p):
    return (p[0], p[1])


def test_site_poses_and_aliases(site):
    P = site.poses()
    assert site.stations() == ["station_1", "station_2", "station_3"]
    assert P["transfer"] == site.zones["dropoff"].stop and P["transfer_staging"] == site.zones["dropoff"].approach
    assert P["dock"] == site.zones["dock"].approach          # staging; the base docks itself from there
    assert "return_drop" not in P                            # the team marks the return-bin spot later
    assert math.degrees(P["station_1"][2]) == pytest.approx(-90)


def test_zone_arrival_counts_partly_inside(site):
    z = site.zones["station_3"].polygon
    assert circle_overlaps_polygon(18.55, 6.95, 0.19, z)        # at the stop pose
    assert circle_overlaps_polygon(18.05, 6.95, 0.19, z)        # 0.15 m short: footprint still touches the zone
    assert not circle_overlaps_polygon(17.80, 6.95, 0.19, z)    # on the lane: not there yet


def test_shortest_way_round_is_first(router, site):
    P = site.poses()
    for start, goal, first_side in (("transfer", "station_2", "via right-top"),
                                     ("transfer", "station_1", "via right-bottom"),
                                     ("station_1", "station_2", "via left-top")):
        c = router.candidates(_xy(P[start]), _xy(P[goal]), 0.0)
        assert len(c) == 2 and c[0].length < c[1].length
        assert c[0].direction == first_side, (start, goal, c[0].direction)
        assert set(c[0].edges).isdisjoint({e for e in c[1].edges if site.edge_kind[e] == "loop"} - {c[0].edges[0]})


def test_route_ends_at_the_zone_approach_node(router, site):
    P = site.poses()
    r = router.candidates(_xy(P["dock_pose"]), _xy(P["station_2"]), 0.0)[0]
    assert r.waypoints[-1] == site.nodes["S2_A"]
    assert r.edges[-1] == "s2_spur"


def test_blocked_edge_forces_the_other_way_and_expires(router, site):
    P = site.poses()
    router.block_edge("top_e", 0.0, "test")
    c = router.candidates(_xy(P["transfer"]), _xy(P["station_2"]), 1.0)
    assert len(c) == 1 and "top_e" not in c[0].edges and "bottom" in c[0].edges
    assert router.blocked_points(1.0)
    assert router.candidates(_xy(P["transfer"]), _xy(P["station_2"]), 61.0)[0].edges[1] == "right_n"   # expired


def test_both_sides_or_a_spur_blocked_leaves_no_route(router, site):
    P = site.poses()
    router.block_edge("top_e", 0.0)
    router.block_edge("bottom", 0.0)
    assert router.candidates(_xy(P["transfer"]), _xy(P["station_2"]), 1.0) == []
    router.clear()
    router.block_edge("s1_spur", 0.0)
    assert router.candidates(_xy(P["transfer"]), _xy(P["station_1"]), 1.0) == []


def test_mark_blocked_ahead_blocks_the_edge_in_front(router):
    p = router.mark_blocked_ahead(15.9, 5.50, math.pi, 0.0)          # driving west on the top edge
    assert router.blocked_edges(1.0) == {"top_e": "no progress"}
    assert p == pytest.approx((15.5, 5.50))


def test_standing_on_a_blocked_edge_leaves_away_from_the_obstacle(router):
    # robot stuck on the top edge at x 15.9 facing west (obstacle ahead at 15.5): it must go back east
    router.mark_blocked_ahead(15.9, 5.50, math.pi, 0.0)
    r = router.candidates((15.9, 5.50), router.nodes["S2_A"], 1.0)[0]
    assert r.waypoints[1] == router.nodes["TR"]                      # back to the east corner, round the bottom
    assert "bottom" in r.edges
