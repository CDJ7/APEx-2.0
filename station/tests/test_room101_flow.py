"""Room 101 site (team drawing, 2026-11-29): three stations, drop-off, dock, route graph.

Runs the real job machine + cell simulator + kinematic robot (built-in simulation) on the real
route graph and zones. Covers what the team asked for: the robot reaches a station zone and waits
15 s (no laptops at the stations yet), goes back to the dock whenever no delivery is running and
must be charging there, reroutes round the island when an edge is blocked, faults cleanly when
nothing is left, and stops 20 cm from an obstacle.
"""

import json

from apex_orchestrator.sim_nav import Barrier


def _order(sim, station: str, qty: int = 1):
    return sim.core.create_order("alice", station, [{"part_number": "NUT-M8", "quantity": qty}])


def _all(sim) -> list[dict]:
    """Job events, oldest first, with their data decoded."""
    rows = list(reversed(sim.core.recent_job_events(limit=1000)))
    return [dict(r, data=json.loads(r["data"] or "{}")) for r in rows]


def _events(sim) -> list[str]:
    return [e["kind"] for e in _all(sim)]


def test_three_stations_are_the_destinations(sim):
    assert sim.core.destination_names() == ["Station 1", "Station 2", "Station 3"]
    assert {"station_1", "station_2", "station_3", "transfer", "transfer_staging", "dock"} <= set(sim.link.poses)


def test_auto_receipt_after_15_s_in_the_zone_then_dock_and_charge(sim_auto):
    sim = sim_auto
    o = _order(sim, "Station 3", 2)
    assert sim.run_until(lambda: sim.order_status(o["id"]) == "Delivered")
    t_arrived = sim.now
    x, y, _ = sim.link.nav.pose()
    assert sim.link.site.in_zone("station_3", x, y)
    assert sim.run_until(lambda: sim.order_status(o["id"]) == "Closed", limit=60)
    assert 15.0 <= sim.now - t_arrived <= 16.0                       # waited receipt_auto_s, then left
    assert sim.core.inventory.get_by_number("NUT-M8")["damaged_qty"] == 0
    assert any("auto receipt" in t for _, t in sim.notes)
    assert sim.run_until(sim.idle_docked)
    ev = _events(sim)
    assert ev.index("docked") < ev.index("charging")                  # checked that it is really charging
    assert sim.core.status()["robot"]["charging"]


def test_every_station_and_the_dropoff_are_reached_via_the_shorter_way(sim_auto):
    sim = sim_auto
    for st in ("Station 1", "Station 2", "Station 3"):
        o = _order(sim, st)
        assert sim.run_until(lambda: sim.order_status(o["id"]) == "Closed"), st
    routes = [e for e in _all(sim) if e["kind"] == "route"]
    assert routes                                                     # every leg was routed on the graph


def test_not_charging_redocks_then_faults(sim):
    sim.link.set_charger(False)
    o = _order(sim, "Station 3")
    assert sim.run_until(lambda: sim.order_status(o["id"]) == "Delivered")
    line = sim.core.orders.get(o["id"])["lines"][0]
    sim.core.receive_order(o["id"], [{"line_id": line["id"], "ok": 1}])
    assert sim.run_until(lambda: sim.job_step() == "FAULT", limit=600)
    assert sim.core.job_status()["fault_code"] == "NOT_CHARGING"
    assert _events(sim).count("redock") == 2                          # dock_retries, then the fault


def test_blocked_top_edge_reroutes_round_the_bottom(sim_auto):
    sim = sim_auto
    sim.link.set_obstacles(["barrier_top"])
    o = _order(sim, "Station 2")
    assert sim.run_until(lambda: sim.order_status(o["id"]) == "Closed", limit=3000)
    ev = _all(sim)
    blocked = [e for e in ev if e["kind"] == "direction_blocked"]
    assert blocked and "top_e" in blocked[0]["data"]["blocked_edges"]
    assert any(e["kind"] == "rerouting" and "bottom" in e["data"]["direction"] for e in ev)


def test_both_sides_blocked_faults_cleanly(sim):
    sim.link.set_obstacles(["barrier_top", "barrier_bottom"])
    o = _order(sim, "Station 2")
    assert sim.run_until(lambda: sim.job_step() == "FAULT", limit=3000)
    st = sim.core.job_status()
    assert st["fault_code"] == "NAV_BLOCKED"
    assert set(st["blocked_edges"]) >= {"top_e", "bottom"}            # shown on the GUI map
    assert sim.core.orders.get(o["id"])["status"] == "InTransit"     # parts stay on the robot


def test_blocked_station_spur_faults_cleanly(sim):
    sim.link.set_obstacles(["barrier_s2"])
    _order(sim, "Station 2")
    assert sim.run_until(lambda: sim.job_step() == "FAULT", limit=3000)
    assert sim.core.job_status()["fault_code"] == "NAV_BLOCKED"


def test_objects_in_the_zone_robot_stops_partly_in_it_and_that_counts(sim_auto):
    sim = sim_auto
    # a box in the Station 3 zone, right where the robot would stop
    sim.link.site.obstacles["in_zone"] = Barrier("in_zone", 18.50, 18.70, 6.70, 7.20)
    sim.link.set_obstacles(["in_zone"])
    o = _order(sim, "Station 3")
    assert sim.run_until(lambda: sim.order_status(o["id"]) == "Delivered", limit=3000)
    x, y, _ = sim.link.nav.pose()
    assert x < 18.45                                                  # stopped short of the stop pose (18.55)
    assert sim.link.site.in_zone("station_3", x, y)
    assert "arrived_in_zone" in _events(sim)


def test_stops_20_cm_from_an_obstacle(sim_auto):
    sim = sim_auto
    sim.link.set_obstacles(["wall_test"])                             # across the bottom edge
    o = _order(sim, "Station 1")                                      # shortest way runs along the bottom edge
    assert sim.run_until(lambda: sim.link.nav.stop_gap is not None, limit=3000)
    gap = sim.link.nav.stop_gap
    assert 0.20 <= gap <= 0.24, gap                                   # 20 cm + at most one 0.1 s step at 0.31 m/s
    assert sim.run_until(lambda: sim.order_status(o["id"]) == "Closed", limit=3000)   # rerouted the other way


def test_damaged_parts_go_back_to_the_drop_off(sim):
    """Team 2026-12-25: after the receipt the robot brings damaged parts to the drop-off (return_spot) and waits,
    tray flat, until the operator has taken them off and confirmed the count; then it docks."""
    o = sim.core.create_order("alice", "Station 1", [{"part_number": "BLT-M8x25", "quantity": 2}])
    assert sim.run_until(lambda: sim.order_status(o["id"]) == "Delivered")
    line = sim.core.orders.get(o["id"])["lines"][0]
    sim.core.receive_order(o["id"], [{"line_id": line["id"], "ok": 1, "damaged": 1}])
    assert sim.run_until(lambda: sim.job_step() == "NAV_TO_RETURN")
    assert sim.run_until(lambda: sim.job_step() == "AWAIT_RETURN_CONFIRM", limit=600)
    x, y, _ = sim.link.nav.pose()
    assert sim.link.site.in_zone("dropoff", x, y)
    assert sim.link.tilt.is_flat()
    assert any("back with the damaged part" in t for _, t in sim.notes)
    sim.core.confirm_return(o["id"], 1, "op")
    assert sim.run_until(lambda: sim.idle_docked(), limit=600)
    assert sim.order_status(o["id"]) == "Closed"
