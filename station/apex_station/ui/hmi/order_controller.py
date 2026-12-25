"""Wires the Order / Receive tab to ``StationCore`` (the only writer).

* **Order** - parts grid (search, categories, stock), cart with steppers, destination (defaults to the
  station's usual one), priority, PLC limits (lines / parts per trip), Reorder, admin icon editing.
* **Receive** - deliveries waiting for a receipt; OK / Damaged / Missing per line; **Part Received**
  sends the receipt to the orchestrator (in the background - in ROS mode it is a service call) and books it.
* **History** - search + filter, lines, discrepancies, job timeline in plain words, Approve / Cancel / Reorder.

Nothing here changes how orders, receipts or jobs work - the rules stay in ``StationCore`` / ``OrderService``.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Any, Callable

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QKeySequence, QShortcut

from apex_station.core.inventory import ValidationError
from apex_station.core.states import OrderStatus
from apex_station.ui.bridge import run_in_background
from apex_station.ui.hmi.admin import AdminSession
from apex_station.ui.hmi.live_model import route_steps
from apex_station.ui.hmi.order_receive import (
    Delivery, IconPicker, OrderReceiveTab, PartInfo, ReceiveLine, StationChoice,
)
from apex_station.ui.hmi.part_style import part_style
from apex_station.ui.hmi.tokens import P
from apex_station.ui.widgets import confirm, error

OPEN = [s.value for s in OrderStatus if s.is_open]
HISTORY_STATUS: list[list[str] | None] = [None, OPEN, ["Closed"], ["Cancelled"], None]
EVENT_TEXT = {   # job event kind -> plain words for the timeline (unknown kinds: the kind with spaces)
    "job_queued": "Queued for the robot", "job_started": "Job started", "plc_ack": "PLC accepted the job",
    "route": "Route", "arrived": "Arrived", "arrived_in_zone": "Arrived in the zone",
    "final_approach_retry": "Lining up again at the drop-off", "loading_started": "Loading started",
    "part_counted": "Part reached the bin", "load_complete": "All parts loaded",
    "load_shortfall": "Not every part reached the bin", "shortfall_accepted": "Sent with the parts that were loaded",
    "direction_blocked": "Route blocked", "rerouting": "Rerouting", "receipt_auto": "Auto receipt (no laptop)",
    "receipt_confirmed": "Receipt confirmed", "receipt_reminder": "Receipt reminder",
    "return_at_station": "Damaged parts to hand back at the station", "return_dump_started": "Tilting the tray",
    "return_dumped": "Return tray emptied", "return_confirmed": "Return count confirmed",
    "return_reminder": "Return reminder", "tray_home": "Tray flat again", "docked": "Docked",
    "charging": "Charging confirmed", "redock": "Docking again", "job_done": "Job finished",
    "job_cancelled": "Job cancelled", "fault": "FAULT", "fault_reset_requested": "Fault reset requested",
    "fault_cleared": "Fault cleared", "resumed": "Resumed",
}
STEP_WORDS = {
    "UNDOCKING": "Leaving the dock", "NAV_TO_TRANSFER": "Driving to the drop-off", "LOADING": "Loading at the chute",
    "NAV_TO_STATION": "Driving to the station", "AWAIT_RECEIPT": "Arrived - waiting for the receipt",
    "NAV_TO_RETURN": "Taking damaged parts back", "RETURN_DUMP": "Tilting the tray", "NAV_TO_DOCK": "Going to the dock",
    "DOCKING": "Docking", "CHARGE_CHECK": "Checking it charges", "IDLE": "Idle", "FAULT": "FAULT",
}
PREF_REQUESTER = "hmi.requester"
PREF_DEST = "hmi.last_destination"


def _hhmm(iso: str | None) -> str:
    return (iso or "")[11:16]


def _when(iso: str | None) -> str:
    """'14:05' today, else 'Dec 24 14:05'."""
    if not iso:
        return ""
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso[:16]
    return t.strftime("%H:%M") if iso[:10] == datetime.now().astimezone().isoformat()[:10] else t.strftime("%b %d %H:%M")


def _age_s(iso: str | None) -> float:
    try:
        return max(0.0, time.time() - datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        return 0.0


def _clock(s: float) -> str:
    s = int(s)
    return f"{s // 60}:{s % 60:02d}"


def parts_summary(lines: list[dict], limit: int = 3) -> str:
    """'4 × Hex bolt M8x25 · 2 × Fuse 5 A' (+ 'and 2 more')."""
    bits = [f"{ln['qty_ordered']} × {ln['part_name']}" for ln in lines[:limit]]
    if len(lines) > limit:
        bits.append(f"+{len(lines) - limit} more")
    return " · ".join(bits)


class OrderController(QObject):
    def __init__(self, ctx: Any, tab: OrderReceiveTab, site: Any, admin: AdminSession,
                 notify: Callable[[str, str], None]):
        super().__init__(tab)
        self.ctx, self.tab, self.site, self.admin, self.notify = ctx, tab, site, admin, notify
        core = ctx.core
        self.core = core
        self.cart: dict[int, int] = {}                 # part_id -> qty (insertion order kept)
        self.search, self.category = "", ""
        self.dest = self._pref(PREF_DEST) or str(ctx.cfg.get("hmi.default_destination", "") or "")
        if self.dest not in core.destinations:
            self.dest = next(iter(core.destinations), "")
        self.rx_selected: int | None = None
        self.hist_selected: int | None = None
        self.hist_search, self.hist_filter = "", 0
        self._busy = False
        self._last_step = None

        o, r, h = tab.order, tab.receive, tab.history
        o.parts.filter_changed.connect(self._on_filter)
        o.parts.add.connect(self.add_to_cart)
        o.parts.edit.connect(self.edit_part)
        o.cart.qty_changed.connect(self.set_qty)
        o.cart.remove.connect(self.remove)
        o.cart.clear_all.connect(self.clear_cart)
        o.cart.dest_changed.connect(self.set_dest)
        o.cart.send.connect(self.send)
        o.cart.requester.setText(self._pref(PREF_REQUESTER) or ctx.operator)
        o.recent.reorder.connect(self.reorder)
        r.selected.connect(self._select_delivery)
        r.part_received.connect(self.part_received)
        h.filter_changed.connect(self._on_hist_filter)
        h.selected.connect(self._select_history)
        h.reorder.connect(self.reorder)
        h.approve.connect(self.approve)
        h.cancel.connect(self.cancel)
        tab.nav.changed.connect(lambda _i: self.refresh())
        tab.shown.connect(self.refresh)
        admin.changed.connect(lambda _on: self.refresh_parts())

        b = ctx.bridge
        b.orders_changed.connect(self.schedule)
        b.inventory_changed.connect(self.schedule)
        b.job_status.connect(self._on_status)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(120)
        self._debounce.timeout.connect(self.refresh)
        self._clock = QTimer(self)
        self._clock.timeout.connect(self._tick)
        self._clock.start(1000)
        for keys, fn in (("Ctrl+F", self._focus_search), ("Ctrl+Return", self._ctrl_enter),
                         ("Ctrl+Enter", self._ctrl_enter)):
            QShortcut(QKeySequence(keys), tab, fn)
        self.refresh()

    # ------------------------------------------------------------------ prefs (kept in the station database)
    def _pref(self, key: str) -> str:
        try:
            return str(self.core.db.scalar("SELECT value FROM meta WHERE key=?", (key,)) or "")
        except Exception:  # noqa: BLE001 - a missing pref must never break the page
            return ""

    def _set_pref(self, key: str, value: str) -> None:
        self.core.db.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET "
                             "value=excluded.value", (key, value))

    # ------------------------------------------------------------------ refresh
    def schedule(self) -> None:
        self._debounce.start()

    def _on_status(self, st: dict) -> None:
        step = ((st or {}).get("job") or {}).get("step")
        if step != self._last_step:           # "robot here" / receipt state only change with the step
            self._last_step = step
            self.schedule()

    def refresh(self) -> None:
        if not self.tab.isVisible():           # hidden: only the Receive count (it shows on the sub-nav)
            self._counts()
            return
        i = self.tab.stack.currentIndex()
        if i == 0:
            self.refresh_parts()
            self.refresh_cart()
            self.refresh_recent()
        elif i == 1:
            self.refresh_receive()
        elif i == 2:
            self.refresh_history()
        self._counts()

    def _counts(self) -> None:
        self.tab.nav.set_count(1, len(self.core.orders.list(status="Delivered", limit=50)))

    def _tick(self) -> None:
        r = self.tab.receive
        if r.order_id is not None and r.isVisible():
            o = self.core.orders.get(r.order_id)
            if o and o.get("delivered_at"):
                r.b_wait.setText(_clock(_age_s(o["delivered_at"])))

    def _focus_search(self) -> None:
        if self.tab.isVisible():
            i = self.tab.stack.currentIndex()
            w = self.tab.order.parts.search if i == 0 else self.tab.history.search if i == 2 else None
            if w is not None:
                w.setFocus()
                w.selectAll()

    def _ctrl_enter(self) -> None:
        if not self.tab.isVisible():
            return
        i = self.tab.stack.currentIndex()
        if i == 0 and self.tab.order.cart.send_btn.isEnabled():
            self.send()
        elif i == 1 and self.tab.receive.received.isVisible() and self.tab.receive.received.isEnabled():
            self.part_received()

    # ------------------------------------------------------------------ order: parts
    def _info(self, p: dict) -> PartInfo:
        icon, cat = part_style(p)
        return PartInfo(p["id"], p["part_number"], p["name"], p["location"], int(p["quantity"]), bool(p["low_stock"]),
                        icon, cat, bool(p["part_code"]), int(p["reorder_threshold"]))

    def parts(self) -> list[PartInfo]:
        return [self._info(p) for p in self.core.inventory.list_parts(status="Active")]

    def _on_filter(self, text: str, cat: str) -> None:
        self.search, self.category = text, cat
        self.refresh_parts()

    def refresh_parts(self) -> None:
        allp = self.parts()
        cats = sorted({p.category for p in allp}, key=lambda c: (c == "Other", c))
        self.tab.order.parts.set_categories(cats)
        q = self.search.lower()
        shown = [p for p in allp if (not self.category or p.category == self.category)
                 and (not q or q in f"{p.part_number} {p.name} {p.slot}".lower())]
        shown.sort(key=lambda p: (not p.orderable, p.on_hand == 0, p.category, p.name))
        self.tab.order.parts.set_parts(shown, self.cart, self.admin.active)

    def edit_part(self, part_id: int) -> None:
        if not self.admin.active and not self.admin.unlock(self.tab):
            return
        p = self.core.inventory.get(part_id)
        if not p:
            return
        cats = sorted({i.category for i in self.parts()})
        dlg = IconPicker(self._info(p), cats, self.tab)
        if dlg.exec():
            try:
                self.core.inventory.update(part_id, {"icon": dlg.icon_name, "category": dlg.category.text().strip()},
                                           actor="admin", source="gui")
            except ValidationError as exc:
                error(self.tab, "Icon not saved", str(exc))
                return
            self.notify("success", f"{p['name']}: icon and category saved")

    # ------------------------------------------------------------------ order: cart
    def add_to_cart(self, part_id: int, qty: int) -> None:
        p = self.core.inventory.get(part_id)
        if not p or not p["part_code"] or p["status"] != "Active":
            self.notify("warning", "This part cannot be delivered by the robot")
            return
        if part_id not in self.cart and len(self.cart) >= self.core.max_lines:
            self.notify("warning", f"At most {self.core.max_lines} different parts per order (PLC job size)")
            return
        new = min(int(p["quantity"]), self.cart.get(part_id, 0) + max(1, int(qty)))
        if new <= self.cart.get(part_id, 0):
            self.notify("warning", f"Only {p['quantity']} × {p['name']} in stock")
            return
        self.cart[part_id] = new
        self.refresh_cart()
        self.refresh_parts()

    def set_qty(self, part_id: int, qty: int) -> None:
        if part_id in self.cart:
            self.cart[part_id] = max(1, int(qty))
            self.refresh_cart(rebuild=False)

    def remove(self, part_id: int) -> None:
        self.cart.pop(part_id, None)
        self.refresh_cart()
        self.refresh_parts()

    def clear_cart(self) -> None:
        if self.cart:
            self.cart.clear()
            self.tab.order.cart.notes.clear()
            self.refresh_cart()
            self.refresh_parts()

    def set_dest(self, name: str) -> None:
        self.dest = name
        self.refresh_cart(rebuild=False)

    def stations(self) -> list[StationChoice]:
        out = []
        for name, zone in self.core.destinations.items():
            z = self.site.zones.get(zone) if self.site is not None else None
            out.append(StationChoice(name, z.color if z else "grey"))
        return out

    def _cart_lines(self) -> list[tuple[PartInfo, int]]:
        lines = []
        for pid, qty in list(self.cart.items()):
            p = self.core.inventory.get(pid)
            if p is None or p["status"] != "Active":
                del self.cart[pid]
                continue
            info = self._info(p)
            if qty > info.on_hand:                  # stock changed under the cart (another order, a count)
                qty = self.cart[pid] = info.on_hand
                if qty <= 0:
                    del self.cart[pid]
                    continue
            lines.append((info, qty))
        return lines

    def refresh_cart(self, rebuild: bool = True) -> None:
        cart = self.tab.order.cart
        usual = self._pref(PREF_DEST) or None
        cart.set_destinations(self.stations(), self.dest, usual)
        lines = self._cart_lines()
        ahead = len(self.core.orders.list(status=["Pending", "Approved", "Queued", "Loading", "InTransit"]))
        eta = (f"{ahead} order{'s' if ahead != 1 else ''} ahead of this one - see Home for the wait"
               if ahead else "The robot is free - it starts as soon as the order is sent") if lines else ""
        if rebuild:
            cart.set_lines(lines, self.core.max_lines, self.core.max_units, self.dest, eta)
        else:                                      # keep the steppers (no flicker while clicking +/-)
            units = sum(q for _p, q in lines)
            over = units > self.core.max_units or len(lines) > self.core.max_lines
            cart.limit_text.setText(f"{len(lines)} / {self.core.max_lines} lines  ·  {units} / "
                                    f"{self.core.max_units} parts per trip"
                                    + ("  ·  too many parts for one trip" if units > self.core.max_units else ""))
            cart.limit_text.setStyleSheet(f"color: {P.warn};" if over else "")
            cart.limit_bar.set(units / self.core.max_units if self.core.max_units else 0,
                               P.warn if units > self.core.max_units else P.steel_light)
            cart.send_btn.setText(f"  Send order to {self.dest}" if lines and self.dest else "  Send order")
            cart.send_btn.setEnabled(bool(lines) and bool(self.dest) and not over)

    def send(self) -> None:
        if self._busy:
            return
        cart = self.tab.order.cart
        lines = self._cart_lines()
        if not lines or not self.dest:
            return
        who = cart.requester.text().strip()
        if not who:
            self.notify("warning", "Enter who is ordering")
            cart.requester.setFocus()
            return
        text = "<br>".join(f"{q} × {p.name} <span style='color:{P.text_3}'>({p.part_number})</span>" for p, q in lines)
        if not confirm(self.tab, "Send order", f"Deliver to <b>{self.dest}</b>:<br><br>{text}<br><br>Stock is "
                       "reserved now; the KUKA picks the parts when the robot is at the drop-off.", danger=False):
            return
        try:
            order = self.core.create_order(who, self.dest, [{"part_id": p.part_id, "quantity": q} for p, q in lines],
                                           cart.notes.text(), cart.priority.index(), actor=who, source="gui")
        except ValidationError as exc:
            error(self.tab, "Order not accepted", str(exc))
            return
        self._set_pref(PREF_REQUESTER, who)
        self._set_pref(PREF_DEST, self.dest)
        self.cart.clear()
        cart.notes.clear()
        cart.priority.set_index(0)
        self.refresh()
        self.notify("success", f"Order #{order['id']} sent to {self.dest} ({OrderStatus(order['status']).label})")

    def reorder(self, order_id: int) -> None:
        o = self.core.orders.get(order_id)
        if not o:
            return
        skipped = []
        for ln in o["lines"]:
            p = self.core.inventory.get(ln["part_id"]) if ln.get("part_id") else None
            if not p or p["status"] != "Active" or not p["part_code"] or p["quantity"] <= 0:
                skipped.append(ln["part_name"])
                continue
            if ln["part_id"] not in self.cart and len(self.cart) >= self.core.max_lines:
                skipped.append(ln["part_name"])
                continue
            want = self.cart.get(p["id"], 0) + int(ln["qty_ordered"])
            if want > p["quantity"]:
                skipped.append(f"{ln['part_name']} (only {p['quantity']} in stock)")
            self.cart[p["id"]] = min(want, int(p["quantity"]))
        if o["destination"] in self.core.destinations:
            self.dest = o["destination"]
        self.tab.show_view(0)
        self.refresh()
        msg = f"Order #{order_id} copied to the cart for {self.dest}"
        self.notify("warning" if skipped else "info", msg + (" - not all: " + ", ".join(skipped) if skipped else ""))

    def refresh_recent(self) -> None:
        rows = []
        for o in self.core.orders.list(limit=5):
            full = self.core.orders.get(o["id"]) or {"lines": []}
            zone = self.site.zones.get(self.core.destinations.get(o["destination"], "")) if self.site else None
            rows.append((o["id"], o["destination"], zone.color if zone else "grey",
                         parts_summary(full["lines"], 2), _when(o["created_at"])))
        self.tab.order.recent.set_orders(rows)

    # ------------------------------------------------------------------ receive
    def deliveries(self) -> list[Delivery]:
        job = (self.core.job_status() or {})
        here_job = job.get("job_id") if job.get("step") == "AWAIT_RECEIPT" else None
        out = []
        for o in self.core.orders.list(status=["Delivered", "InTransit"], limit=50):
            full = self.core.orders.get(o["id"]) or {"lines": []}
            zone = self.site.zones.get(self.core.destinations.get(o["destination"], "")) if self.site else None
            waiting = o["status"] == "Delivered"
            here = waiting and here_job is not None and o["job_id"] == here_job
            status = "Robot here" if here else "Waiting" if waiting else "On the way"
            out.append(Delivery(o["id"], o["destination"], zone.color if zone else "grey", status,
                                parts_summary(full["lines"]), waiting, here))
        out.sort(key=lambda d: (not d.here, not d.waiting, d.order_id))
        return out

    def _select_delivery(self, order_id: int) -> None:
        self.rx_selected = order_id
        self.refresh_receive(force=True)

    def refresh_receive(self, force: bool = False) -> None:
        r = self.tab.receive
        items = self.deliveries()
        waiting = [d for d in items if d.waiting]
        if self.rx_selected not in {d.order_id for d in waiting}:
            self.rx_selected = waiting[0].order_id if waiting else None
        r.set_deliveries(items, self.rx_selected)
        if self.rx_selected is None:
            r.show_order(False)
            return
        if r.order_id == self.rx_selected and not force:
            d = next(d for d in waiting if d.order_id == self.rx_selected)
            self._banner(d)                         # keep what the worker already entered
            return
        o = self.core.orders.get(self.rx_selected)
        if not o:
            return
        lines = []
        for ln in o["lines"]:
            p = self.core.inventory.get(ln["part_id"]) if ln.get("part_id") else None
            info = self._info(p) if p else PartInfo(0, ln["part_number"], ln["part_name"], "", 0, False)
            info.name, info.part_number = ln["part_name"], ln["part_number"]
            loaded = int(ln["qty_ordered"]) - int(ln["qty_not_loaded"] or 0)
            lines.append(ReceiveLine(ln["id"], info, loaded, loaded))
        d = next(d for d in waiting if d.order_id == self.rx_selected)
        r.set_order(o["id"], f"Receive order #{o['id']}", "", "", "", lines, d.here)
        self._banner(d)

    def _banner(self, d: Delivery) -> None:
        r = self.tab.receive
        o = self.core.orders.get(d.order_id) or {}
        if d.here:
            r.b_title.setText(f"Robot is at {d.station}")
            r.b_text.setText("Check every part, set Damaged and Missing, then press Part Received - the robot "
                             "leaves as soon as you confirm.")
        else:
            r.b_title.setText(f"Order #{d.order_id} delivered to {d.station}")
            r.b_text.setText("Waiting for the receipt. Check every part and press Part Received.")
        r.b_wait.setText(_clock(_age_s(o.get("delivered_at"))) if o.get("delivered_at") else "")
        sent = self._busy
        r.received.setEnabled(not sent)
        r.received.setText("  Sending…" if sent else "  Part Received")

    def part_received(self) -> None:
        r = self.tab.receive
        oid = r.order_id
        if oid is None or self._busy:
            return
        report = r.report()
        dmg = sum(x["damaged"] for x in report)
        mis = sum(x["missing"] for x in report)
        if (dmg or mis) and not confirm(
                self.tab, "Part Received",
                f"Order #{oid}: {dmg} damaged (back to the return bin) and {mis} missing (discrepancy). "
                "Confirm the receipt?", danger=False):
            return
        notes = r.notes.text()
        self._busy = True
        r.received.setEnabled(False)
        r.received.setText("  Sending…")

        def done(_res) -> None:
            self._busy = False
            self.rx_selected = None
            r.order_id = None
            self.refresh()

        def fail(msg: str) -> None:
            self._busy = False
            self.refresh_receive()
            error(self.tab, "Receipt not confirmed", msg)

        run_in_background(lambda: self.core.receive_order(oid, report, notes, self.ctx.operator, "gui"), done, fail)

    # ------------------------------------------------------------------ history
    def _on_hist_filter(self, text: str, idx: int) -> None:
        self.hist_search, self.hist_filter = text, idx
        self.refresh_history()

    def refresh_history(self) -> None:
        h = self.tab.history
        rows = self.core.orders.list(status=HISTORY_STATUS[self.hist_filter], search=self.hist_search, limit=300)
        if self.hist_filter == 4:
            ids = {d["order_id"] for d in self.core.orders.discrepancies()}
            rows = [o for o in rows if o["id"] in ids]
        h.set_rows([(o["id"], _when(o["created_at"]), o["destination"],
                     f"{o['line_count']} line{'s' if o['line_count'] != 1 else ''} · {o['unit_count']} parts",
                     OrderStatus(o["status"]).label, o.get("result") or "") for o in rows], self.hist_selected)
        if self.hist_selected is not None:
            self._select_history(self.hist_selected)

    def _select_history(self, order_id: int) -> None:
        self.hist_selected = order_id
        o = self.core.orders.get(order_id)
        h = self.tab.history
        if not o:
            h.show_detail(False)
            return
        st = OrderStatus(o["status"])
        prio = ["normal", "high", "urgent"][o["priority"]] if 0 <= o["priority"] <= 2 else o["priority"]
        times = " → ".join(f"{k[:-3].replace('_', ' ')} {_hhmm(o[k])}" for k in
                           ("created_at", "queued_at", "loading_at", "in_transit_at", "delivered_at", "closed_at",
                            "cancelled_at") if o.get(k))
        meta = f"{st.label} · by {o['requester']} · priority {prio} · job {o['job_id'] or '-'}\n{times}"
        if o.get("notes"):
            meta += f"\nNote: {o['notes']}"
        if o.get("last_error"):
            meta += f"\nLast error: {o['last_error']}"
        o["_meta"] = meta
        disc = [f"{d['kind']}: {d['quantity']} × {d['part_name']}" + (" (resolved)" if d["resolved"] else "")
                + (f" - {d['notes']}" if d.get("notes") else "")
                for d in self.core.orders.discrepancies() if d["order_id"] == order_id]
        timeline = []
        for e in reversed(self.core.recent_job_events(100, order_id)):
            data = json.loads(e.get("data") or "{}")
            if e["kind"] == "step":
                what = STEP_WORDS.get(str(data.get("to")), str(data.get("to", "")).replace("_", " ").lower())
            else:
                what = EVENT_TEXT.get(e["kind"], e["kind"].replace("_", " "))
                if e["kind"] in ("route", "rerouting", "direction_blocked") and data.get("direction"):
                    extra = route_steps(str(data["direction"]))
                else:
                    extra = data.get("text") or data.get("outcome") or data.get("zone") or ""
                if extra:
                    what += f" - {extra}"
            if timeline and timeline[-1][1].split("  ×")[0] == what:          # "Part reached the bin  ×7"
                n = int(timeline[-1][1].split("  ×")[1]) + 1 if "  ×" in timeline[-1][1] else 2
                timeline[-1] = (timeline[-1][0], f"{what}  ×{n}")
                continue
            timeline.append((e["ts"][11:19], what))
        h.set_detail(o, disc, timeline, st is OrderStatus.PENDING,
                     st in (OrderStatus.PENDING, OrderStatus.APPROVED, OrderStatus.QUEUED, OrderStatus.LOADING))

    def approve(self, order_id: int) -> None:
        try:
            self.core.approve_order(order_id, self.ctx.operator)
        except ValidationError as exc:
            error(self.tab, "Approve", str(exc))

    def cancel(self, order_id: int) -> None:
        if not confirm(self.tab, "Cancel order", f"Cancel order #{order_id}? Reserved stock goes back on the shelf."):
            return

        def fail(msg: str) -> None:
            error(self.tab, "Cancel", msg)

        run_in_background(lambda: self.core.cancel_order(order_id, "cancelled at the station", self.ctx.operator),
                          lambda _r: self.notify("info", f"Order #{order_id} cancelled"), fail)
