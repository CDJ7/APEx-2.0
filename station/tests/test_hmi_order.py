"""Restyled HMI - Order / Receive tab: cart rules, sending, Part Received, history, part icons, admin PIN."""

import os
import sqlite3
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from apex_station.core.database import Database  # noqa: E402
from apex_station.core.inventory import InventoryService, ValidationError  # noqa: E402
from apex_station.ui.bridge import QtBridge  # noqa: E402
from apex_station.ui.hmi import order_controller  # noqa: E402
from apex_station.ui.hmi.admin import AdminSession  # noqa: E402
from apex_station.ui.hmi.part_style import part_style  # noqa: E402
from apex_station.ui.pages.base import AppContext  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    from apex_station.ui.hmi.tokens import apply_theme
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    return app


@pytest.fixture()
def win(qapp, sim, monkeypatch):
    """The HMI window on the Order / Receive tab; confirm dialogs answer Yes."""
    from apex_station.ui.hmi.window import HmiWindow
    monkeypatch.setattr(order_controller, "confirm", lambda *a, **k: True)
    errors = []
    monkeypatch.setattr(order_controller, "error", lambda _p, title, text: errors.append(f"{title}: {text}"))
    bridge = QtBridge(sim.core.bus)
    w = HmiWindow(lambda t: AppContext(cfg=sim.core.cfg, core=sim.core, bridge=bridge, toasts=t))
    w.resize(1600, 960)
    w.show()
    w.show_tab(1)
    w.errors = errors
    qapp.processEvents()
    yield w
    w.close()
    w.deleteLater()                    # a closed window stays alive; later theme changes would restyle it
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def _part(sim, number):
    return sim.core.inventory.get_by_number(number)


def _wait(qapp, cond, s=15.0):
    end = time.monotonic() + s
    while time.monotonic() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


# ----------------------------------------------------------------- data
def test_old_database_gets_category_and_icon(tmp_path):
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE parts (id INTEGER PRIMARY KEY AUTOINCREMENT, part_number TEXT NOT NULL UNIQUE, "
              "name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', location TEXT NOT NULL DEFAULT '', "
              "part_code INTEGER NOT NULL DEFAULT 0, quantity INTEGER NOT NULL DEFAULT 0, damaged_qty INTEGER NOT "
              "NULL DEFAULT 0, reorder_threshold INTEGER NOT NULL DEFAULT 0, unit TEXT NOT NULL DEFAULT 'ea', "
              "status TEXT NOT NULL DEFAULT 'Active', updated_at TEXT NOT NULL)")
    c.execute("INSERT INTO parts(part_number, name, part_code, quantity, updated_at) VALUES ('NUT-M5', 'Hex nut M5', "
              "5, 10, '2026-12-01')")
    c.commit()
    c.close()
    db = Database(path)
    inv = InventoryService(db)
    p = inv.get_by_number("NUT-M5")
    assert p["quantity"] == 10 and p["icon"] == "" and p["category"] == ""     # data kept, columns added
    assert part_style(p) == ("nut", "Fasteners")                                 # guessed until set
    inv.update(p["id"], {"icon": "gear", "category": "Spares"})
    assert part_style(inv.get(p["id"])) == ("gear", "Spares")
    with pytest.raises(ValidationError):
        inv.update(p["id"], {"icon": "../x"})
    db.close()


def test_admin_pin():
    a = AdminSession("4321")
    assert a.check("4321") and a.check(" 4321 ") and not a.check("1234")
    seen = []
    a.changed.connect(seen.append)
    a.set_active(True)
    a.set_active(True)
    a.set_active(False)
    assert seen == [True, False]


# ----------------------------------------------------------------- order
def test_cart_follows_stock_and_plc_limits(win, sim):
    ctl = win.order_ctl
    gp = _part(sim, "GRP-PAD-01")                  # 4 in stock
    ctl.add_to_cart(gp["id"], 3)
    ctl.add_to_cart(gp["id"], 3)                   # capped at the stock
    assert ctl.cart[gp["id"]] == 4
    manual = _part(sim, "FLT-AIR-01")              # part code 0: manual pick, not in the cell
    ctl.add_to_cart(manual["id"], 1)
    assert manual["id"] not in ctl.cart
    bolt = _part(sim, "BLT-M8x25")
    ctl.add_to_cart(bolt["id"], 30)                # 34 parts > 20 per trip: send is blocked
    cart = win.order_tab.order.cart
    assert not cart.send_btn.isEnabled() and "too many parts" in cart.limit_text.text()
    ctl.set_qty(bolt["id"], 5)
    assert cart.send_btn.isEnabled() and cart.send_btn.text().strip() == f"Send order to {ctl.dest}"
    ctl.remove(gp["id"])
    assert list(ctl.cart) == [bolt["id"]]
    ctl.clear_cart()
    assert not ctl.cart and not cart.send_btn.isEnabled()


