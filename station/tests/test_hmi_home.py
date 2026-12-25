"""Restyled HMI - Home tab: wait estimates, plain-language status, live window against the simulation."""

import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from apex_station.ui.bridge import QtBridge  # noqa: E402
from apex_station.ui.hmi.live_model import alarms, nice_route, reroute_text, robot_text, route_steps  # noqa: E402
from apex_station.ui.hmi.wait_estimate import (  # noqa: E402
    QueueEntry, WaitModel, estimate_queue, history_factor, path_remaining,
)
from apex_station.ui.pages.base import AppContext  # noqa: E402


# ----------------------------------------------------------------- pure logic
def test_path_remaining_along_polyline():
    route = [(0, 0), (10, 0), (10, 5)]
    assert path_remaining(route, (0, 0)) == pytest.approx(15)
    assert path_remaining(route, (4, 0.2)) == pytest.approx(11)
    assert path_remaining(route, (10, 5)) == pytest.approx(0)


def test_queue_waits_grow_with_position_and_scale():
    legs = {("dropoff", "s1"): 10.0, ("dropoff", "s2"): 20.0, ("s1", "dropoff"): 10.0, ("s2", "dropoff"): 20.0}
    model = WaitModel(speed_mps=0.25, load_s_per_part=8, load_overhead_s=10, station_dwell_s=15, undock_s=20)
    entries = [QueueEntry(1, "s2", 3, active=True, step="NAV_TO_STATION", remaining_route_m=5.0),
               QueueEntry(2, "s1", 2), QueueEntry(3, "s2", 1)]
    est = estimate_queue(entries, model, lambda a, b: legs[(a, b)], robot_to_dropoff_m=0)
    assert est[0].wait_s == pytest.approx(20)                                  # 5 m / 0.25 m/s
    assert est[1].wait_s == pytest.approx(20 + 15 + 80 + (10 + 16) + 40)       # dwell, back, load 2, drive
    assert est[0].wait_s < est[1].wait_s < est[2].wait_s
    model.time_scale = 4.0                                                     # built-in sim runs 4x faster
    assert estimate_queue(entries, model, lambda a, b: legs[(a, b)], 0)[0].wait_s == pytest.approx(5)


def test_waiting_at_station_is_zero_and_loading_counts_parts_left():
    model = WaitModel(speed_mps=1.0, load_s_per_part=10)
    legs = lambda a, b: 30.0  # noqa: E731
    at = estimate_queue([QueueEntry(1, "s", 4, True, "AWAIT_RECEIPT")], model, legs, 0)[0]
    assert at.wait_s == 0 and at.progress == 1.0
    ld = estimate_queue([QueueEntry(1, "s", 4, True, "LOADING", counted=1)], model, legs, 0)[0]
    assert ld.wait_s == pytest.approx(3 * 10 + 30)


def test_history_factor_needs_samples_and_is_clamped():
    assert history_factor([(10, 10)] * 2) == 1.0
    assert history_factor([(12, 10), (13, 10), (11, 10)]) == pytest.approx(1.2)
    assert history_factor([(100, 10)] * 5) == 2.0


def test_route_wording():
    assert nice_route("via right-bottom-left-top", avoid="top") == "via the bottom path"
    assert nice_route("via bottom") == "via the bottom path"
    assert route_steps("via right-bottom-left") == "Right → bottom → left"
    assert reroute_text(["top_e"], "a static object", "via right-bottom-left-top") == \
        "Top path blocked by a static object - rerouting via the bottom path"
    assert "no clear route" in reroute_text(["s2_spur"], "an object", None)


def test_alarms_and_robot_text_from_snapshot():
    ok = {"connected": True, "job": {"step": "NAV_TO_STATION"}, "cell": {"connected": True, "safety_ok": True},
          "arm": {}, "robot": {"battery": 80}}
    assert alarms(ok) == []
    assert robot_text(ok, "Station 2")[0] == "Driving to Station 2"
    fault = dict(ok, job={"step": "FAULT", "fault_code": "NAV_BLOCKED", "fault_text": "both blocked"})
    assert [a.severity for a in alarms(fault)] == ["alarm"]
    assert alarms({"connected": False})[0].source == "Link"
    low = dict(ok, robot={"battery": 12, "charging": False})
    assert alarms(low)[0].severity == "warn"


