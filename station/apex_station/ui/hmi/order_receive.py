"""Order / Receive tab: fast ordering (parts grid + cart), Part Received, history, inventory, quarantine.

Sub-views (left to right in the sub-navigation): **Order**, **Receive** (count of robots waiting),
**History**, **Inventory** and **Quarantine** (the last two keep the existing pages' features).
The order and receipt rules stay in ``StationCore``; these widgets collect input and show results.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QStackedWidget,
    QVBoxLayout, QWidget,
)

from apex_station.ui.hmi import icons
from apex_station.ui.hmi.components import (
    Badge, Card, MiniBar, Panel, Segmented, Stepper, Swatch, button, divider, hbox, icon_label, label,
    side_column, vbox,
)
from apex_station.ui.hmi.tokens import P, ZONE, rgba, ui_font

SUB_VIEWS = ["Order", "Receive", "History", "Inventory", "Quarantine"]


@dataclass
class PartInfo:
    """What the parts grid needs about a part (from ``InventoryService``)."""

    part_id: int
    part_number: str
    name: str
    slot: str
    on_hand: int                  # available = quantity (reserved stock is already taken off)
    low: bool
    icon: str = "box"             # PART_ICONS key
    category: str = "Other"


@dataclass
class StationChoice:
    name: str                     # display name (station.yaml destinations)
    color: str                    # zones.yaml colour key


class SubNav(QFrame):
    """Sub-navigation inside a tab (pill buttons with optional counts)."""

    changed = Signal(int)

    def __init__(self, names: list[str], parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[QPushButton] = []
        for i, n in enumerate(names):
            b = button(n.replace("&", "&&"), "sub", checkable=True)     # '&' is a Qt mnemonic
            self.group.addButton(b, i)
            self.buttons.append(b)
            lay.addWidget(b)
        lay.addStretch(1)
        self.buttons[0].setChecked(True)
        self.group.idClicked.connect(self.changed.emit)
        self._names = names

    def set_count(self, i: int, n: int) -> None:
        name = self._names[i].replace("&", "&&")
        self.buttons[i].setText(f"{name}  {n}" if n else name)


class PartCard(Card):
    """Grid tile: icon, name, number + slot, stock bar, quantity stepper and Add."""

    add = Signal(int, int)                       # part_id, qty

    def __init__(self, part: PartInfo, in_cart: int = 0):
        super().__init__(12)
        self.part = part
        self.setMinimumWidth(220)
        top = QHBoxLayout()
        top.setSpacing(10)
        tile = QLabel()
        tile.setFixedSize(40, 40)
        tile.setAlignment(Qt.AlignCenter)
        tile.setPixmap(icons.pixmap(part.icon, P.steel_light if part.on_hand else P.text_3, 24))
        tile.setStyleSheet(f"background: {P.raised_2}; border: 1px solid {P.border}; border-radius: 8px;")
        top.addWidget(tile)
        col = QVBoxLayout()
        col.setSpacing(1)
        name = QLabel(part.name)
        name.setFont(ui_font(10.5, QFont.DemiBold))
        col.addWidget(name)
        col.addWidget(label(f"{part.part_number} · slot {part.slot}", "Faint"))
        top.addLayout(col, 1)
        self.body.addLayout(top)
        stock = QHBoxLayout()
        stock.setSpacing(8)
        if part.on_hand == 0:
            col_s, txt = P.alarm, "Out of stock"
        elif part.low:
            col_s, txt = P.warn, f"{part.on_hand} left · low"
        else:
            col_s, txt = P.steel_light, f"{part.on_hand} in stock"
        bar = MiniBar(min(1.0, part.on_hand / 100.0) if part.on_hand else 0.0, col_s, 4)
        stock.addWidget(bar, 1)
        st = label(txt, "Faint")
        st.setStyleSheet(f"color: {col_s if part.on_hand == 0 or part.low else P.text_3};")
        stock.addWidget(st)
        self.body.addLayout(stock)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.qty = Stepper(1, 1, max(1, part.on_hand - in_cart))
        row.addWidget(self.qty)
        row.addStretch(1)
        if in_cart:
            row.addWidget(label(f"{in_cart} in order", "Faint"))
        self.add_btn = button("Add", "primary", lambda: self.add.emit(part.part_id, self.qty.value()), "plus")
        self.add_btn.setEnabled(part.on_hand - in_cart > 0)
        row.addWidget(self.add_btn)
        self.body.addLayout(row)
        self.set_selected(bool(in_cart))
        if part.on_hand == 0:
            self.setEnabled(False)


class PartsPanel(Panel):
    """Search + category chips + responsive grid of PartCards."""

    add = Signal(int, int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Parts", "box", parent=parent)
        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText("Search name, part number or slot…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", P.text_3, 16), QLineEdit.LeadingPosition)
        self.search.setStyleSheet("padding-left: 6px;")
        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        self.body.addLayout(hbox(self.search, spacing=8))
        self.body.addLayout(self.chips)
        self.grid = QGridLayout()
        self.grid.setSpacing(10)
        holder = QWidget()
        outer = QVBoxLayout(holder)
        outer.setContentsMargins(0, 0, 4, 0)
        outer.addLayout(self.grid)
        outer.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(holder)
        self.body.addWidget(scroll, 1)
        self._parts: list[PartInfo] = []
        self._cart: dict[int, int] = {}

    def set_categories(self, names: list[str]) -> None:
        group = QButtonGroup(self)
        for i, n in enumerate(["All"] + names):
            b = button(n, "chip", checkable=True)
            b.setChecked(i == 0)
            group.addButton(b)
            self.chips.addWidget(b)
        self.chips.addStretch(1)

    def set_parts(self, parts: list[PartInfo], cart: dict[int, int]) -> None:
        self._parts, self._cart = parts, cart
        self._layout()

    def _layout(self) -> None:
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        cols = max(2, min(4, (self.width() - 40) // 250))
        for i, p in enumerate(self._parts):
            card = PartCard(p, self._cart.get(p.part_id, 0))
            card.add.connect(self.add.emit)
            self.grid.addWidget(card, i // cols, i % cols)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        cols = max(2, min(4, (self.width() - 40) // 250))
        if cols != getattr(self, "_cols", None):
            self._cols = cols
            self._layout()


class CartPanel(Panel):
    """Destination (defaults to the user's usual station), lines with steppers, limits, priority, send."""

    send = Signal()

    def __init__(self, parent: QWidget | None = None):
        self.clear_btn = button("Clear", "ghost", None, "trash")
        super().__init__("Order", "cart", [self.clear_btn], parent=parent)
        self.body.addWidget(label("DELIVER TO", "Caption"))
        self.dest_row = QHBoxLayout()
        self.dest_row.setSpacing(6)
        self.body.addLayout(self.dest_row)
        self.usual = label("", "Faint")
        self.body.addWidget(self.usual)
        self.body.addWidget(divider())
        self.lines = QVBoxLayout()
        self.lines.setSpacing(6)
        self.body.addLayout(self.lines)
        self.body.addStretch(1)
        lim = QHBoxLayout()
        self.limit_text = label("", "Faint")
        lim.addWidget(self.limit_text)
        lim.addStretch(1)
        self.body.addLayout(lim)
        self.limit_bar = MiniBar(0, P.steel_light, 4)
        self.body.addWidget(self.limit_bar)
        self.body.addWidget(label("PRIORITY", "Caption"))
        self.priority = Segmented(["Normal", "High", "Urgent"])
        self.body.addWidget(self.priority)
        self.notes = QLineEdit()
        self.notes.setPlaceholderText("Note for the receiver (optional)")
        self.body.addWidget(self.notes)
        self.send_btn = button("Send order", "big", self.send.emit, "route")
        self.send_btn.setMinimumHeight(46)
        self.body.addWidget(self.send_btn)
        self._dest_group = QButtonGroup(self)

    def set_destinations(self, choices: list[StationChoice], current: str, usual: str | None) -> None:
        for c in choices:
            b = button(c.name, "chip", checkable=True)
            b.setIcon(_dot_icon(ZONE.get(c.color, ZONE["grey"])))
            b.setChecked(c.name == current)
            self._dest_group.addButton(b)
            self.dest_row.addWidget(b)
        self.dest_row.addStretch(1)
        self.usual.setText(f"Your usual station: {usual}" if usual else "")

    def set_lines(self, lines: list[tuple[PartInfo, int]], max_lines: int, max_units: int, dest: str) -> None:
        while self.lines.count():
            it = self.lines.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        units = 0
        for part, qty in lines:
            units += qty
            row = QFrame()
            row.setStyleSheet(f"QFrame {{ background: {P.raised}; border: 1px solid {P.border}; border-radius: 8px; }}"
                              " QLabel { border: none; background: transparent; }")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 6, 6, 6)
            rl.setSpacing(10)
            rl.addWidget(icon_label(part.icon, P.steel_light, 20))
            col = QVBoxLayout()
            col.setSpacing(0)
            n = QLabel(part.name)
            n.setFont(ui_font(10, QFont.Medium))
            col.addWidget(n)
            col.addWidget(label(f"{part.part_number} · {part.on_hand} on hand", "Faint"))
            rl.addLayout(col, 1)
            rl.addWidget(Stepper(qty, 1, part.on_hand))
            x = button("", "ghost", None, "x", "Remove line")
            x.setFixedWidth(30)
            rl.addWidget(x)
            self.lines.addWidget(row)
        if not lines:
            self.lines.addWidget(label("Add parts from the grid - one click each.", "Muted", wrap=True))
        over = units > max_units
        self.limit_text.setText(f"{len(lines)} / {max_lines} lines  ·  {units} / {max_units} parts per trip"
                                + ("  ·  too many for one trip" if over else ""))
        self.limit_text.setStyleSheet(f"color: {P.warn};" if over else "")
        self.limit_bar.set(units / max_units if max_units else 0, P.warn if over else P.steel_light)
        self.send_btn.setText(f"  Send order to {dest}" if lines else "  Send order")
        self.send_btn.setEnabled(bool(lines) and not over)