def test_send_order_remembers_station_and_reorders(win, sim):
    ctl = win.order_ctl
    ctl.set_dest("Station 3")
    nut, wsh = _part(sim, "NUT-M8"), _part(sim, "WSH-M8")
    ctl.add_to_cart(nut["id"], 4)
    ctl.add_to_cart(wsh["id"], 2)
    win.order_tab.order.cart.requester.setText("dana")
    win.order_tab.order.cart.notes.setText("bench 2")
    ctl.send()
    o = sim.core.orders.list(limit=1)[0]
    full = sim.core.orders.get(o["id"])
    assert (o["destination"], o["requester"], o["notes"]) == ("Station 3", "dana", "bench 2")
    assert [(ln["part_number"], ln["qty_ordered"]) for ln in full["lines"]] == [("NUT-M8", 4), ("WSH-M8", 2)]
    assert _part(sim, "NUT-M8")["quantity"] == nut["quantity"] - 4                # stock reserved
    assert not ctl.cart and ctl._pref("hmi.last_destination") == "Station 3"
    assert ctl._pref("hmi.requester") == "dana"
    ctl.set_dest("Station 1")
    ctl.reorder(o["id"])
    assert ctl.dest == "Station 3" and ctl.cart == {nut["id"]: 4, wsh["id"]: 2}
    assert "#%d" % o["id"] in win.order_tab.order.recent.rows.itemAt(0).widget().findChildren(
        type(win.order_tab.order.cart.usual))[0].text()


def test_parts_grid_search_and_category(win, sim):
    ctl = win.order_ctl
    ctl._on_filter("", "Electrical")
    names = [p.part_number for p in win.order_tab.order.parts._parts]
    assert names and all(n.split("-")[0] in ("SNS", "RLY", "FUS", "CBL") for n in names)
    ctl._on_filter("m8", "")
    assert {p.part_number for p in win.order_tab.order.parts._parts} >= {"BLT-M8x25", "NUT-M8", "WSH-M8"}
    ctl._on_filter("no-such-part", "")
    assert win.order_tab.order.parts.empty.isVisibleTo(win.order_tab.order.parts)


# ----------------------------------------------------------------- receive + history
def test_part_received_books_ok_damaged_missing(qapp, win, sim):
    ctl = win.order_ctl
    o = sim.core.create_order("dana", "Station 2", [{"part_number": "BLT-M8x25", "quantity": 3},
                                                     {"part_number": "NUT-M8", "quantity": 2}])
    assert sim.run_until(lambda: sim.order_status(o["id"]) == "Delivered")
    win.open_receive()
    ctl.refresh()
    rx = win.order_tab.receive
    assert rx.order_id == o["id"] and rx.received.isVisible()
    assert "Robot is at Station 2" == rx.b_title.text()
    assert win.order_tab.nav.buttons[1].text().endswith("1")                     # count on the sub-nav
    bolt_row, nut_row = rx._rows
    bolt_row.dmg.set_value(1)
    bolt_row.mis.set_value(5)                      # capped: 1 damaged + 2 missing = 3 loaded
    assert (bolt_row.ln.ok, bolt_row.ln.damaged, bolt_row.ln.missing) == (0, 1, 2)
    assert "1 damaged" in rx.check.text() and "2 missing" in rx.check.text()
    ctl.refresh()                                  # a refresh keeps what the worker entered
    assert rx._rows[0].ln.missing == 2
    ctl.part_received()
    assert _wait(qapp, lambda: sim.order_status(o["id"]) != "Delivered")
    assert not win.errors
    full = sim.core.orders.get(o["id"])
    got = {ln["part_number"]: (ln["qty_ok"], ln["qty_damaged"], ln["qty_missing"]) for ln in full["lines"]}
    assert got == {"BLT-M8x25": (0, 1, 2), "NUT-M8": (2, 0, 0)}
    kinds = sorted(d["kind"] for d in sim.core.orders.discrepancies() if d["order_id"] == o["id"])
    assert kinds == ["Damaged", "Missing"]
    assert _wait(qapp, lambda: rx.order_id is None)                               # nothing left to receive
    # history: the discrepancy filter finds it, the details explain it
    win.order_tab.show_view(2)
    ctl._on_hist_filter("", 4)
    assert ctl.tab.history._ids == [o["id"]]
    ctl._select_history(o["id"])
    h = win.order_tab.history
    assert "Damaged: 1 × Hex bolt M8x25 8.8" in h.disc.text() and "Missing: 2" in h.disc.text()
    assert h.timeline.rowCount() > 3 and not h.b_cancel.isVisible()


def test_history_cancel_returns_stock(qapp, win, sim):
    ctl = win.order_ctl
    sim.core.auto_approve = False
    before = _part(sim, "RLY-24VDC")["quantity"]
    o = sim.core.create_order("dana", "Station 1", [{"part_number": "RLY-24VDC", "quantity": 2}])
    assert sim.order_status(o["id"]) == "Pending"
    win.order_tab.show_view(2)
    ctl._select_history(o["id"])
    h = win.order_tab.history
    assert h.b_approve.isVisible() and h.b_cancel.isVisible()
    ctl.cancel(o["id"])
    assert _wait(qapp, lambda: sim.order_status(o["id"]) == "Cancelled")
    assert _part(sim, "RLY-24VDC")["quantity"] == before


def test_admin_icon_edit_needs_pin(win, sim, monkeypatch):
    ctl = win.order_ctl
    p = _part(sim, "GRP-PAD-01")
    monkeypatch.setattr(win.admin, "unlock", lambda parent=None: False)          # wrong PIN / cancelled
    ctl.edit_part(p["id"])
    assert _part(sim, "GRP-PAD-01")["icon"] == "pad"
    win.admin.set_active(True)
    assert win.top.user.text().strip().endswith("Admin")

    class Picker:
        def __init__(self, *_a):
            self.icon_name = "tool"
            self.category = type("E", (), {"text": lambda _s: "Tools"})()

        def exec(self):
            return True

    monkeypatch.setattr(order_controller, "IconPicker", Picker)
    ctl.edit_part(p["id"])
    assert (_part(sim, "GRP-PAD-01")["icon"], _part(sim, "GRP-PAD-01")["category"]) == ("tool", "Tools")