# ----------------------------------------------------------------- widgets / live window
@pytest.fixture(scope="module")
def qapp():
    from apex_station.ui.hmi.tokens import apply_theme
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    return app


def test_map_draws_with_robot_facing_north(qapp):
    """Regression: at yaw 90° the robot's size used m11 (= 0) and blanked the whole map."""
    from apex_station.ui.hmi.map_canvas import MapCanvas
    from apex_station.ui.hmi.tokens import P
    m = MapCanvas()
    m.resize(800, 450)
    m.show()
    qapp.processEvents()
    m.set_robot(13.34, 6.25, math.pi / 2)
    qapp.processEvents()
    assert m.viewport().grab().toImage().pixelColor(400, 30).name() == P.map_bg
    m.close()


def _window(sim):
    from apex_station.ui.hmi.window import HmiWindow
    bridge = QtBridge(sim.core.bus)
    win = HmiWindow(lambda t: AppContext(cfg=sim.core.cfg, core=sim.core, bridge=bridge, toasts=t))
    win.setAttribute(Qt.WA_DeleteOnClose)   # free it on close (later theme changes would restyle live windows)
    win.resize(1600, 960)
    win.show()
    return win


@pytest.fixture(autouse=True)
def _free_windows():
    """Closed windows are only deleted by the event loop; flush so later tests don't restyle them."""
    yield
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_home_follows_a_rerouted_delivery(qapp, sim):
    win = _window(sim)
    home, ctl = win.home, win.home_ctl
    a = sim.core.create_order("dana", "Station 2", [{"part_number": "BLT-M8x25", "quantity": 2}])
    sim.core.create_order("alice", "Station 1", [{"part_number": "NUT-M8", "quantity": 1}])
    assert sim.run_until(lambda: sim.job_step() == "LOADING")
    qapp.processEvents()
    ctl.refresh()
    assert home.queue.count.text() == "2 orders"
    assert home.status.state.text() == "Loading parts"
    sim.link.set_obstacles(["barrier_top"])
    events = []
    win.ctx.bridge.job_event.connect(lambda e: events.append(e["kind"]))
    assert sim.run_until(lambda: "rerouting" in events)
    qapp.processEvents()
    assert home.map.history and "rerouting via the bottom path" in home.map.history[0].text
    assert home.map.history[0].text.startswith("Top path blocked by a static object")
    assert home.map.overlay.banner.isVisible()
    home.map.clear_reroute()
    assert not home.map.overlay.banner.isVisible() and home.map.history          # history keeps the note
    assert sim.run_until(lambda: sim.order_status(a["id"]) == "Delivered")
    qapp.processEvents()
    ctl.refresh()
    assert home.action.isVisible() and "needs receiving" in home.action.title.text()
    win.open_receive()
    assert win.stack.currentIndex() == 1 and win.order_tab.stack.currentIndex() == 1
    win.close()


def test_top_bar_shows_simulation_and_alarm_count(qapp, sim):
    win = _window(sim)
    sim.run_until(lambda: sim.core.status().get("connected"), 5)
    qapp.processEvents()
    win._tick()
    win.home_ctl.refresh()
    assert win.top.mode.text() == "SIMULATION"
    assert win.top.alarms.text().strip() == "No alarms"
    win._set_alarms(alarms({"connected": False}))
    assert win.top.alarms.text().strip() == "1 alarm"
    win.close()


def test_return_wording_names_the_drop_off():
    """Team 2026-12-25: damaged parts go back to the drop-off - Home says where."""
    from apex_bringup.site import Site
    from apex_station.ui.hmi.live_model import return_place
    site = Site.load()
    assert return_place(site) == "the drop-off"
    st = {"connected": True, "job": {"step": "AWAIT_RETURN_CONFIRM"}}
    assert robot_text(st, "Station 2", return_place(site))[0] == "At the drop-off - take the damaged parts off"
    st["job"]["step"] = "NAV_TO_RETURN"
    assert robot_text(st, "Station 2", return_place(site))[0] == "Bringing damaged parts to the drop-off"
    site.return_spot = None
    assert return_place(site) == "the station"
