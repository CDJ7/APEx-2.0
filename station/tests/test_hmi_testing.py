"""Restyled HMI - Testing tab (manual Nav2 tests, obstacles, mock cell, scenarios, mode switch) and the
admin station editor dialog."""

import os
import shutil
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from apex_station.ui.bridge import QtBridge  # noqa: E402
from apex_station.ui.hmi import testing_controller as tc_mod  # noqa: E402
from apex_station.ui.pages.base import AppContext  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "ros2_ws" / "src" / "apex_bringup" / "maps" / "apex_lab"


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    from apex_station.ui.hmi.tokens import apply_theme
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    return app


@pytest.fixture()
def win(qapp, sim, monkeypatch):
    from apex_station.ui.hmi.window import HmiWindow
    monkeypatch.setattr(tc_mod, "confirm", lambda *a, **k: True)
    errors = []
    monkeypatch.setattr(tc_mod, "error", lambda _p, title, text: errors.append(f"{title}: {text}"))
    bridge = QtBridge(sim.core.bus)
    w = HmiWindow(lambda t: AppContext(cfg=sim.core.cfg, core=sim.core, bridge=bridge, toasts=t))
    w.resize(1600, 960)
    w.show()
    w.show_tab(2)
    w.errors = errors
    w.restarts = []
    w.test_ctl.restart = w.restarts.append
    w.toasts_seen = []
    orig = w._notify
    w._notify = lambda level, text: (w.toasts_seen.append(text), orig(level, text))
    w.test_ctl.notify = w._notify
    qapp.processEvents()
    yield w
    w.close()
    w.deleteLater()
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def _pump(qapp, sim, cond, limit=600.0):
    end = sim.now + limit
    while sim.now < end:
        sim.step()
        if int(sim.now * 10) % 5 == 0:
            qapp.processEvents()
        if cond():
            qapp.processEvents()
            return True
    return False


def test_testing_tab_has_the_sub_views(win):
    from apex_station.ui.hmi.testing import SUB_VIEWS
    assert SUB_VIEWS[:4] == ["Nav2 & map", "Scenarios", "Mock cell", "Logs & telemetry"]
    assert win.test_tab.drive is not None and hasattr(win.test_tab.drive, "stop_now")


def test_manual_goal_to_a_station_then_back_to_normal(qapp, sim, win):
    n, ctl = win.test_tab.nav2, win.test_ctl
    _pump(qapp, sim, lambda: sim.idle_docked(), 30)
    n.test_btn.setChecked(True)
    assert sim.core.status()["test"]["active"]
    ctl.goto_zone("station_2")
    assert _pump(qapp, sim, lambda: sim.core.status()["test"]["state"] == "reached", 400)
    r = sim.core.status()["robot"]
    assert abs(r["x"] - 13.34) < 0.25 and abs(r["y"] - 6.25) < 0.25
    ctl._on_status(sim.core.status(), force=True)
    assert "reached" in n.state.value.text()
    # orders wait while testing
    oid = sim.core.create_order("t", "Station 1", [{"part_number": "BLT-M8x25", "quantity": 1}])["id"]
    _pump(qapp, sim, lambda: False, 5)
    assert sim.job_step() == "IDLE"
    n.test_btn.setChecked(False)
    assert not sim.core.status()["test"]["active"]
    assert _pump(qapp, sim, lambda: sim.job_step() not in ("IDLE",), 60)
    assert sim.order_status(oid) in ("Queued", "Loading", "InTransit")


def test_manual_test_refused_while_a_job_runs(qapp, sim, win):
    sim.core.create_order("t", "Station 1", [{"part_number": "BLT-M8x25", "quantity": 1}])
    assert _pump(qapp, sim, lambda: sim.job_step() not in ("IDLE",), 60)
    win.test_tab.nav2.test_btn.setChecked(True)
    qapp.processEvents()
    assert not sim.core.status()["test"]["active"]
    assert not win.test_tab.nav2.test_btn.isChecked()


def test_obstacles_and_picked_box(qapp, sim, win):
    ctl = win.test_ctl
    ctl.toggle_obstacle("barrier_top", True)
    assert "barrier_top" in sim.link.obstacles
    ctl._picked(11.0, 2.26)
    ctl.place_box()
    assert any(o.startswith("picked_box_") for o in sim.link.obstacles)
    ctl.clear_obstacles()
    assert sim.link.obstacles == []


def test_point_goal_and_start_pose(qapp, sim, win):
    ctl, n = win.test_ctl, win.test_tab.nav2
    _pump(qapp, sim, lambda: sim.idle_docked(), 30)
    n.test_btn.setChecked(True)
    ctl._picked(12.0, 2.26)
    ctl.goto_point()
    assert _pump(qapp, sim, lambda: sim.core.status()["test"]["state"] == "reached", 400)
    ctl._picked(15.6, 4.0)                       # keepout
    ctl.set_pose()
    assert any("keepout" in t for t in win.toasts_seen)
    ctl._picked(10.0, 2.26)
    ctl.set_pose()
    r = sim.core.status()["robot"]
    assert abs(r["x"] - 10.0) < 0.01 and abs(r["y"] - 2.26) < 0.01
    n.test_btn.setChecked(False)


