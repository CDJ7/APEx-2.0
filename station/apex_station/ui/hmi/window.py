"""The restyled station window: fixed top bar, three tabs (Home · Order / Receive · Testing).

Home and Order / Receive (Order · Receive · History) are the new views; Inventory and Quarantine stay the
existing pages as sub-views of Order / Receive. Until its new views are built, Testing hosts the existing
pages (robot & cell, sensors, drive & map, logs) - nothing the old window could do is lost.

The user chip switches admin mode (PIN ``hmi.admin_pin`` in station.yaml): part icons now, station editing later.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMainWindow, QMenu, QStackedWidget, QVBoxLayout, QWidget

from apex_station import __version__
from apex_station.ui.bridge import run_in_background
from apex_station.ui.hmi.admin import DEFAULT_PIN, AdminSession
from apex_station.ui.hmi.home import HomeTab
from apex_station.ui.hmi.home_controller import HomeController
from apex_station.ui.hmi.live_model import Alarm, robot_text
from apex_station.ui.hmi.order_controller import OrderController
from apex_station.ui.hmi.order_receive import OrderReceiveTab, SubNav
from apex_station.ui.hmi.tokens import P
from apex_station.ui.hmi.toast import ToastStack
from apex_station.ui.hmi.topbar import TabStrip, TopBar
from apex_station.ui.pages.base import AppContext, Page
from apex_station.ui.widgets import error

TABS = [("Home", "home"), ("Order / Receive", "cart"), ("Testing", "flask")]


class PagesTab(QWidget):
    """A tab made of existing pages, switched by a sub-navigation row."""

    def __init__(self, entries: list[tuple[str, Page]], parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 0)
        lay.setSpacing(4)
        self.names = [n for n, _ in entries]
        self.pages = [p for _, p in entries]
        self.nav = SubNav(self.names)
        lay.addWidget(self.nav)
        self.stack = QStackedWidget()
        for p in self.pages:
            p.root.setContentsMargins(0, 8, 0, 14)
            self.stack.addWidget(p)
        lay.addWidget(self.stack, 1)
        self.nav.changed.connect(self.show_view)

    def show_view(self, i: int) -> None:
        self.nav.buttons[i].setChecked(True)
        self.stack.setCurrentIndex(i)
        self.pages[i].on_show()

    def show_named(self, name: str) -> None:
        self.show_view(self.names.index(name))

    def on_show(self) -> None:
        self.pages[self.stack.currentIndex()].on_show()


class HmiWindow(QMainWindow):
    def __init__(self, ctx_factory: Callable[[Any], AppContext]):
        super().__init__()
        self.setWindowTitle("APEx 2.0 - Station HMI")
        self.resize(1600, 960)
        self.setMinimumSize(1280, 720)
        self.toasts = ToastStack(self)
        self.ctx: AppContext = ctx_factory(self.toasts)
        core = self.ctx.core
        self._alarms: list[Alarm] = []

        root = QWidget()
        root.setObjectName("Root")
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.setCentralWidget(root)
        self.top = TopBar()
        self.top.mode.set_mode(core.simulation)
        self.tabs = TabStrip(TABS)
        self.stack = QStackedWidget()
        lay.addWidget(self.top)
        lay.addWidget(self.tabs)
        lay.addWidget(self.stack, 1)

        # ---- Home (new, live)
        self.home = HomeTab()
        self.home.edit_btn.setEnabled(False)
        self.home.edit_btn.setToolTip("Station editing (admin) - coming with the Testing / station-editing step")
        self.stack.addWidget(self.home)

        # ---- existing pages, grouped
        from apex_station.ui.pages.drive import DrivePage
        from apex_station.ui.pages.inventory import InventoryPage
        from apex_station.ui.pages.logs import LogsPage
        from apex_station.ui.pages.quarantine import QuarantinePage
        from apex_station.ui.pages.robot import RobotCellPage
        from apex_station.ui.pages.sensors import SensorsPage
        self.admin = AdminSession(str(self.ctx.cfg.get("hmi.admin_pin", DEFAULT_PIN)), self)
        self.order_tab = OrderReceiveTab(InventoryPage(self.ctx), QuarantinePage(self.ctx))
        self.test_tab = PagesTab([("Robot & cell", RobotCellPage(self.ctx, self.open_receive)),
                                  ("Sensors", SensorsPage(self.ctx)), ("Drive & Map", DrivePage(self.ctx)),
                                  ("Logs", LogsPage(self.ctx))])
        self.stack.addWidget(self.order_tab)
        self.stack.addWidget(self.test_tab)

        self.home_ctl = HomeController(self.ctx, self.home, self.open_receive, self._notify, self._set_alarms)
        self.order_ctl = OrderController(self.ctx, self.order_tab, self.home.map.site, self.admin, self._notify)
        self.tabs.changed.connect(self.show_tab)
        self.top.stop_pressed.connect(self._stop)
        self.top.alarms_clicked.connect(self._show_alarms)
        self.top.user_clicked.connect(lambda: self.admin.toggle(self))
        self.admin.changed.connect(self._admin_changed)
        self.ctx.bridge.notify.connect(self._notify)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)
        self._tick()

    # ------------------------------------------------------------------ navigation
    def show_tab(self, i: int) -> None:
        self.tabs.buttons[i].setChecked(True)
        self.stack.setCurrentIndex(i)
        w = self.stack.widget(i)
        if hasattr(w, "on_show"):
            w.on_show()

    def open_receive(self) -> None:
        self.show_tab(1)
        self.order_tab.show_view(1)

    def _admin_changed(self, on: bool) -> None:
        self.top.user.set_user("Operator", on)
        self.toasts.show("info", "Admin mode on - part icons can be changed (pencil on a part card); press the "
                         "user chip again to leave" if on else "Admin mode off")

    # ------------------------------------------------------------------ top bar
    def _tick(self) -> None:
        self.top.tick()
        st = self.ctx.core.status()
        stale = self.home_ctl._st_t > 0 and time.monotonic() - self.home_ctl._st_t > 3.0
        job, robot, cell, arm = (st.get(k, {}) or {} for k in ("job", "robot", "cell", "arm"))
        if not st.get("connected") or stale:
            self.top.robot.set("alarm", "No status", "No status from the orchestrator - is apex.launch.py running?")
        else:
            head, badge, key = robot_text(st)
            state = {"alarm": "alarm", "warn": "warn", "offline": "ok"}.get(key, "ok")
            bat = robot.get("battery")
            self.top.robot.set(state, f"{badge} · {bat:.0f} %" if isinstance(bat, (int, float)) else badge, head)
        self.top.plc.set("ok" if cell.get("connected") else "alarm",
                         ("Mock · " if cell.get("safety_simulated") else "") + (cell.get("mode_name") or "-")
                         if cell.get("connected") else "Offline", f"backend {cell.get('backend') or '-'} (read-only)")
        self.top.kuka.set("alarm" if arm.get("fault") else "ok" if arm.get("ready") else "warn",
                          "Fault" if arm.get("fault") else "Busy" if arm.get("busy") else
                          "Ready" if arm.get("ready") else "Not ready")
        if self.ctx.core.simulation:
            self.top.network.set("ok", "Local", "Built-in simulation in this process")
        else:
            self.top.network.set("alarm" if stale else "ok", "No status" if stale else "Live",
                                 "ROS 2 link to the orchestrator")
        rest = self.ctx.rest
        if rest is not None and not rest.running:
            self.top.network.set("warn", "REST down", f"REST API not running on port {rest.port}")
        delivered = self.ctx.core.orders.counts().get("Delivered", 0)
        self.tabs.set_badge(1, delivered)

    def _set_alarms(self, al: list[Alarm]) -> None:
        self._alarms = al
        worst = "alarm" if any(a.severity == "alarm" for a in al) else "warn"
        self.top.alarms.set_count(len(al), worst)

    def _show_alarms(self) -> None:
        menu = QMenu(self.top.alarms)
        menu.setStyleSheet(f"QMenu {{ background: {P.raised}; border: 1px solid {P.border_strong}; padding: 6px; }}"
                           f"QMenu::item {{ padding: 6px 12px; color: {P.text}; }}"
                           f"QMenu::item:disabled {{ color: {P.text_2}; }}")
        if not self._alarms:
            menu.addAction("No active alarms").setEnabled(False)
        for a in self._alarms:
            menu.addAction(f"{'●' if a.severity == 'alarm' else '▲'}  {a.source}: {a.text}").triggered.connect(
                lambda _c=False: self.show_tab(0))
        menu.exec(self.top.alarms.mapToGlobal(self.top.alarms.rect().bottomLeft()))

    def _notify(self, level: str, text: str) -> None:
        self.toasts.show(level, text)

    def _stop(self) -> None:
        drive = next((p for p in self.test_tab.pages if hasattr(p, "stop_now")), None)
        if drive is not None:
            drive.stop_now()
        elif self.ctx.sensors is not None:
            self.ctx.sensors.stop_drive()
        run_in_background(lambda: self.ctx.core.operator_command("stop", self.ctx.operator),
                          lambda _r: self.toasts.show("error", "STOP sent - job halted"),
                          lambda msg: error(self, "STOP NOT CONFIRMED", msg + "\n\nUse the hardware E-stop if "
                                            "anyone is at risk."))


__all__ = ["HmiWindow", "PagesTab", "__version__"]
