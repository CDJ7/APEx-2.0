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
    assert site.return_spot == "dropoff"                     # damaged parts back to the drop-off (team 2026-12-25)
    assert P["return_drop"] == site.zones["dropoff"].stop
    assert site.zone_of_pose("return_drop") is site.zones["dropoff"]
    assert math.degrees(P["station_1"][2]) == pytest.approx(-90)


def _zones_with(tmp_path, line):
    from apex_bringup.site import SITE_DIR
    text = (SITE_DIR / "zones.yaml").read_text().replace("return_spot: dropoff", line)
    assert line in text
    (tmp_path / "zones.yaml").write_text(text)
    return Site.load(SITE_DIR / "route_graph.yaml", tmp_path / "zones.yaml")


def test_return_spot_none_and_bad_names(tmp_path):
    s = _zones_with(tmp_path, "return_spot: none")
    assert s.return_spot is None and "return_drop" not in s.poses()
    s = _zones_with(tmp_path, "return_spot: station_3")
    assert s.poses()["return_drop"] == s.zones["station_3"].stop
    for bad in ("return_spot: bin_somewhere", "return_spot: dock"):
        with pytest.raises(ValueError):
            _zones_with(tmp_path, bad)


def test_room101_return_spot_has_no_bin_so_no_tilting():
    from apex_orchestrator.site_setup import load_site
    assert load_site("room101").return_is_bin is False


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


def test_block_at_picks_the_route_edge_that_holds_the_obstacle(router):
    # the robot is at the top-right corner (nearest edge: right_n), the barrier is 2 m along the top edge
    assert router.block_at((15.60, 5.50), 0.0, edges=["right_n", "top_e", "s2_spur"]) == "top_e"
    assert set(router.blocked_edges(1.0)) == {"top_e"}


class _StuckNav:
    """Nav2 as seen in Gazebo (2026-11-30): it stops planning where the barrier enters its costmap,
    metres before the barrier, and keeps the goal RUNNING (recoveries) instead of failing."""

    def __init__(self, barrier):
        from apex_orchestrator.sim_nav import KinematicNav
        self.k = KinematicNav(17.68, 5.15, yaw=math.pi, barriers=[barrier], radius=0.19)
        self.started = []

    def pose(self):
        return self.k.pose()

    def battery_pct(self):
        return 90.0

    def is_docked(self):
        return False

    def start_route(self, waypoints, goal):
        self.started.append(list(waypoints))

    def status(self):
        from apex_orchestrator.job_machine import NavStatus
        return NavStatus.RUNNING

    def cancel(self):
        pass

    def obstacle_on_route(self, points):
        return self.k.obstacle_on_route(points)


def test_stalled_robot_blocks_the_edge_with_the_barrier_and_reroutes(router, site):
    from apex_orchestrator.job_machine import JobMachine, Step, Timeouts
    from apex_orchestrator.site_setup import load_site

    barrier = load_site("room101").obstacles["barrier_top"]
    nav = _StuckNav(barrier)
    events = []
    m = JobMachine(nav, type("Plc", (), {"read_all": lambda s: {}, "write": lambda s, n, v: None})(), router,
                   dict(site.poses()), Timeouts(nav_leg=180.0, nav_stall=30.0),
                   on_event=lambda k, j, d: events.append((k, d)))
    m.step, m._route_target, m._after_nav = Step.NAV_TO_STATION, "station_2", Step.AWAIT_RECEIPT
    goal = site.poses()["station_2"]
    m._routes = router.candidates((17.68, 5.15), (goal[0], goal[1]), 0.0)
    assert "top_e" in m._routes[0].edges
    m._start_route(m._routes[0])
    for t in (10.0, 20.0, 29.0):                     # not moving, but not yet nav_stall
        m._now = t
        m._drive()
    assert not [e for e in events if e[0] == "direction_blocked"]
    m._now = 31.0                                    # stalled 31 s with the barrier on the route: blocked
    m._drive()
    blocked = [d for k, d in events if k == "direction_blocked"]
    assert blocked and blocked[0]["blocked_edges"] == ["top_e"] and blocked[0]["reason"] == "stalled"
    assert abs(blocked[0]["at"][0] - barrier.xmax) < 0.3       # the barrier, not the corner the robot stands at
    assert "top_e" not in m._routes[0].edges and len(nav.started) == 2


