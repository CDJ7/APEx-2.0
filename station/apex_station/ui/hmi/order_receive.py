"""Order / Receive tab widgets: parts grid + cart, Part Received, order history, icon picker.

Sub-views: **Order**, **Receive** (count = deliveries waiting for a receipt), **History**, **Inventory** and
**Quarantine** (the last two host the existing pages unchanged). The widgets only collect input and show
results - the order and receipt rules stay in ``StationCore`` (see ``order_controller.py``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from apex_station.ui.hmi import icons
from apex_station.ui.hmi.components import (
    Badge, Card, MiniBar, Panel, Segmented, Stepper, Swatch, button, divider, hbox, icon_label, label, side_column,
)
from apex_station.ui.hmi.tokens import P, STATUS, ZONE, rgba, ui_font

SUB_VIEWS = ["Order", "Receive", "History", "Inventory", "Quarantine"]
PRIORITIES = ["Normal", "High", "Urgent"]


# ----------------------------------------------------------------- data shown by the widgets
@dataclass
class PartInfo:
    """A part as the grid shows it (from ``InventoryService`` + ``part_style``)."""

    part_id: int
    part_number: str
    name: str
    slot: str
    on_hand: int                  # available (reserved stock is already taken off)
    low: bool
    icon: str = "box"
    category: str = "Other"
    orderable: bool = True        # has a PLC part code (stored in the FlexBase)
    threshold: int = 0


@dataclass
class StationChoice:
    name: str                     # display name (station.yaml destinations)
    color: str                    # zones.yaml colour key


@dataclass
class ReceiveLine:
    line_id: int
    part: PartInfo
    loaded: int                   # ordered minus not loaded at the chute
    ok: int = 0
    damaged: int = 0
    missing: int = 0


@dataclass
class Delivery:
    order_id: int
    station: str
    color: str
    status: str                   # "Robot here", "Delivered", "In transit"...
    parts: str
    waiting: bool                 # needs a receipt now
    here: bool = False            # the robot is parked at the station


def _clear(layout) -> None:
    while layout.count():
        it = layout.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide()
            w.deleteLater()
        elif it.layout() is not None:
            _clear(it.layout())


def _dot_icon(color: str) -> QIcon:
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


def _row_frame() -> QFrame:
    row = QFrame()
    row.setObjectName("LineRow")
    row.setStyleSheet(f"QFrame#LineRow {{ background: {P.raised}; border: 1px solid {P.border}; border-radius: 8px; }}"
                      " QLabel { border: none; background: transparent; }")
    return row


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


# ----------------------------------------------------------------- order: parts grid
class PartCard(Card):
    """Grid tile: icon, name, number + slot, stock bar, quantity stepper and Add (+ edit icon for admins)."""

    add = Signal(int, int)                       # part_id, qty
    edit = Signal(int)                           # part_id (admin: icon / category)

    def __init__(self, part: PartInfo, in_cart: int = 0, admin: bool = False):
        super().__init__(12)
        self.part = part
        self.setMinimumWidth(220)
        left = part.on_hand - in_cart
        top = QHBoxLayout()
        top.setSpacing(10)
        tile = QLabel()
        tile.setFixedSize(40, 40)
        tile.setAlignment(Qt.AlignCenter)
        tile.setPixmap(icons.pixmap(part.icon, P.steel_light if part.on_hand and part.orderable else P.text_3, 24))
        tile.setStyleSheet(f"background: {P.raised_2}; border: 1px solid {P.border}; border-radius: 8px;")
        top.addWidget(tile)
        col = QVBoxLayout()
        col.setSpacing(1)
        name = QLabel(part.name)
        name.setFont(ui_font(10.5, QFont.DemiBold))
        name.setWordWrap(True)
        col.addWidget(name)
        col.addWidget(label(f"{part.part_number} · slot {part.slot or '-'}", "Faint"))
        top.addLayout(col, 1)
        if admin:
            eb = button("", "ghost", lambda: self.edit.emit(part.part_id), "edit", "Change icon / category (admin)")
            eb.setFixedSize(28, 26)
            eb.setStyleSheet("padding: 0;")
            top.addWidget(eb, 0, Qt.AlignTop)
        self.body.addLayout(top)
        stock = QHBoxLayout()
        stock.setSpacing(8)
        if not part.orderable:
            col_s, txt = P.text_3, "Manual pick - not in the cell"
        elif part.on_hand == 0:
            col_s, txt = P.alarm, "Out of stock"
        elif part.low:
            col_s, txt = P.warn, f"{part.on_hand} left · low"
        else:
            col_s, txt = P.steel_light, f"{part.on_hand} in stock"
        full = max(part.threshold * 3, 30)
        stock.addWidget(MiniBar(min(1.0, part.on_hand / full) if part.on_hand else 0.0, col_s, 4), 1)
        st = label(txt, "Faint")
        st.setStyleSheet(f"color: {col_s if part.on_hand == 0 or part.low or not part.orderable else P.text_3};")
        stock.addWidget(st)
        self.body.addLayout(stock)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.qty = Stepper(1, 1, max(1, left))
        row.addWidget(self.qty)
        row.addStretch(1)
        if in_cart:
            row.addWidget(label(f"{in_cart} in order", "Faint"))
        self.add_btn = button("Add", "primary", lambda: self.add.emit(part.part_id, self.qty.value()), "plus")
        can = part.orderable and left > 0
        self.add_btn.setEnabled(can)
        self.qty.setEnabled(can)
        if part.orderable and left <= 0 and part.on_hand:
            self.add_btn.setToolTip("All of the stock is already in this order")
        row.addWidget(self.add_btn)
        self.body.addLayout(row)
        self.set_selected(bool(in_cart))

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802 - double-click = add one
        if self.add_btn.isEnabled():
            self.add.emit(self.part.part_id, self.qty.value())


class PartsPanel(Panel):
    """Search + category chips + responsive grid of PartCards."""

    add = Signal(int, int)
    edit = Signal(int)
    filter_changed = Signal(str, str)            # search text, category ("" = all)

    def __init__(self, parent: QWidget | None = None):
        self.count = label("", "Faint")
        super().__init__("Parts", "box", [self.count], parent=parent)
        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText("Search name, part number or slot…   (Ctrl+F)")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", P.text_3, 16), QLineEdit.LeadingPosition)
        self.search.setStyleSheet("padding-left: 6px;")
        self.body.addWidget(self.search)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        self.body.addLayout(self.chips)
        self.grid = QGridLayout()
        self.grid.setSpacing(10)
        holder = QWidget()
        outer = QVBoxLayout(holder)
        outer.setContentsMargins(0, 0, 4, 0)
        outer.addLayout(self.grid)
        self.empty = label("No parts match the search.", "Muted")
        self.empty.hide()
        outer.addWidget(self.empty)
        outer.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(holder)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body.addWidget(scroll, 1)
        self._parts: list[PartInfo] = []
        self._cart: dict[int, int] = {}
        self._admin = False
        self._cat = ""
        self._cats: list[str] = []
        self._chip_group = QButtonGroup(self)
        self._chip_group.setExclusive(True)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(150)
        self._debounce.timeout.connect(self._emit_filter)
        self.search.textChanged.connect(lambda _t: self._debounce.start())

    def _emit_filter(self) -> None:
        self.filter_changed.emit(self.search.text().strip(), self._cat)

    def set_categories(self, names: list[str]) -> None:
        if names == self._cats:
            return
        self._cats = list(names)
        _clear(self.chips)
        for b in self._chip_group.buttons():
            self._chip_group.removeButton(b)
        for i, n in enumerate(["All"] + names):
            b = button(n, "chip", checkable=True)
            b.setChecked((n == "All" and not self._cat) or n == self._cat)
            b.clicked.connect(lambda _c=False, n=n: self._pick(n))
            self._chip_group.addButton(b)
            self.chips.addWidget(b)
        self.chips.addStretch(1)

    def _pick(self, name: str) -> None:
        self._cat = "" if name == "All" else name
        self._emit_filter()

    def set_parts(self, parts: list[PartInfo], cart: dict[int, int], admin: bool = False) -> None:
        self._parts, self._cart, self._admin = parts, dict(cart), admin
        self._layout()

    def _cols(self) -> int:
        return max(2, min(4, (self.width() - 40) // 250))

    def _layout(self) -> None:
        _clear(self.grid)
        cols = self._cols()
        for i, p in enumerate(self._parts):
            card = PartCard(p, self._cart.get(p.part_id, 0), self._admin)
            card.add.connect(self.add.emit)
            card.edit.connect(self.edit.emit)
            self.grid.addWidget(card, i // cols, i % cols)
        self.empty.setVisible(not self._parts)
        self.count.setText(f"{len(self._parts)} part{'s' if len(self._parts) != 1 else ''}")

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        cols = self._cols()
        if cols != getattr(self, "_last_cols", None):
            self._last_cols = cols
            self._layout()


class CartPanel(Panel):
    """Destination (defaults to the usual station), lines with steppers, limits, priority, note, send."""

    send = Signal()
    qty_changed = Signal(int, int)               # part_id, qty
    remove = Signal(int)                         # part_id
    clear_all = Signal()
    dest_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        self.clear_btn = button("Clear", "ghost", None, "trash")
        super().__init__("Order", "cart", [self.clear_btn], parent=parent)
        self.clear_btn.clicked.connect(self.clear_all.emit)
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
        self.limit_text = label("", "Faint", wrap=True)
        self.body.addWidget(self.limit_text)
        self.limit_bar = MiniBar(0, P.steel_light, 4)
        self.body.addWidget(self.limit_bar)
        pr = QHBoxLayout()
        pr.setSpacing(8)
        pr.addWidget(label("PRIORITY", "Caption"))
        pr.addStretch(1)
        self.body.addLayout(pr)
        self.priority = Segmented(PRIORITIES)
        self.body.addWidget(self.priority)
        who = QHBoxLayout()
        who.setSpacing(8)
        self.requester = QLineEdit()
        self.requester.setPlaceholderText("Ordered by")
        self.requester.setToolTip("Who is ordering (remembered on this station)")
        self.requester.setMaximumWidth(150)
        self.notes = QLineEdit()
        self.notes.setPlaceholderText("Note for the receiver (optional)")
        who.addWidget(self.requester)
        who.addWidget(self.notes, 1)
        self.body.addLayout(who)
        self.eta = label("", "Faint")
        self.body.addWidget(self.eta)
        self.send_btn = button("  Send order", "big", self.send.emit, "route")
        self.send_btn.setMinimumHeight(46)
        self.send_btn.setToolTip("Send the order (Ctrl+Enter)")
        self.body.addWidget(self.send_btn)
        self._dest_group = QButtonGroup(self)
        self._dest_group.setExclusive(True)
        self._dests: list[str] = []

    def set_destinations(self, choices: list[StationChoice], current: str, usual: str | None) -> None:
        names = [c.name for c in choices]
        if names != self._dests:
            self._dests = names
            _clear(self.dest_row)
            for b in self._dest_group.buttons():
                self._dest_group.removeButton(b)
            for c in choices:
                b = button(c.name, "chip", checkable=True)
                b.setIcon(_dot_icon(ZONE.get(c.color, ZONE["grey"])))
                b.clicked.connect(lambda _c=False, n=c.name: self.dest_changed.emit(n))
                self._dest_group.addButton(b)
                self.dest_row.addWidget(b)
            self.dest_row.addStretch(1)
        for b in self._dest_group.buttons():
            b.setChecked(b.text() == current)
        self.usual.setText(f"Your usual station: {usual}" if usual else "")

    def set_lines(self, lines: list[tuple[PartInfo, int]], max_lines: int, max_units: int, dest: str,
                  eta: str = "") -> None:
        _clear(self.lines)
        units = 0
        for part, qty in lines:
            units += qty
            row = _row_frame()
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
            st = Stepper(qty, 1, max(1, part.on_hand))
            st.changed.connect(lambda v, pid=part.part_id: self.qty_changed.emit(pid, v))
            rl.addWidget(st)
            x = button("", "ghost", lambda _c=False, pid=part.part_id: self.remove.emit(pid), "x", "Remove line")
            x.setFixedWidth(30)
            rl.addWidget(x)
            self.lines.addWidget(row)
        if not lines:
            self.lines.addWidget(label("Add parts from the grid - one click each (double-click a card works too).",
                                       "Muted", wrap=True))
        over_units, over_lines = units > max_units, len(lines) > max_lines
        msg = f"{len(lines)} / {max_lines} lines  ·  {units} / {max_units} parts per trip"
        if over_units:
            msg += "  ·  too many parts for one trip"
        if over_lines:
            msg += "  ·  too many lines"
        self.limit_text.setText(msg)
        self.limit_text.setStyleSheet(f"color: {P.warn};" if over_units or over_lines else "")
        self.limit_bar.set(units / max_units if max_units else 0, P.warn if over_units else P.steel_light)
        self.eta.setText(eta)
        self.send_btn.setText(f"  Send order to {dest}" if lines and dest else "  Send order")
        self.send_btn.setEnabled(bool(lines) and bool(dest) and not over_units and not over_lines)


class RecentPanel(Panel):
    """The station's last orders with one-click Reorder."""

    reorder = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Recent orders", "history", parent=parent)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(6)
        self.body.addLayout(self.rows)

    def set_orders(self, orders: list[tuple[int, str, str, str, str]]) -> None:
        """``[(order_id, station, colour key, parts summary, when)]``"""
        _clear(self.rows)
        if not orders:
            self.rows.addWidget(label("No orders yet.", "Muted"))
        for oid, station, color, parts, when in orders:
            w = QWidget()
            row = QHBoxLayout(w)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            row.addWidget(Swatch(ZONE.get(color, ZONE["grey"]), 9))
            col = QVBoxLayout()
            col.setSpacing(0)
            t = QLabel(f"#{oid} → {station}")
            t.setFont(ui_font(9.5, QFont.Medium))
            col.addWidget(t)
            sub = label(f"{when} · {parts}", "Faint")
            sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            col.addWidget(sub)
            row.addLayout(col, 1)
            row.addWidget(button("Reorder", None, lambda _c=False, o=oid: self.reorder.emit(o), "repeat",
                                 "Put the same parts in the cart"))
            self.rows.addWidget(w)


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
class _LineRow(QFrame):
    """OK is what is left of the loaded parts after Damaged and Missing - two steppers, sum always right."""

    changed = Signal()

    def __init__(self, ln: ReceiveLine):
        super().__init__()
        self.ln = ln
        self.setObjectName("LineRow")
        self.setStyleSheet(f"QFrame#LineRow {{ background: {P.raised}; border: 1px solid {P.border}; border-radius: 8px; }}"
                           " QLabel { border: none; background: transparent; }")
        rl = QHBoxLayout(self)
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
        self.loaded = self._num(str(ln.loaded))
        rl.addWidget(self.loaded)
        self.ok = self._num("")
        rl.addWidget(self.ok)
        self.dmg = Stepper(ln.damaged, 0, ln.loaded)
        self.mis = Stepper(ln.missing, 0, ln.loaded)
        for st in (self.dmg, self.mis):
            holder = QWidget()
            holder.setFixedWidth(120)
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addStretch(1)
            hl.addWidget(st)
            hl.addStretch(1)
            rl.addWidget(holder)
            st.changed.connect(self._update)
        self._update()

    @staticmethod
    def _num(text: str) -> QLabel:
        lb = QLabel(text)
        lb.setFixedWidth(70)
        lb.setAlignment(Qt.AlignCenter)
        lb.setStyleSheet("font-size: 11pt; font-weight: 600;")
        return lb

    def _update(self, _v: int = 0) -> None:
        # keep the sum right: each stepper may only use what the other leaves (its + greys out at the limit)
        self.dmg.set_range(0, self.ln.loaded - self.mis.value())
        self.mis.set_range(0, self.ln.loaded - self.dmg.value())
        d, m = self.dmg.value(), self.mis.value()
        self.ln.damaged, self.ln.missing = d, m
        self.ln.ok = self.ln.loaded - d - m
        self.ok.setText(str(self.ln.ok))
        self.dmg.lbl.setStyleSheet(f"color: {P.warn};" if d else "")
        self.mis.lbl.setStyleSheet(f"color: {P.alarm};" if m else "")
        self.changed.emit()

    def set_all_ok(self) -> None:
        self.dmg.set_value(0, emit=False)
        self.mis.set_value(0, emit=False)
        self._update()


