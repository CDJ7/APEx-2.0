"""Live Room 101 map: the team's real map with the main path, zones, robot, route and blocked edges.

Draws the map the robot localises on (``room101_merged``, map frame = room frame) as the
background, then the layers from ``apex_bringup/maps/apex_lab`` - route graph (edges, blocked
edges in red), zones (drop-off, stations 1-3, dock) with their stop poses, the FlexBase keepout -
and the live job: robot (number = parts on board), its route, remembered blockages.

Same file the orchestrator routes on, so the HMI shows exactly what the robot will do.
"""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from apex_station.paths import ensure_apex_packages
from apex_station.ui import theme

ensure_apex_packages()

from apex_bringup.site import Site  # noqa: E402

ZONE_COLOURS = {"green": "#2ecc71", "blue": "#4f7dff", "red": "#ff5a5a", "magenta": "#e056e0", "grey": "#9aa5b1"}


def _read_pgm(path) -> tuple[int, int, bytes]:
    raw = path.read_bytes()
    parts, i = [], 0
    while len(parts) < 4:                       # magic, width, height, maxval (comments skipped)
        while raw[i:i + 1].isspace():
            i += 1
        if raw[i:i + 1] == b"#":
            while raw[i:i + 1] not in (b"\n", b""):
                i += 1
            continue
        j = i
        while not raw[j:j + 1].isspace():
            j += 1
        parts.append(raw[i:j])
        i = j
    if parts[0] != b"P5":
        raise ValueError("only binary PGM (P5) maps are supported here")
    w, h = int(parts[1]), int(parts[2])
    return w, h, raw[i + 1:i + 1 + w * h]