class RecentPanel(Panel):
    """The user's last orders with one-click Reorder."""

    reorder = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Recent orders", "history", parent=parent)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(4)
        self.body.addLayout(self.rows)

    def set_orders(self, orders: list[tuple[int, str, str, str, str]]) -> None:
        """``[(order_id, station, colour, parts summary, when)]``"""
        for oid, station, color, parts, when in orders:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(Swatch(ZONE.get(color, ZONE["grey"]), 9))
            col = QVBoxLayout()
            col.setSpacing(0)
            t = QLabel(f"#{oid} → {station}")
            t.setFont(ui_font(9.5, QFont.Medium))
            col.addWidget(t)
            col.addWidget(label(f"{parts} · {when}", "Faint"))
            row.addLayout(col, 1)
            row.addWidget(button("Reorder", None, lambda _c=False, o=oid: self.reorder.emit(o), "repeat"))
            self.rows.addLayout(row)


def _dot_icon(color: str):
    from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
    pm = QPixmap(24, 24)
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(2)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(3, 3, 6, 6)
    p.end()
    return QIcon(pm)


class OrderView(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.parts = PartsPanel()
        lay.addWidget(self.parts, 1)
        right = QVBoxLayout()
        right.setSpacing(12)
        self.cart = CartPanel()
        right.addWidget(self.cart, 1)
        self.recent = RecentPanel()
        right.addWidget(self.recent)
        lay.addWidget(side_column(right, 420))


# ----------------------------------------------------------------- receive
@dataclass
class ReceiveLine:
    part: PartInfo
    loaded: int                    # ordered minus not loaded at the chute
    ok: int = 0
    damaged: int = 0
    missing: int = 0


class ReceiveView(QWidget):
    """Deliveries at / on the way to this station; the selected one is received line by line."""

    part_received = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.list_panel = Panel("Deliveries", "inbox")
        self.list_panel.setFixedWidth(380)
        self.items = QVBoxLayout()
        self.items.setSpacing(8)
        self.list_panel.body.addLayout(self.items)
        self.list_panel.body.addStretch(1)
        lay.addWidget(self.list_panel)
        self.detail = Panel("Receive", "check")
        lay.addWidget(self.detail, 1)
        self.banner = QFrame()
        self.banner.setStyleSheet(f"QFrame {{ background: {rgba(P.accent, .08)}; border: 1px solid {rgba(P.accent, .4)};"
                                  " border-radius: 10px; } QLabel { border: none; background: transparent; }")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(16, 14, 16, 14)
        bl.setSpacing(14)
        bl.addWidget(icon_label("robot", P.robot, 40))
        bc = QVBoxLayout()
        bc.setSpacing(2)
        self.b_title = QLabel()
        self.b_title.setStyleSheet("font-size: 14pt; font-weight: 600;")
        self.b_text = label("", "Muted", wrap=True)
        bc.addWidget(self.b_title)
        bc.addWidget(self.b_text)
        bl.addLayout(bc, 1)
        self.b_wait = QLabel()
        self.b_wait.setStyleSheet(f"font-size: 16pt; font-weight: 600; color: {P.warn};")
        bl.addWidget(self.b_wait)
        self.detail.body.addWidget(self.banner)
        head = QHBoxLayout()
        for text, w in (("PART", 0), ("LOADED", 70), ("OK", 120), ("DAMAGED", 120), ("MISSING", 120)):
            lb = label(text, "Caption")
            if w:
                lb.setFixedWidth(w)
                lb.setAlignment(Qt.AlignCenter)
            head.addWidget(lb, 1 if not w else 0)
        self.detail.body.addLayout(head)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(6)
        self.detail.body.addLayout(self.rows)
        self.check = label("", "Faint", wrap=True)
        self.detail.body.addWidget(self.check)
        self.detail.body.addStretch(1)
        note = label("Damaged parts go into the robot's return bin and ride back to the drop-off; "
                     "missing parts are recorded as a discrepancy. Stock and quarantine update automatically.",
                     "Faint", wrap=True)
        self.detail.body.addWidget(note)
        self.all_ok = button("All received OK", None, None, "check")
        self.received = button("  Part Received", "big", self.part_received.emit, "check")
        self.received.setMinimumHeight(52)
        self.received.setMinimumWidth(260)
        self.detail.body.addLayout(hbox(self.all_ok, None, self.received))

    def set_deliveries(self, items: list[tuple[int, str, str, str, str, bool]], selected: int) -> None:
        """``[(order_id, station, colour, status text, parts summary, waiting_here)]``"""
        for oid, station, color, status, parts, here in items:
            c = Card(12)
            c.set_selected(oid == selected)
            row = QHBoxLayout()
            row.addWidget(Swatch(ZONE.get(color, ZONE["grey"]), 10))
            t = QLabel(f"#{oid} → {station}")
            t.setFont(ui_font(10.5, QFont.DemiBold))
            row.addWidget(t)
            row.addStretch(1)
            row.addWidget(Badge("Robot here" if here else status, P.warn if here else None))
            c.body.addLayout(row)
            c.body.addWidget(label(parts, "Muted", wrap=True))
            self.items.addWidget(c)

    def set_order(self, title: str, text: str, wait: str, lines: list[ReceiveLine]) -> None:
        self.detail.title.setText(title.upper())
        self.b_title.setText("The TurtleBot is here")
        self.b_text.setText(text)
        self.b_wait.setText(wait)
        for ln in lines:
            row = QFrame()
            row.setStyleSheet(f"QFrame {{ background: {P.raised}; border: 1px solid {P.border}; border-radius: 8px; }}"
                              " QLabel { border: none; background: transparent; }")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 8, 12, 8)
            rl.setSpacing(10)
            rl.addWidget(icon_label(ln.part.icon, P.steel_light, 22))
            col = QVBoxLayout()
            col.setSpacing(0)
            n = QLabel(ln.part.name)
            n.setFont(ui_font(10.5, QFont.Medium))
            col.addWidget(n)
            col.addWidget(label(ln.part.part_number, "Faint"))
            rl.addLayout(col, 1)
            ld = QLabel(str(ln.loaded))
            ld.setFixedWidth(70)
            ld.setAlignment(Qt.AlignCenter)
            ld.setFont(ui_font(11, QFont.DemiBold))
            rl.addWidget(ld)
            for v, col_ in ((ln.ok, None), (ln.damaged, P.warn), (ln.missing, P.alarm)):
                holder = QWidget()
                holder.setFixedWidth(120)
                hl = QHBoxLayout(holder)
                hl.setContentsMargins(0, 0, 0, 0)
                st = Stepper(v, 0, ln.loaded)
                if col_ and v:
                    st.lbl.setStyleSheet(f"color: {col_};")
                hl.addStretch(1)
                hl.addWidget(st)
                hl.addStretch(1)
                rl.addWidget(holder)
            self.rows.addWidget(row)
        tot = sum(ln.loaded for ln in lines)
        acc = sum(ln.ok + ln.damaged + ln.missing for ln in lines)
        dmg = sum(ln.damaged for ln in lines)
        self.check.setText(f"{acc} of {tot} parts accounted for" + (f"  ·  {dmg} damaged → return bin" if dmg else ""))