class ReceiveView(QWidget):
    """Deliveries for the stations; the selected one is received line by line."""

    part_received = Signal()
    selected = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.list_panel = Panel("Deliveries", "inbox")
        self.items = QVBoxLayout()
        self.items.setSpacing(8)
        self.list_panel.body.addLayout(self.items)
        self.list_panel.body.addStretch(1)
        lv = QVBoxLayout()
        lv.addWidget(self.list_panel)
        lay.addWidget(side_column(lv, 370))
        self.detail = Panel("Receive", "check")
        lay.addWidget(self.detail, 1)
        self.banner = QFrame()
        self.banner.setObjectName("RxBanner")
        self.banner.setStyleSheet(f"QFrame#RxBanner {{ background: {rgba(P.accent, .08)}; border: 1px solid "
                                  f"{rgba(P.accent, .4)}; border-radius: 10px; }} QLabel {{ border: none; background: transparent; }}")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(16, 14, 16, 14)
        bl.setSpacing(14)
        self.b_icon = icon_label("robot", P.robot, 40)
        bl.addWidget(self.b_icon)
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
        self.head = QWidget()
        head = QHBoxLayout(self.head)
        head.setContentsMargins(12, 0, 12, 0)
        head.setSpacing(10)
        head.addSpacing(32)
        for text, w in (("PART", 0), ("LOADED", 70), ("OK", 70), ("DAMAGED", 120), ("MISSING", 120)):
            lb = label(text, "Caption")
            if w:
                lb.setFixedWidth(w)
                lb.setAlignment(Qt.AlignCenter)
            head.addWidget(lb, 1 if not w else 0)
        self.detail.body.addWidget(self.head)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(6)
        self.detail.body.addLayout(self.rows)
        self.check = label("", "Faint", wrap=True)
        self.detail.body.addWidget(self.check)
        self.notes = QLineEdit()
        self.notes.setPlaceholderText("Note (e.g. what was damaged) - optional")
        self.detail.body.addWidget(self.notes)
        self.empty = label("Nothing to receive. Deliveries for the stations appear here when the robot arrives.",
                           "Muted", wrap=True)
        self.detail.body.addWidget(self.empty)
        self.detail.body.addStretch(1)
        self.note = label("OK = loaded − damaged − missing. Damaged parts ride back on the robot to the drop-off; missing "
                          "parts are recorded as a discrepancy. Stock and quarantine update automatically.",
                          "Faint", wrap=True)
        self.detail.body.addWidget(self.note)
        self.all_ok = button("All received OK", None, self._all_ok, "check", "Reset damaged and missing to 0")
        self.received = button("  Part Received", "big", self.part_received.emit, "check",
                               "Confirm the receipt - the robot may leave (Ctrl+Enter)")
        self.received.setMinimumHeight(52)
        self.received.setMinimumWidth(260)
        self.detail.body.addLayout(hbox(self.all_ok, None, self.received))
        self._rows: list[_LineRow] = []
        self.order_id: int | None = None
        self.show_order(False)

    def show_order(self, on: bool) -> None:
        for w in (self.banner, self.head, self.check, self.notes, self.note, self.all_ok, self.received):
            w.setVisible(on)
        self.empty.setVisible(not on)
        if not on:
            self.detail.title.setText("RECEIVE")
            _clear(self.rows)
            self._rows = []
            self.order_id = None

    def set_deliveries(self, items: list[Delivery], selected: int | None) -> None:
        _clear(self.items)
        if not items:
            self.items.addWidget(label("No deliveries right now.", "Muted"))
        for d in items:
            c = Card(12)
            c.set_selected(d.order_id == selected)
            if d.waiting:
                c.clicked.connect(lambda o=d.order_id: self.selected.emit(o))
                c.setCursor(Qt.PointingHandCursor)
            row = QHBoxLayout()
            row.addWidget(Swatch(ZONE.get(d.color, ZONE["grey"]), 10))
            t = QLabel(f"#{d.order_id} → {d.station}")
            t.setFont(ui_font(10.5, QFont.DemiBold))
            row.addWidget(t)
            row.addStretch(1)
            row.addWidget(Badge(d.status, P.warn if d.here else (P.ok if d.waiting else None)))
            c.body.addLayout(row)
            parts = label(d.parts, "Muted", wrap=True)
            c.body.addWidget(parts)
            self.items.addWidget(c)

    def set_order(self, order_id: int, title: str, banner_title: str, text: str, wait: str,
                  lines: list[ReceiveLine], here: bool = True) -> None:
        if order_id != self.order_id:
            self.notes.clear()
        self.order_id = order_id
        self.show_order(True)
        self.detail.title.setText(title.upper())
        self.b_title.setText(banner_title)
        self.b_text.setText(text)
        self.b_wait.setText(wait)
        self.b_icon.setPixmap(icons.pixmap("robot" if here else "inbox", P.robot if here else P.steel_light, 40))
        _clear(self.rows)
        self._rows = []
        for ln in lines:
            r = _LineRow(ln)
            r.changed.connect(self._summary)
            self.rows.addWidget(r)
            self._rows.append(r)
        self._summary()

    def _all_ok(self) -> None:
        for r in self._rows:
            r.set_all_ok()

    def _summary(self) -> None:
        tot = sum(r.ln.loaded for r in self._rows)
        dmg = sum(r.ln.damaged for r in self._rows)
        mis = sum(r.ln.missing for r in self._rows)
        bits = [f"{tot - dmg - mis} of {tot} OK"]
        if dmg:
            bits.append(f"{dmg} damaged → back to the drop-off")
        if mis:
            bits.append(f"{mis} missing → discrepancy")
        self.check.setText("  ·  ".join(bits))

    def report(self) -> list[dict]:
        """Line reports for ``StationCore.receive_order``."""
        return [{"line_id": r.ln.line_id, "ok": r.ln.ok, "damaged": r.ln.damaged, "missing": r.ln.missing}
                for r in self._rows]


