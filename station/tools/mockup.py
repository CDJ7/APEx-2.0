"""Render the restyled station HMI design mock-up (all three tabs) with sample data.

    QT_QPA_PLATFORM=offscreen python3 station/tools/mockup.py [out_dir]

Writes ``hmi_<tab>_<w>x<h>.png`` for 1920x1080 and 1366x768. The widgets are the real new HMI components;
only the data is canned (no simulator / database needed). Used for design checkpoints.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QStackedWidget, QVBoxLayout, QWidget  # noqa: E402


def build(app: QApplication):
    from apex_station.ui.hmi.home import HomeTab, QueueItem
    from apex_station.ui.hmi.order_receive import Delivery, OrderReceiveTab, PartInfo, ReceiveLine, StationChoice
    from apex_station.ui.hmi.testing import TestingTab
    from apex_station.ui.hmi.topbar import TabStrip, TopBar

    win = QWidget()
    win.setObjectName("Root")
    lay = QVBoxLayout(win)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    top = TopBar()
    tabs = TabStrip([("Home", "home"), ("Order / Receive", "cart"), ("Testing", "flask")])
    stack = QStackedWidget()
    lay.addWidget(top)
    lay.addWidget(tabs)
    lay.addWidget(stack, 1)
    tabs.changed.connect(stack.setCurrentIndex)
    top.robot.set("ok", "Driving · 78 %")
    top.plc.set("ok", "Connected")
    top.kuka.set("ok", "Ready")
    top.network.set("ok", "12 ms")
    top.alarms.set_count(0)
    top.user.set_user("Operator", False)
    top.tick(1796215928)
    tabs.set_badge(1, 1)

    # ---------------- Home
    home = HomeTab()
    m = home.map
    route = [(17.30, 2.26), (13.34, 2.26), (9.00, 2.26), (9.00, 5.50), (13.34, 5.50), (13.34, 5.95)]
    m.set_robot(11.2, 2.26, 3.1416)
    m.set_path([(11.2, 2.26)] + route[2:])
    m.set_blocked({"top_e": "static object"} if "top_e" in m.site.edges else {})
    m.set_obstacles([{"x": 15.4, "y": 5.5, "kind": "static", "size": (0.35, 0.7)},
                     {"x": 7.4, "y": 6.6, "kind": "person"}])
    m.show_reroute("Top path blocked by a static object - rerouting via the bottom path to Station 2",
                   (15.4, 5.5), "14:32:08")
    home.status.set_robot("Driving to Station 2", "Via bottom path · 6.4 m left", "In transit", 78, False, 0.24,
                          "#1042")
    home.status.set_link("robot", "ok", "Simulation · 10 Hz")
    home.status.set_link("plc", "ok", "Mock PLC · cell idle")
    home.status.set_link("kuka", "ok", "Ready · program 3")
    home.status.set_counts(7, 2, 0)
    home.queue.set_queue([
        QueueItem(1042, "Station 2", "red", [(4, "M5 bolt"), (2, "Bearing 608"), (1, "Relay 24 V")], "In transit",
                  45, 0.62, "Rerouted via bottom path · 3 parts on board"),
        QueueItem(1043, "Station 1", "blue", [(10, "M3 nut"), (2, "Fuse 5 A")], "Queued", 290),
        QueueItem(1044, "Station 3", "magenta", [(1, "Proximity sensor")], "Queued", 530),
        QueueItem(1045, "Station 2", "red", [(6, "Washer M5"), (2, "Spring")], "Pending", 760),
    ], "Wait ≈ path left ÷ 0.24 m/s + 25 s per part loaded + 15 s at each station · refines from history")
    home.action.show_action("Order #1041 at Station 1 needs receiving",
                            "The robot left after 15 s (auto receipt). Check the parts and confirm.",
                            [("Receive", lambda: None, "primary")])
    stack.addWidget(home)

    # ---------------- Order / Receive
    orr = OrderReceiveTab()
    parts = [PartInfo(1, "BLT-M5-20", "M5 × 20 bolt", "A1", 240, False, "bolt", "Fasteners"),
             PartInfo(2, "NUT-M3", "M3 hex nut", "A2", 500, False, "nut", "Fasteners"),
             PartInfo(3, "WSH-M5", "M5 washer", "A3", 12, True, "washer", "Fasteners"),
             PartInfo(4, "BRG-608", "Bearing 608-2RS", "B1", 36, False, "bearing", "Motion"),
             PartInfo(5, "SPR-C12", "Compression spring", "B2", 0, False, "spring", "Motion"),
             PartInfo(6, "GEA-20T", "Spur gear 20 T", "B3", 18, False, "gear", "Motion"),
             PartInfo(7, "FUS-5A", "Fuse 5 A", "C1", 80, False, "fuse", "Electrical"),
             PartInfo(8, "REL-24V", "Relay 24 V", "C2", 9, True, "relay", "Electrical"),
             PartInfo(9, "SEN-PRX", "Proximity sensor", "C3", 14, False, "sensor", "Electrical"),
             PartInfo(10, "CBL-M8", "M8 sensor cable", "C4", 22, False, "cable", "Electrical"),
             PartInfo(11, "PCB-IO8", "I/O board", "D1", 6, False, "electronics", "Electrical"),
             PartInfo(12, "PAD-RBR", "Rubber pad", "D2", 64, False, "pad", "Other")]
    cart = {1: 4, 4: 2, 8: 1}
    orr.order.parts.set_categories(["Fasteners", "Motion", "Electrical", "Other"])
    orr.order.parts.set_parts(parts, cart)
    stations = [StationChoice("Station 1", "blue"), StationChoice("Station 2", "red"),
                StationChoice("Station 3", "magenta")]
    orr.order.cart.set_destinations(stations, "Station 2", "Station 2")
    byid = {p.part_id: p for p in parts}
    orr.order.cart.set_lines([(byid[k], v) for k, v in cart.items()], 10, 20, "Station 2")
    orr.order.recent.set_orders([(1038, "Station 2", "red", "4× M5 bolt · 2× Bearing", "today 11:02"),
                                 (1031, "Station 2", "red", "1× I/O board", "yesterday"),
                                 (1024, "Station 2", "red", "10× M3 nut · 2× Fuse", "Mon")])
    orr.nav.set_count(1, 1)
    orr.receive.set_deliveries([Delivery(1041, "Station 1", "blue", "Robot here", "10× M3 nut · 2× Fuse 5 A · 1× Relay",
                                         True, True),
                                Delivery(1042, "Station 2", "red", "On the way", "4× M5 bolt · 2× Bearing · 1× Relay",
                                         False)], 1041)
    orr.receive.set_order(1041, "Receive order #1041", "Robot is at Station 1",
                          "Check every part, set Damaged and Missing, then press Part Received - the robot leaves as "
                          "soon as you confirm.", "0:42",
                          [ReceiveLine(1, byid[2], 10, 9, 1, 0), ReceiveLine(2, byid[7], 2, 2, 0, 0),
                           ReceiveLine(3, byid[8], 1, 0, 0, 1)])
    stack.addWidget(orr)

    # ---------------- Testing
    tst = TestingTab()
    tm = tst.nav2.map
    tm.set_robot(14.6, 5.5, 0.0)
    tm.set_path([(14.6, 5.5), (17.3, 5.5), (17.3, 4.0)])
    tm.set_obstacles([{"x": 11.4, "y": 5.5, "kind": "static", "size": (0.35, 0.7), "label": "Test box · top path"}])
    tst.logs.log.setPlainText("\n".join([
        "14:31:52.104  JOB   #1042 LOADING → TRANSIT (3 / 3 loaded)",
        "14:31:52.380  NAV   goal station_2 via [drop_W, BR, BL, TL, top_M]",
        "14:32:07.912  NAV   edge top_e blocked (static object, 0.42 m ahead)",
        "14:32:08.015  ROUTE replan: bottom path → station_2 (+3.1 m)",
        "14:32:08.120  NAV   goal accepted",
        "14:32:31.660  CELL  PLC heartbeat ok (mock)",
    ]))
    tst.logs.tele.setPlainText("robot.x        11.204 m\nrobot.y         2.261 m\nrobot.yaw     180.0 °\n"
                               "robot.v         0.241 m/s\nrobot.battery  78.4 %\nrobot.docked   false\n"
                               "job.step       TRANSIT\njob.id         1042\ncell.mode      AUTO\n"
                               "cell.safety_ok true   (read-only)\narm.ready      true\narm.program    3")
    stack.addWidget(tst)
    return win, tabs, stack, orr, tst


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "docs" / "img" / "hmi_mockup"
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv)
    from apex_station.ui.hmi.tokens import apply_theme
    apply_theme(app)
    win, tabs, stack, orr, tst = build(app)
    shots = [("home", 0, None), ("order", 1, (orr, 0)), ("receive", 1, (orr, 1)), ("testing", 2, (tst, 0)),
             ("scenarios", 2, (tst, 1)), ("mockcell", 2, (tst, 2))]
    sizes = [(1920, 1080), (1366, 768)]
    jobs = [(s, size) for size in sizes for s in shots]

    def step() -> None:
        if not jobs:
            app.quit()
            return
        (name, tab, sub), (w, h) = jobs.pop(0)
        win.resize(w, h)
        tabs.buttons[tab].setChecked(True)
        stack.setCurrentIndex(tab)
        if sub:
            sub[0].show_view(sub[1])
        QTimer.singleShot(60, lambda: win.resize(w, h))          # second pass after compact mode settles
        QTimer.singleShot(300, lambda: (win.grab().save(str(out / f"hmi_{name}_{w}x{h}.png")), step()))

    win.show()
    QTimer.singleShot(300, step)
    app.exec()
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