class PlaceholderView(QWidget):
    """Sub-view that will host an existing page (History, Inventory, Quarantine) unchanged in function."""

    def __init__(self, title: str, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        p = Panel(title)
        p.body.addWidget(label(text, "Muted", wrap=True))
        p.body.addStretch(1)
        lay.addWidget(p)


class OrderReceiveTab(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(12)
        self.nav = SubNav(SUB_VIEWS)
        lay.addWidget(self.nav)
        self.stack = QStackedWidget()
        self.order = OrderView()
        self.receive = ReceiveView()
        self.history = PlaceholderView("History", "Past orders with lines, job timeline and discrepancy history; "
                                                  "Reorder, Approve and Cancel.")
        self.inventory = PlaceholderView("Inventory", "Existing inventory management (add / edit / adjust / delete, "
                                                      "CSV) plus category and icon per part (admin).")
        self.quarantine = PlaceholderView("Quarantine", "Existing discrepancy resolution and quarantine disposal.")
        for w in (self.order, self.receive, self.history, self.inventory, self.quarantine):
            self.stack.addWidget(w)
        lay.addWidget(self.stack, 1)
        self.nav.changed.connect(self.stack.setCurrentIndex)

    def show_view(self, i: int) -> None:
        self.nav.buttons[i].setChecked(True)
        self.stack.setCurrentIndex(i)