# ----------------------------------------------------------------- history
HISTORY_FILTERS = ["All", "Open", "Closed", "Cancelled", "Discrepancies"]


class HistoryView(QWidget):
    """Past orders: search + filter, list, details (lines, discrepancies, job timeline), Reorder / Approve / Cancel."""

    filter_changed = Signal(str, int)            # search text, filter index
    selected = Signal(int)
    reorder = Signal(int)
    approve = Signal(int)
    cancel = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        left = Panel("Orders", "history")
        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText("Search order #, requester, station or part…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", P.text_3, 16), QLineEdit.LeadingPosition)
        self.search.setStyleSheet("padding-left: 6px;")
        left.body.addWidget(self.search)
        self.filter = Segmented(HISTORY_FILTERS)
        left.body.addWidget(self.filter)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["#", "Created", "Station", "Parts", "Status", "Result"])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        left.body.addWidget(self.table, 1)
        lay.addWidget(left, 3)
        self.detail = Panel("Order", "list")
        self.d_head = QLabel()
        self.d_head.setStyleSheet("font-size: 13pt; font-weight: 600;")
        self.d_meta = label("", "Muted", wrap=True)
        self.detail.body.addWidget(self.d_head)
        self.detail.body.addWidget(self.d_meta)
        self.lines = QTableWidget(0, 6)
        self.lines.setHorizontalHeaderLabels(["Part", "Ordered", "Not loaded", "OK", "Damaged", "Missing"])
        self.lines.verticalHeader().hide()
        self.lines.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.lines.setSelectionMode(QAbstractItemView.NoSelection)
        self.lines.setShowGrid(False)
        lh = self.lines.horizontalHeader()
        lh.setSectionResizeMode(QHeaderView.ResizeToContents)
        lh.setSectionResizeMode(0, QHeaderView.Stretch)
        self.lines.setMaximumHeight(200)
        self.detail.body.addWidget(self.lines)
        self.detail.body.addWidget(label("DISCREPANCIES", "Caption"))
        self.disc = label("", "Muted", wrap=True)
        self.detail.body.addWidget(self.disc)
        self.detail.body.addWidget(label("TIMELINE", "Caption"))
        self.timeline = QTableWidget(0, 2)
        self.timeline.horizontalHeader().hide()
        self.timeline.verticalHeader().hide()
        self.timeline.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.timeline.setSelectionMode(QAbstractItemView.NoSelection)
        self.timeline.setShowGrid(False)
        self.timeline.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.timeline.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.detail.body.addWidget(self.timeline, 1)
        self.b_reorder = button("Reorder", "primary", lambda: self._emit(self.reorder), "repeat")
        self.b_approve = button("Approve", None, lambda: self._emit(self.approve), "check")
        self.b_cancel = button("Cancel order", "danger", lambda: self._emit(self.cancel), "x")
        self.detail.body.addLayout(hbox(self.b_reorder, self.b_approve, None, self.b_cancel))
        lay.addWidget(self.detail, 2)
        self.order_id: int | None = None
        self._ids: list[int] = []
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(200)
        self._debounce.timeout.connect(lambda: self.filter_changed.emit(self.search.text().strip(), self.filter.index()))
        self.search.textChanged.connect(lambda _t: self._debounce.start())
        self.filter.changed.connect(lambda _i: self._debounce.start())
        self.table.itemSelectionChanged.connect(self._on_select)
        self.show_detail(False)

    def _emit(self, sig) -> None:
        if self.order_id is not None:
            sig.emit(self.order_id)

    def _on_select(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if rows and rows[0].row() < len(self._ids):
            self.selected.emit(self._ids[rows[0].row()])

    def show_detail(self, on: bool) -> None:
        for w in (self.lines, self.disc, self.timeline, self.b_reorder, self.b_approve, self.b_cancel):
            w.setVisible(on)
        if not on:
            self.d_head.setText("Select an order")
            self.d_meta.setText("Pick an order on the left to see its lines, discrepancies and job timeline.")

    def set_rows(self, rows: list[tuple[int, str, str, str, str, str]], keep: int | None = None) -> None:
        """``[(id, created, station, parts, status label, result)]``"""
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        self._ids = [r[0] for r in rows]
        for i, r in enumerate(rows):
            for j, v in enumerate(r):
                it = QTableWidgetItem(f"#{v}" if j == 0 else str(v))
                if j == 4:
                    it.setForeground(QColor(STATUS.get(v, P.text_2)))
                self.table.setItem(i, j, it)
            if keep is not None and r[0] == keep:
                self.table.selectRow(i)
        self.table.blockSignals(False)

    def set_detail(self, order: dict, discrepancies: list[str], timeline: list[tuple[str, str]],
                   can_approve: bool, can_cancel: bool) -> None:
        self.order_id = order["id"]
        self.show_detail(True)
        self.d_head.setText(f"Order #{order['id']} → {order['destination']}")
        self.d_meta.setText(order.get("_meta", ""))
        lines = order.get("lines", [])
        self.lines.setRowCount(len(lines))
        for i, ln in enumerate(lines):
            vals = [f"{ln['part_name']}  ({ln['part_number']})", ln["qty_ordered"], ln["qty_not_loaded"] or "",
                    "" if ln["qty_ok"] is None else ln["qty_ok"], "" if ln["qty_damaged"] is None else ln["qty_damaged"],
                    "" if ln["qty_missing"] is None else ln["qty_missing"]]
            for j, v in enumerate(vals):
                it = QTableWidgetItem(str(v))
                if j == 4 and v:
                    it.setForeground(QColor(P.warn))
                if j in (2, 5) and v:
                    it.setForeground(QColor(P.alarm))
                self.lines.setItem(i, j, it)
        self.disc.setText("\n".join(discrepancies) if discrepancies else "None")
        self.timeline.setRowCount(len(timeline))
        for i, (when, what) in enumerate(timeline):
            self.timeline.setItem(i, 0, QTableWidgetItem(when))
            self.timeline.setItem(i, 1, QTableWidgetItem(what))
        self.b_approve.setVisible(can_approve)
        self.b_cancel.setVisible(can_cancel)


# ----------------------------------------------------------------- admin: icon picker
class IconPicker(QDialog):
    """Pick a part's icon and category (admin)."""

    def __init__(self, part: PartInfo, categories: list[str], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(f"Icon - {part.name}")
        self.icon_name = part.icon
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)
        lay.addWidget(label(f"{part.name}  ·  {part.part_number}", "H2"))
        lay.addWidget(label("ICON", "Caption"))
        grid = QGridLayout()
        grid.setSpacing(6)
        group = QButtonGroup(self)
        group.setExclusive(True)
        for i, (key, (text, _draw)) in enumerate(icons.PART_ICONS.items()):
            b = QPushButton()
            b.setCheckable(True)
            b.setChecked(key == part.icon)
            b.setIcon(icons.icon(key, P.steel_light, 28))
            b.setIconSize(QSize(28, 28))
            b.setFixedSize(56, 52)
            b.setToolTip(text)
            b.setProperty("variant", "chip")
            b.clicked.connect(lambda _c=False, k=key: setattr(self, "icon_name", k))
            group.addButton(b)
            grid.addWidget(b, i // 7, i % 7)
        lay.addLayout(grid)
        lay.addWidget(label("CATEGORY", "Caption"))
        self.category = QLineEdit(part.category)
        self.category.setPlaceholderText("e.g. Fasteners")
        lay.addWidget(self.category)
        if categories:
            lay.addWidget(label("Used: " + ", ".join(categories), "Faint", wrap=True))
        ok = button("Save", "primary", self.accept)
        lay.addLayout(hbox(None, button("Cancel", "ghost", self.reject), ok))


# ----------------------------------------------------------------- the tab
class PlaceholderView(QWidget):
    """Sub-view text placeholder (used by the Testing mock-up views)."""

    def __init__(self, title: str, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        p = Panel(title)
        p.body.addWidget(label(text, "Muted", wrap=True))
        p.body.addStretch(1)
        lay.addWidget(p)


class OrderReceiveTab(QWidget):
    """Order · Receive · History (new) + Inventory · Quarantine (existing pages, passed in)."""

    shown = Signal()                     # tab or sub-view became visible -> the controller refreshes

    def __init__(self, inventory: QWidget | None = None, quarantine: QWidget | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(12)
        self.nav = SubNav(SUB_VIEWS)
        lay.addWidget(self.nav)
        self.stack = QStackedWidget()
        self.order = OrderView()
        self.receive = ReceiveView()
        self.history = HistoryView()
        self.inventory = inventory or PlaceholderView("Inventory", "Inventory management (existing page).")
        self.quarantine = quarantine or PlaceholderView("Quarantine", "Discrepancies and quarantine (existing page).")
        for w in (self.order, self.receive, self.history, self.inventory, self.quarantine):
            if hasattr(w, "root"):                       # existing Page: tighter margins inside the tab
                w.root.setContentsMargins(0, 0, 0, 0)
            self.stack.addWidget(w)
        lay.addWidget(self.stack, 1)
        self.nav.changed.connect(self.show_view)

    def show_view(self, i: int) -> None:
        self.nav.buttons[i].setChecked(True)
        self.stack.setCurrentIndex(i)
        w = self.stack.widget(i)
        if hasattr(w, "on_show"):
            w.on_show()

    def on_show(self) -> None:
        w = self.stack.currentWidget()
        if hasattr(w, "on_show"):
            w.on_show()
        self.shown.emit()
