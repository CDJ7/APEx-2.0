"""Station editor dialog (admin): add, move, rename, recolour and remove delivery stations on the Room 101 map.

Opened from Home's **Edit stations** button in admin mode. The map shows the room, the main path and the
zones; double-click where the robot should **stop** (add, or move the selected station). The dialog proposes
the whole station - junction on the main path, spur, approach, zone square, station mark - and shows every
check (0.20 m clearance round the robot's footprint, keepout, overlaps, route) before **Save** is allowed.
All file work is done by :class:`apex_station.core.site_editor.SiteEditor` (backups, undo, map never written).

A station with an open delivery cannot be moved, renamed or removed. Saved changes reach the job machine
only after a restart (the dialog offers it when it closes).
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
                               QVBoxLayout, QWidget)

from apex_station.core.site_editor import COLORS, EditError, Proposal, SiteEditor
from apex_station.ui.hmi.components import Panel, button, hbox, label
from apex_station.ui.hmi.map_canvas import MapCanvas
from apex_station.ui.hmi.order_receive import _dot_icon
from apex_station.ui.hmi.tokens import P, ZONE
from apex_station.ui.widgets import confirm, error


class StationEditorDialog(QDialog):
    """``open_orders(zone) -> int`` counts deliveries still open for a station (blocks move / rename / remove)."""

    saved = Signal(str)            # text of the change, after every successful save / undo

    def __init__(self, editor: SiteEditor, open_orders: Callable[[str], int],
                 after_save: Callable[[], None] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Edit stations · Room 101")
        self.ed, self.open_orders, self.after_save = editor, open_orders, after_save
        self.mode = ""                     # "" | "add" | "move"
        self.proposal: Proposal | None = None
        self.changed = False
        self.resize(1400, 860)

        self.map = MapCanvas(editor.site, overlays=False)
        self.map.pointClicked.connect(self._picked)
        self.hint = label("Select a station, or press Add station.", "Muted", wrap=True)
        left = Panel("Map · double-click where the robot should stop", "pin", padding=12)
        left.body.addWidget(self.map, 1)
        left.body.addWidget(self.hint)

        self.list = QListWidget()
        self.list.setObjectName("StationList")
        self.list.currentRowChanged.connect(self._selected)
        self.list.setMinimumHeight(150)
        self.b_add = button("Add station", "primary", self.start_add, "plus")
        self.b_move = button("Move", None, self.start_move, "pin")
        self.b_rename = button("Rename", None, self.rename, "edit")
        self.b_remove = button("Remove", "danger", self.remove, "trash")
        self.colour = QComboBox()
        for c in COLORS:
            self.colour.addItem(_dot_icon(ZONE.get(c, P.text_3)), c)
        self.colour.activated.connect(self.recolour)
        stations = Panel("Stations", "layers", [self.b_add], padding=12)
        stations.body.addWidget(self.list, 1)
        stations.body.addLayout(hbox(self.b_move, self.b_rename, self.b_remove))
        stations.body.addLayout(hbox(label("Colour", "Muted"), self.colour, 1))

        # proposal (add / move)
        self.p_name = QLineEdit()
        self.p_name.setPlaceholderText("Station name")
        self.p_name.textEdited.connect(self._reproposal)
        self.p_colour = QComboBox()
        for c in COLORS:
            self.p_colour.addItem(_dot_icon(ZONE.get(c, P.text_3)), c)
        self.p_colour.activated.connect(self._reproposal)
        self.p_checks = label("", None, wrap=True)
        self.p_checks.setTextFormat(Qt.RichText)
        self.b_save = button("Save", "primary", self.save, "check")
        self.b_cancel = button("Cancel", None, self.cancel_mode)
        self.prop_panel = Panel("New station", "plus", padding=12)
        self.prop_panel.body.addLayout(hbox(self.p_name, self.p_colour))
        self.prop_panel.body.addWidget(self.p_checks)
        self.prop_panel.body.addLayout(hbox(1, self.b_cancel, self.b_save))
        self.prop_panel.hide()

        self.history = QListWidget()
        self.b_undo = button("Undo last change", None, self.undo, "repeat")
        hist = Panel("Version history", "clock", [self.b_undo], padding=12)
        hist.body.addWidget(self.history, 1)
        hist.body.addWidget(label("Every save keeps a copy of route_graph.yaml, zones.yaml and station.yaml. "
                                  "The room map is never changed. New layouts are used after a restart.",
                                  "Muted", wrap=True))
        right = QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(stations, 2)
        right.addWidget(self.prop_panel)
        right.addWidget(hist, 1)
        right.addLayout(hbox(1, button("Close", None, self.accept)))
        rw = QWidget()
        rw.setLayout(right)
        rw.setFixedWidth(430)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(14)
        lay.addWidget(left, 1)
        lay.addWidget(rw)
        self.refresh()

    # ------------------------------------------------------------------ state
    def refresh(self, select: str | None = None) -> None:
        cur = select or self.current()
        self.list.blockSignals(True)
        self.list.clear()
        for s in self.ed.stations():
            n = self.open_orders(s.zone)
            it = QListWidgetItem(_dot_icon(ZONE.get(s.color, P.text_3)),
                                 f"{s.name}   ·   {s.zone}" + (f"   ·   {n} open deliver{'y' if n == 1 else 'ies'}"
                                                              if n else ""))
            it.setData(Qt.UserRole, s.zone)
            self.list.addItem(it)
            if s.zone == cur:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)
        self.history.clear()
        for v in self.ed.history()[:50]:
            self.history.addItem(f"{v.when}   {v.action}   {self.ed.name_of(v.zone) if v.zone in self.ed.site.zones else v.zone}")
        if not self.history.count():
            self.history.addItem("No changes yet")
        self.b_undo.setEnabled(bool(self.ed.history()))
        self.map.rebuild(self.ed.site)
        self._selected()

    def current(self) -> str | None:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _selected(self, *_a) -> None:
        z = self.current()
        busy = bool(z and self.open_orders(z))
        for b in (self.b_move, self.b_rename, self.b_remove):
            b.setEnabled(bool(z) and not busy and not self.mode)
            b.setToolTip("Finish the station's open deliveries first" if busy else "")
        self.colour.setEnabled(bool(z) and not self.mode)
        self.b_add.setEnabled(not self.mode)
        if z:
            zone = self.ed.site.zones[z]
            self.colour.setCurrentText(zone.color)
            if not self.mode:
                self.map.set_pick(zone.stop[:2])

    def _blocked(self, zone: str, what: str) -> bool:
        n = self.open_orders(zone)
        if n:
            error(self, f"Cannot {what}", f"{self.ed.name_of(zone)} has {n} open deliver{'y' if n == 1 else 'ies'}. "
                  "Finish or cancel them first.")
        return bool(n)

    # ------------------------------------------------------------------ add / move
    def start_add(self) -> None:
        zone, num = self.ed.next_zone()
        self.mode, self.proposal = "add", None
        self.prop_panel.title.setText("NEW STATION")
        self.p_name.setText(f"Station {num}")
        used = {z.color for z in self.ed.site.zones.values()}
        self.p_colour.setCurrentText(next((c for c in COLORS if c not in used), "grey"))
        self.p_checks.setText("Double-click the map where the robot should stop. It must be 0.6-3 m off the main "
                              "path, on free floor, with 0.39 m clear round the robot's centre.")
        self.b_save.setEnabled(False)
        self.prop_panel.show()
        self.hint.setText("Adding: double-click where the robot should stop.")
        self._selected()

    def start_move(self) -> None:
        z = self.current()
        if not z or self._blocked(z, "move"):
            return
        self.mode, self.proposal = "move", None
        self.prop_panel.title.setText(f"MOVE {self.ed.name_of(z).upper()}")
        self.p_name.setText(self.ed.name_of(z))
        self.p_colour.setCurrentText(self.ed.site.zones[z].color)
        self.p_checks.setText("Double-click the new stop point.")
        self.b_save.setEnabled(False)
        self.prop_panel.show()
        self.hint.setText(f"Moving {self.ed.name_of(z)}: double-click the new stop point.")
        self._selected()

    def cancel_mode(self) -> None:
        self.mode, self.proposal = "", None
        self.prop_panel.hide()
        self.map.set_preview([])
        self.hint.setText("Select a station, or press Add station.")
        self._selected()

    def _picked(self, x: float, y: float) -> None:
        if not self.mode:
            return
        self._last_xy = (x, y)
        self._reproposal()

    def _reproposal(self, *_a) -> None:
        if not self.mode or not hasattr(self, "_last_xy"):
            return
        zone = self.current() if self.mode == "move" else None
        try:
            p = self.ed.propose(*self._last_xy, zone=zone, name=self.p_name.text().strip() or None,
                                color=self.p_colour.currentText())
        except EditError as exc:
            self.p_checks.setText(f"<span style='color:{P.alarm}'>{exc}</span>")
            return
        self.proposal = p
        self.map.set_pick(p.stop[:2])
        self.map.set_preview(p.shapes(ZONE.get(p.color, P.accent), P.alarm))
        rows = [f"<span style='color:{P.alarm}'>✕ {t}</span>" for t in p.issues]
        rows += [f"<span style='color:{P.text_2}'>{t}</span>" for t in p.notes]
        if p.ok:
            rows.insert(0, f"<span style='color:{P.ok}'>✓ All checks pass</span>")
        self.p_checks.setText("<br>".join(rows))
        self.b_save.setEnabled(p.ok)

    def save(self) -> None:
        p = self.proposal
        if not p or not p.ok:
            return
        try:
            v = self.ed.add(p) if self.mode == "add" else self.ed.move(p)
        except EditError as exc:
            error(self, "Not saved", str(exc))
            return
        self._done(f"{p.name}: {v.action} saved", p.zone)
        self.cancel_mode()

    # ------------------------------------------------------------------ other edits
    def rename(self) -> None:
        z = self.current()
        if not z or self._blocked(z, "rename"):
            return
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "Rename station", "New name:", text=self.ed.name_of(z))
        if not ok or not name.strip() or name.strip() == self.ed.name_of(z):
            return
        try:
            self.ed.rename(z, name)
        except EditError as exc:
            error(self, "Not renamed", str(exc))
            return
        self._done(f"Renamed to {name.strip()}", z)

    def recolour(self, *_a) -> None:
        z = self.current()
        c = self.colour.currentText()
        if not z or c == self.ed.site.zones[z].color:
            return
        try:
            self.ed.recolour(z, c)
        except EditError as exc:
            error(self, "Not changed", str(exc))
            return
        self._done(f"{self.ed.name_of(z)} is now {c}", z)

    def remove(self) -> None:
        z = self.current()
        if not z or self._blocked(z, "remove"):
            return
        name = self.ed.name_of(z)
        if not confirm(self, "Remove station", f"Remove <b>{name}</b>? Its zone, spur and destination are deleted "
                       "(a copy is kept in the version history - Undo puts it back)."):
            return
        try:
            self.ed.remove(z)
        except EditError as exc:
            error(self, "Not removed", str(exc))
            return
        self._done(f"{name} removed", None)

    def undo(self) -> None:
        h = self.ed.history()
        if not h or not confirm(self, "Undo", f"Undo the last change ({h[0].action} {h[0].zone}, {h[0].when})?",
                                danger=False):
            return
        try:
            v = self.ed.undo()
        except EditError as exc:
            error(self, "Undo failed", str(exc))
            return
        self._done(f"Undone: {v.action} {v.zone}", None)

    def _done(self, text: str, select: str | None) -> None:
        self.changed = True
        self.refresh(select)
        if self.after_save:
            self.after_save()
        self.saved.emit(text)


__all__ = ["StationEditorDialog"]