def test_mock_cell_fault_injection_and_leds(qapp, sim, win):
    ctl = win.test_ctl
    win.test_tab.show_view(2)
    ctl.inject("no_ack")
    sim.core.create_order("t", "Station 2", [{"part_number": "BLT-M8x25", "quantity": 1}])
    assert _pump(qapp, sim, lambda: sim.job_step() == "FAULT", 300)
    ctl._update_cell(sim.core.status())
    assert win.test_tab.cell.kv["safety"].value.text().startswith("OK")
    ctl.cell_clear = None
    win.test_tab.cell.clear.emit()
    assert any("cleared" in t for t in win.toasts_seen)


def test_telemetry_fields(qapp, sim, win):
    win.test_tab.show_view(3)
    _pump(qapp, sim, lambda: False, 5)
    win.test_ctl._update_tele(sim.core.status())
    t = win.test_tab.logs.tele
    assert t.kv["battery"].value.text().endswith("%")
    assert t.kv["step"].value.text() == "IDLE"


def test_mode_switch_confirms_and_is_blocked_by_open_orders(qapp, sim, win):
    ctl = win.test_ctl
    _pump(qapp, sim, lambda: sim.idle_docked(), 30)
    ctl.request_mode(False)
    assert win.restarts == ["ros"]
    sim.core.create_order("t", "Station 2", [{"part_number": "BLT-M8x25", "quantity": 1}])
    ctl.request_mode(False)
    assert win.restarts == ["ros"]
    assert any("Mode not changed" in t for t in win.toasts_seen)


def test_restart_command_replaces_link():
    import sys
    old = getattr(sys, "orig_argv", None)
    sys.orig_argv = ["python3", "-m", "apex_station", "--link", "sim", "--time-scale", "4"]
    try:
        prog, args = tc_mod.restart_command("ros")
    finally:
        if old is not None:
            sys.orig_argv = old
    assert prog == "python3" and args == ["-m", "apex_station", "--time-scale", "4", "--link", "ros"]


def test_one_scenario_runs_in_the_background_and_replays(qapp, win):
    ctl = win.test_ctl
    win.test_tab.show_view(1)
    ctl.run_scenarios("blocked_spur")
    end = time.monotonic() + 120
    while ctl._scen_busy and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.01)
    row = next(r for r in ctl.scen_rows if r.name == "blocked_spur")
    assert row.result == "PASS", row.measured
    ctl.show_replay("blocked_spur")
    v = win.test_tab.scenarios
    assert v.slider.maximum() > 10
    v.slider.setValue(v.slider.maximum())
    assert "NAV_BLOCKED" in v.replay_info.text() or "t =" in v.replay_info.text()


# ---------------------------------------------------------------------- station editor dialog
@pytest.fixture()
def editor(tmp_path):
    from apex_station.core.site_editor import SiteEditor
    for f in ("route_graph.yaml", "zones.yaml"):
        shutil.copy2(SITE / f, tmp_path / f)
    shutil.copy2(ROOT / "station" / "config" / "station.yaml", tmp_path / "station.yaml")
    return SiteEditor(tmp_path / "station.yaml", tmp_path / "history", tmp_path / "route_graph.yaml",
                      tmp_path / "zones.yaml")


def test_station_editor_dialog_add_and_undo(qapp, editor, monkeypatch):
    from apex_station.ui.hmi import station_editor as se
    monkeypatch.setattr(se, "confirm", lambda *a, **k: True)
    errs = []
    monkeypatch.setattr(se, "error", lambda _p, title, text: errs.append(text))
    d = se.StationEditorDialog(editor, lambda z: 0)
    d.show()
    assert d.list.count() == 3
    d.start_add()
    d._picked(11.0, 2.0)                                   # too close to the path
    assert not d.b_save.isEnabled() and "Too close" in d.p_checks.text()
    d._picked(11.0, 1.4)
    assert d.b_save.isEnabled()
    d.save()
    assert d.list.count() == 4 and d.changed and not errs
    d.undo()
    assert d.list.count() == 3
    d.close()
    d.deleteLater()


def test_station_editor_blocks_a_station_with_open_deliveries(qapp, editor, monkeypatch):
    from apex_station.ui.hmi import station_editor as se
    errs = []
    monkeypatch.setattr(se, "error", lambda _p, title, text: errs.append(title))
    d = se.StationEditorDialog(editor, lambda z: 2 if z == "station_2" else 0)
    d.list.setCurrentRow(1)
    assert not d.b_move.isEnabled() and not d.b_remove.isEnabled() and not d.b_rename.isEnabled()
    d.remove()
    assert errs == ["Cannot remove"] and "station_2" in editor.site.zones
    d.close()
    d.deleteLater()


def test_edit_stations_needs_the_admin_pin(qapp, win, monkeypatch):
    opened = []
    monkeypatch.setattr(win.admin, "unlock", lambda parent=None: False)
    from apex_station.ui.hmi import station_editor as se
    monkeypatch.setattr(se.StationEditorDialog, "exec", lambda self: opened.append(1))
    win.edit_stations()
    assert opened == []