class _SlowNav(_StuckNav):
    """Still driving (moves a little every call), nothing in the way - just slow."""

    def __init__(self):
        super().__init__(None)
        self.k.barriers = []

    def pose(self):
        self.k.x -= 0.05
        return self.k.pose()


def test_long_reroute_that_is_still_driving_gets_a_longer_leg_timeout(router, site):
    """Gazebo 2026-11-30: a 20 m reroute round the island, still moving, was called blocked at 180 s."""
    from apex_orchestrator.job_machine import JobMachine, Step, Timeouts

    nav = _SlowNav()
    events = []
    m = JobMachine(nav, type("Plc", (), {"read_all": lambda s: {}, "write": lambda s, n, v: None})(), router,
                   dict(site.poses()), Timeouts(nav_leg=180.0, nav_leg_per_m=15.0, nav_stall=30.0),
                   on_event=lambda k, j, d: events.append((k, d)))
    m.step, m._route_target, m._after_nav = Step.NAV_TO_STATION, "station_2", Step.AWAIT_RECEIPT
    goal = site.poses()["station_2"]
    router.block_edge("top_e", 0.0, "test")
    m._routes = router.candidates((17.68, 5.15), (goal[0], goal[1]), 0.0)
    long_route = m._routes[0]
    assert long_route.length > 15.0
    m._start_route(long_route)
    assert m._leg_limit == 15.0 * long_route.length
    for t in range(10, int(m._leg_limit) - 1, 10):
        m._now = float(t)
        m._drive()
    assert not [e for e in events if e[0] == "direction_blocked"]
    m._now = m._leg_limit + 1.0
    m._drive()
    assert [d for k, d in events if k == "direction_blocked"][0]["reason"] == "running"
    short = router.candidates((17.68, 5.15), (17.40, 2.60), 0.0)[0]         # a few metres: nav_leg still applies
    m._start_route(short)
    assert m._leg_limit == 180.0
    router.clear()


def test_reroute_from_the_blocked_edge_leaves_the_way_the_robot_came_in(router, site):
    """Gazebo 2026-11-30 (stop_distance): Nav2 moved the robot sideways next to the wall on the bottom edge,
    level with the obstacle point; comparing positions then sent it back through the wall ("via bottom")."""
    goal = site.poses()["station_1"]
    failed = ["right_m", "right_s", "bottom", "s1_link", "s1_spur"]          # came from the east
    assert router.block_at((15.93, 1.85), 0.0, edges=failed) == "bottom"
    for robot in ((16.23, 1.95), (15.90, 1.60), (15.70, 1.70)):           # incl. level with / past the obstacle
        best = router.candidates(robot, (goal[0], goal[1]), 1.0)[0]
        assert "right_s" in best.edges and "left" in best.edges, (robot, best.direction)
    router.clear()
    failed_w = ["left", "top_w", "top_e", "right_n"]                       # came along top_e from the west
    assert router.block_at((15.0, 5.5), 0.0, edges=failed_w) == "top_e"
    assert router._side["top_e"] == "S2_J"
    router.clear()


def test_leg_that_times_out_inside_the_station_zone_counts_as_arrived(router, site):
    """Gazebo 2026-11-30 (blocked_bottom): after the long way round the robot was inside Station 1's zone,
    Nav2 still fine-tuning the pose, when the leg timeout fired - it was called blocked and faulted."""
    from apex_orchestrator.job_machine import JobMachine, Step, Timeouts
    from apex_orchestrator.site_setup import load_site

    nav = _StuckNav(None)
    nav.k.barriers = []
    stop = site.poses()["station_1"]
    nav.k.x, nav.k.y = stop[0] + 0.06, stop[1] - 0.25
    events = []
    m = JobMachine(nav, type("Plc", (), {"read_all": lambda s: {}, "write": lambda s, n, v: None})(), router,
                   dict(site.poses()), Timeouts(nav_leg=180.0, nav_leg_per_m=15.0, nav_stall=30.0),
                   on_event=lambda k, j, d: events.append((k, d)), in_zone=load_site("room101").in_zone)
    m.step, m._route_target, m._after_nav = Step.NAV_TO_STATION, "station_1", Step.AWAIT_RECEIPT
    m._routes = router.candidates((nav.k.x, nav.k.y), (stop[0], stop[1]), 0.0)
    m._start_route(m._routes[0])
    m._now = m._leg_limit + 1.0
    m._drive()
    kinds = [k for k, _ in events]
    assert "arrived_in_zone" in kinds and "direction_blocked" not in kinds
    assert m.step is Step.AWAIT_RECEIPT