class RoomMapView(QWidget):
    def __init__(self, site: Site | None = None, parent: QWidget | None = None, margin: float = 0.6):
        super().__init__(parent)
        self.site = site or Site.load()
        self.status: dict[str, Any] = {}
        self.setMinimumSize(420, 260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        import yaml
        meta = yaml.safe_load(self.site.map_path.read_text())
        img = self.site.map_path.parent / meta["image"]
        w, h, data = _read_pgm(img)
        self._img_bytes = data
        self.image = QImage(self._img_bytes, w, h, w, QImage.Format_Grayscale8)
        res = float(meta["resolution"])
        ox, oy = float(meta["origin"][0]), float(meta["origin"][1])
        self.map_rect = QRectF(ox, oy, w * res, h * res)
        # view: the part of the room the path and zones use, plus a margin
        xs = [p[0] for p in self.site.nodes.values()] + [p[0] for z in self.site.zones.values() for p in z.polygon]
        ys = [p[1] for p in self.site.nodes.values()] + [p[1] for z in self.site.zones.values() for p in z.polygon]
        x0, x1 = max(min(xs) - margin, ox), min(max(xs) + margin, ox + w * res)
        y0, y1 = max(min(ys) - margin, oy), min(max(ys) + margin, oy + h * res)
        self.world = QRectF(x0, y0, x1 - x0, y1 - y0)

    def set_status(self, status: dict[str, Any]) -> None:
        self.status = status
        self.update()

    # ------------------------------------------------------------------ transforms
    def _scale(self) -> tuple[float, float, float]:
        s = min(self.width() / self.world.width(), self.height() / self.world.height())
        ox = (self.width() - self.world.width() * s) / 2
        oy = (self.height() - self.world.height() * s) / 2
        return s, ox, oy

    def to_px(self, x: float, y: float) -> QPointF:
        s, ox, oy = self._scale()
        return QPointF(ox + (x - self.world.left()) * s, oy + (self.world.bottom() - y) * s)

    def _poly(self, pts) -> QPolygonF:
        return QPolygonF([self.to_px(float(x), float(y)) for x, y in pts])

    def _goal(self, job: dict) -> tuple[float, float] | None:
        step, dest = job.get("step", ""), job.get("destination", "")
        name = {"NAV_TO_TRANSFER": "transfer", "FINAL_APPROACH": "transfer", "NAV_TO_DOCK": "dock",
                "NAV_TO_RETURN": "return_drop"}.get(step, dest)
        p = self.site.poses().get(name)
        return (p[0], p[1]) if p else None

    # ------------------------------------------------------------------ painting
    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.SURFACE))
        s, _, _ = self._scale()
        st = self.status or {}
        job, robot = st.get("job", {}), st.get("robot", {})

        # the map (dimmed so the layers stand out)
        tl = self.to_px(self.map_rect.left(), self.map_rect.bottom())
        br = self.to_px(self.map_rect.right(), self.map_rect.top())
        p.setOpacity(0.55)
        p.drawImage(QRectF(tl, br), self.image)
        p.setOpacity(1.0)
        # keepout (FlexBase)
        for k in self.site.keepout:
            p.setPen(QPen(QColor(theme.WARN), 1.5, Qt.DashLine))
            p.setBrush(QBrush(QColor(theme.WARN), Qt.BDiagPattern))
            p.drawPolygon(self._poly(k["polygon"]))
        # zones
        font = QFont(self.font().family(), max(7, int(s * 0.16)), QFont.Bold)
        p.setFont(font)
        for z in self.site.zones.values():
            col = QColor(ZONE_COLOURS.get(z.color, "#9aa5b1"))
            fill = QColor(col)
            fill.setAlpha(55)
            p.setPen(QPen(col, 1.5))
            p.setBrush(fill)
            p.drawPolygon(self._poly(z.polygon))
            if z.station_area:
                fill2 = QColor(col)
                fill2.setAlpha(170)
                p.setBrush(fill2)
                p.setPen(Qt.NoPen)
                p.drawPolygon(self._poly(z.station_area))
            c = self.to_px(z.stop[0], z.stop[1])
            p.setPen(QColor(col))
            p.drawText(QRectF(c.x() - 60, c.y() - 0.6 * s - 16, 120, 16), Qt.AlignCenter, z.label.split(" (")[0])
        # route graph (blocked edges red)
        blocked = set((job.get("blocked_edges") or {}).keys())
        for e, (a, b) in self.site.edges.items():
            pa, pb = self.site.nodes[a], self.site.nodes[b]
            bad = e in blocked
            p.setPen(QPen(QColor(theme.BAD if bad else "#13b5c8"), 3 if bad else 2,
                          Qt.SolidLine if self.site.edge_kind.get(e) == "loop" else Qt.DashDotLine))
            p.drawLine(self.to_px(*pa), self.to_px(*pb))
        # live route
        route = job.get("route_xy") or []
        if route:
            rp = QPainterPath(self.to_px(*route[0]))
            for x, y in route[1:]:
                rp.lineTo(self.to_px(x, y))
            g = self._goal(job)
            if g:
                rp.lineTo(self.to_px(*g))
            p.setPen(QPen(QColor(theme.ACCENT), 2.5, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawPath(rp)
        for x, y in job.get("blocked_xy") or []:
            c = self.to_px(x, y)
            p.setPen(QPen(QColor(theme.BAD), 3))
            d = 0.18 * s
            p.drawLine(c + QPointF(-d, -d), c + QPointF(d, d))
            p.drawLine(c + QPointF(-d, d), c + QPointF(d, -d))
        # robot
        if st.get("connected"):
            c = self.to_px(robot.get("x", 0.0), robot.get("y", 0.0))
            r = self.site.robot_radius * s
            col = QColor(theme.BAD if job.get("step") == "FAULT" else theme.OK)
            p.setPen(QPen(QColor("#0b0f14"), 2))
            p.setBrush(col)
            p.drawEllipse(c, r, r)
            yaw = robot.get("yaw", 0.0)
            p.setPen(QPen(QColor(theme.TEXT), 2.5))
            p.drawLine(c, c + QPointF(math.cos(yaw) * r * 1.4, -math.sin(yaw) * r * 1.4))
            counted = int(job.get("counted", 0))
            if counted:
                p.setPen(QColor("#0b0f14"))
                p.setFont(QFont(self.font().family(), max(7, int(r * 0.7)), QFont.Bold))
                p.drawText(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), Qt.AlignCenter, str(counted))
        else:
            p.setPen(QColor(theme.FAINT))
            p.setFont(QFont(self.font().family(), 12, QFont.Bold))
            p.drawText(self.rect(), Qt.AlignCenter, "orchestrator offline")
        p.end()


def make_map_view(link: Any = None) -> QWidget:
    """The map that matches the link's site: Room 101 (default) or the original lab.yaml loop."""
    site = getattr(link, "site", None)
    if site is not None and getattr(site, "name", "room101") == "lab":
        from apex_station.ui.map_view import LabMapView
        return LabMapView(site.site)
    return RoomMapView(site.site if site is not None and getattr(site, "name", "") == "room101" else None)
