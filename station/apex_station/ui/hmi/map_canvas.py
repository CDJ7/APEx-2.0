"""Home / Testing map: a clean vector drawing of Room 101 with the live robot, path, obstacles and reroutes.

Built on ``QGraphicsView`` (GPU-friendly, smooth pan / zoom, items move without repainting the map):

* **static layers** (built once): floor, 1 m grid, furniture, CAD walls, FlexBase keepout with label,
  zones in their drawing colours, route graph (edges + junctions);
* **live layers** (cheap updates from the status snapshot): planned path, robot (heading wedge, scaled to its
  real 0.38 m footprint with a minimum on-screen size), blocked edges with reason tags, detected obstacles
  (person / moving / static / unclassified), a short-lived reroute marker;
* **overlays** (child widgets of the viewport, never scaled): reroute banner with history, legend, zoom tools,
  layer toggles.

Scene units are metres in the map frame; the view flips y so +y is up. Labels ignore the view transform so
they stay crisp and upright at any zoom. Geometry comes from :mod:`map_geometry` (original files read only).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF, QTransform,
)
from PySide6.QtWidgets import (
    QFrame, QGraphicsEllipseItem, QGraphicsItem, QGraphicsItemGroup, QGraphicsPathItem, QGraphicsScene,
    QGraphicsSimpleTextItem, QGraphicsView, QHBoxLayout, QLabel, QVBoxLayout, QWidget,
)

from apex_station.paths import ensure_apex_packages
from apex_station.ui.hmi import icons
from apex_station.ui.hmi.components import Swatch, button, icon_label, label
from apex_station.ui.hmi.map_geometry import load_geometry
from apex_station.ui.hmi.tokens import P, ZONE, alpha, rgba, ui_font

ensure_apex_packages()

from apex_bringup.site import Site  # noqa: E402

OBSTACLE_STYLE = {            # kind -> (icon, colour, caption)
    "person": ("person", P.warn, "Person"),
    "moving": ("obstacle", P.warn, "Moving object"),
    "static": ("obstacle", P.steel_light, "Static object"),
    "unclassified": ("obstacle", P.text_2, "Object (not classified)"),
}

Z_FLOOR, Z_GRID, Z_FURN, Z_WALL, Z_KEEPOUT, Z_ZONE, Z_GRAPH, Z_BLOCKED, Z_PATH, Z_OBST, Z_ROBOT, Z_LABEL, Z_MARK = (
    range(13))


@dataclass
class RerouteNote:
    time: str
    text: str
    at: tuple[float, float] | None = None


def _rects_path(rects: Iterable[tuple[float, float, float, float]]) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.WindingFill)
    for x0, y0, x1, y1 in rects:
        path.addRect(QRectF(x0, y0, x1 - x0, y1 - y0))
    return path.simplified()


def _poly(pts) -> QPolygonF:
    return QPolygonF([QPointF(float(x), float(y)) for x, y in pts])


def _cosmetic(color: str | QColor, width: float, style: Qt.PenStyle = Qt.SolidLine) -> QPen:
    pen = QPen(QColor(color), width, style)
    pen.setCosmetic(True)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def _soft(color: str, width_m: float) -> QPen:
    """A pen in metres with round joins: softens the stair steps of grid-derived shapes."""
    pen = QPen(QColor(color), width_m)
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCapStyle(Qt.RoundCap)
    return pen


class _Text(QGraphicsSimpleTextItem):
    """Upright, unscaled label anchored at a map point (``align`` = centre / left / right)."""

    def __init__(self, text: str, at: tuple[float, float], color: str = P.text_2, size: float = 8.5,
                 weight: QFont.Weight = QFont.Medium, align: str = "center", dy: float = 0.0):
        super().__init__(text)
        self.setFont(ui_font(size, weight))
        self.setBrush(QColor(color))
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        self.setPos(QPointF(*at))
        br = self.boundingRect()
        dx = {"center": -br.width() / 2, "left": 0.0, "right": -br.width()}[align]
        self.setTransform(QTransform.fromTranslate(dx, -br.height() / 2 + dy))
        self.setZValue(Z_LABEL)


class _Tag(QGraphicsItem):
    """Rounded label chip with an icon (zone names, blocked-edge reasons, obstacle kinds). Unscaled."""

    def __init__(self, text: str, at: tuple[float, float], color: str, icon_name: str | None = None,
                 fill: str = P.surface, offset: tuple[float, float] = (0, -18)):
        super().__init__()
        self.text, self.color, self.icon_name, self.fill = text, QColor(color), icon_name, QColor(fill)
        self.font = ui_font(8.5, QFont.DemiBold)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        self.setPos(QPointF(*at))
        self.offset = QPointF(*offset)
        self.setZValue(Z_LABEL)
        from PySide6.QtGui import QFontMetricsF
        fm = QFontMetricsF(self.font)
        self.w = fm.horizontalAdvance(text) + 16 + (16 if icon_name else 0)
        self.h = fm.height() + 6

    def boundingRect(self) -> QRectF:  # noqa: N802
        return QRectF(self.offset.x() - self.w / 2 - 2, self.offset.y() - self.h / 2 - 2, self.w + 4, self.h + 4)

    def paint(self, p: QPainter, _o, _w=None) -> None:
        r = QRectF(self.offset.x() - self.w / 2, self.offset.y() - self.h / 2, self.w, self.h)
        p.setRenderHint(QPainter.Antialiasing)
        fill = QColor(self.fill)
        fill.setAlphaF(0.92)
        p.setBrush(fill)
        p.setPen(QPen(alpha(self.color.name(), 0.55), 1))
        p.drawRoundedRect(r, self.h / 2, self.h / 2)
        x = r.x() + 8
        if self.icon_name:
            p.drawPixmap(QPointF(x, r.center().y() - 6.5), icons.pixmap(self.icon_name, self.color.name(), 13))
            x += 16
        p.setFont(self.font)
        p.setPen(self.color if self.color.name() != QColor(P.steel_light).name() else QColor(P.text))
        p.drawText(QRectF(x, r.y(), r.right() - x - 6, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text)


class _Robot(QGraphicsItem):
    """TurtleBot 4 top view: footprint circle, heading wedge, soft accent glow. Real size with a minimum."""

    def __init__(self, radius: float = 0.19):
        super().__init__()
        self.r = radius
        self.parts = 0
        self.setZValue(Z_ROBOT)

    def boundingRect(self) -> QRectF:  # noqa: N802
        r = self.r * 2.2
        return QRectF(-r, -r, 2 * r, 2 * r)

    def paint(self, p: QPainter, _o, _w=None) -> None:
        p.setRenderHint(QPainter.Antialiasing)
        w = p.worldTransform()
        scale = math.hypot(w.m11(), w.m12())                   # rotation-proof (m11 alone is 0 at 90°)
        r = max(self.r, 9.0 / max(scale, 1.0))                 # >= 9 px on screen
        glow = QColor(P.robot)
        glow.setAlphaF(0.18)
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(0, 0), r * 1.9, r * 1.9)
        p.setBrush(QColor(P.robot))
        p.setPen(_cosmetic("#d6ecff", 1.4))
        p.drawEllipse(QPointF(0, 0), r, r)
        wedge = QPainterPath(QPointF(r * 0.82, 0))
        wedge.lineTo(QPointF(-r * 0.25, r * 0.48))
        wedge.lineTo(QPointF(-r * 0.25, -r * 0.48))
        wedge.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawPath(wedge)


class MapCanvas(QGraphicsView):
    """The live map. Feed it with ``set_robot``, ``set_path``, ``set_blocked``, ``set_obstacles``,
    ``show_reroute``; all are cheap and safe to call from GUI-thread status updates."""

    pointClicked = Signal(float, float)           # map metres (Testing: goals, start pose, obstacles)

    def __init__(self, site: Site | None = None, parent: QWidget | None = None, overlays: bool = True):
        super().__init__(parent)
        self.site = site or Site.load()
        self.geom = load_geometry()
        self.setScene(QGraphicsScene(self))
        self.scene().setItemIndexMethod(QGraphicsScene.NoIndex)     # few, mostly static items
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setFrameShape(QFrame.NoFrame)
        self.setBackgroundBrush(QColor(P.map_bg))
        self.setStyleSheet(f"QGraphicsView {{ background: {P.map_bg}; border: none; }}")
        self._layers: dict[str, list[QGraphicsItem]] = {}
        self._blocked_items: list[QGraphicsItem] = []
        self._obstacle_items: list[QGraphicsItem] = []
        self._marker: list[QGraphicsItem] = []
        self.history: list[RerouteNote] = []
        self._zoom_anim: QVariantAnimation | None = None
        self._build_static()
        self.path_item = QGraphicsPathItem()
        self.path_item.setZValue(Z_PATH)
        self.path_glow = QGraphicsPathItem()
        self.path_glow.setZValue(Z_PATH - 0.1)
        for it in (self.path_glow, self.path_item):
            self.scene().addItem(it)
        self.goal_item = QGraphicsEllipseItem()
        self.goal_item.setZValue(Z_PATH)
        self.scene().addItem(self.goal_item)
        self.robot = _Robot(self.site.robot_radius)
        self.scene().addItem(self.robot)
        self.robot.setVisible(False)
        b = self.geom.bounds
        self.scene().setSceneRect(QRectF(b[0] - 2, b[1] - 2, b[2] - b[0] + 4, b[3] - b[1] + 4))
        self.overlay = _Overlays(self) if overlays else None
        self._fit_rect = QRectF(b[0], b[1], b[2] - b[0], b[3] - b[1])

    # ------------------------------------------------------------------ static drawing
    def _add(self, layer: str, item: QGraphicsItem, z: float) -> QGraphicsItem:
        item.setZValue(z)
        self.scene().addItem(item)
        self._layers.setdefault(layer, []).append(item)
        return item

    def _build_static(self) -> None:
        g, s = self.geom, self.site
        floor = QGraphicsPathItem(_rects_path(g.floor))
        floor.setBrush(QColor(P.map_floor))
        floor.setPen(Qt.NoPen)
        self._add("base", floor, Z_FLOOR)
        grid = QPainterPath()
        x0, y0, x1, y1 = g.bounds
        for x in range(math.ceil(x0), math.floor(x1) + 1):
            grid.moveTo(x, y0)
            grid.lineTo(x, y1)
        for y in range(math.ceil(y0), math.floor(y1) + 1):
            grid.moveTo(x0, y)
            grid.lineTo(x1, y)
        gi = QGraphicsPathItem(grid)
        gi.setPen(_cosmetic(P.map_grid, 1))
        self._add("grid", gi, Z_GRID)
        furn = QGraphicsPathItem(_rects_path(g.furniture))
        furn.setBrush(QColor(P.map_furniture))
        furn.setPen(_cosmetic(P.map_furniture_edge, 0.8))
        furn.setOpacity(0.75)                                    # context only - quieter than walls / zones
        self._add("base", furn, Z_FURN)
        walls = QGraphicsPathItem(_rects_path(g.walls))
        walls.setBrush(QColor(P.map_wall))
        walls.setPen(_soft(P.map_wall, 0.05))
        self._add("base", walls, Z_WALL)
        # FlexBase keepout (hatched, warm neutral) + label
        for k in s.keepout:
            poly = QGraphicsPathItem()
            path = QPainterPath()
            path.addPolygon(_poly(k["polygon"]))
            path.closeSubpath()
            poly.setPath(path)
            brush = QBrush(alpha(P.warn, 0.18), Qt.BDiagPattern)
            brush.setTransform(QTransform.fromScale(0.02, 0.02))
            poly.setBrush(brush)
            poly.setPen(_cosmetic(alpha(P.warn, 0.45), 1.2, Qt.DashLine))
            self._add("base", poly, Z_KEEPOUT)
        for lab in s.params.get("labels", []):
            big = "FlexBase" in lab["text"]
            self._add("labels", _Text("FlexBase · KUKA cell" if big else lab["text"].replace("island block", "Island"),
                                      tuple(lab["at"]), P.text if big else P.text_3, 9 if big else 8,
                                      QFont.DemiBold if big else QFont.Normal), Z_LABEL)
        # zones
        for z in s.zones.values():
            col = ZONE.get(z.color, ZONE["grey"])
            path = QPainterPath()
            path.addPolygon(_poly(z.polygon))
            path.closeSubpath()
            it = QGraphicsPathItem(path)
            it.setBrush(alpha(col, 0.16))
            it.setPen(_cosmetic(alpha(col, 0.85), 1.6))
            self._add("zones", it, Z_ZONE)
            if z.station_area:
                pa = QPainterPath()
                pa.addPolygon(_poly(z.station_area))
                pa.closeSubpath()
                area = QGraphicsPathItem(pa)
                area.setBrush(alpha(col, 0.55))
                area.setPen(Qt.NoPen)
                self._add("zones", area, Z_ZONE)
            cx = sum(p[0] for p in z.polygon) / len(z.polygon)
            ymax = max(p[1] for p in z.polygon)
            ymin = min(p[1] for p in z.polygon)
            name = z.label.split(" (")[0]
            above = ymax < 9.0 and z.kind != "station" or ymin < 1.5
            at = (cx, ymax) if not (z.name == "station_1") else (cx, ymin)
            self._add("zones", _Tag(name, at, col, None, P.surface, (0, -14) if at[1] == ymax else (0, 14)),
                      Z_LABEL)
            sx, sy, syaw = z.stop
            arrow = QPainterPath(QPointF(sx, sy))
            arrow.lineTo(QPointF(sx + 0.28 * math.cos(syaw), sy + 0.28 * math.sin(syaw)))
            ai = QGraphicsPathItem(arrow)
            ai.setPen(_cosmetic(alpha(col, 0.9), 1.4))
            self._add("zones", ai, Z_ZONE + 0.1)
            dot = QGraphicsEllipseItem(sx - 0.06, sy - 0.06, 0.12, 0.12)
            dot.setBrush(QColor(col))
            dot.setPen(Qt.NoPen)
            self._add("zones", dot, Z_ZONE + 0.1)
        # route graph
        graph = QPainterPath()
        self._edge_paths: dict[str, QPainterPath] = {}
        for eid, (a, b) in s.edges.items():
            pa, pb = s.nodes[a], s.nodes[b]
            ep = QPainterPath(QPointF(*pa))
            ep.lineTo(QPointF(*pb))
            self._edge_paths[eid] = ep
            graph.addPath(ep)
        gi = QGraphicsPathItem(graph)
        gi.setPen(_cosmetic(P.map_route, 3.0))
        self._add("graph", gi, Z_GRAPH)
        for n, (x, y) in s.nodes.items():
            d = QGraphicsEllipseItem(x - 0.07, y - 0.07, 0.14, 0.14)
            d.setBrush(QColor(P.map_route).lighter(140))
            d.setPen(Qt.NoPen)
            self._add("graph", d, Z_GRAPH + 0.1)

    # ------------------------------------------------------------------ live layers
    def set_robot(self, x: float, y: float, yaw: float, visible: bool = True) -> None:
        self.robot.setVisible(visible)
        self.robot.setPos(x, y)
        self.robot.setRotation(math.degrees(yaw))

    def set_path(self, pts: list[tuple[float, float]], goal: tuple[float, float] | None = None) -> None:
        path = QPainterPath()
        if len(pts) >= 2:
            path.moveTo(QPointF(*pts[0]))
            for pt in pts[1:]:
                path.lineTo(QPointF(*pt))
        self.path_item.setPath(path)
        self.path_item.setPen(_cosmetic(P.accent, 3.2))
        self.path_glow.setPath(path)
        self.path_glow.setPen(_cosmetic(alpha(P.accent, 0.22), 10))
        g = goal or (pts[-1] if pts else None)
        if g:
            self.goal_item.setRect(g[0] - 0.12, g[1] - 0.12, 0.24, 0.24)
            self.goal_item.setPen(_cosmetic(P.accent, 2))
            self.goal_item.setBrush(alpha(P.accent, 0.25))
        self.goal_item.setVisible(bool(g))

    def set_blocked(self, blocked: dict[str, str]) -> None:
        """``{edge_id: reason}`` -> red dashed edge, a cross in its middle and a reason tag."""
        for it in self._blocked_items:
            self.scene().removeItem(it)
        self._blocked_items = []
        for eid, reason in blocked.items():
            ep = self._edge_paths.get(eid)
            if ep is None:
                continue
            it = QGraphicsPathItem(ep)
            it.setPen(_cosmetic(P.alarm, 3.4, Qt.DashLine))
            it.setZValue(Z_BLOCKED)
            self.scene().addItem(it)
            mid = ep.pointAtPercent(0.5)
            tag = _Tag(f"Blocked · {reason}", (mid.x(), mid.y()), P.alarm, "x", P.surface, (0, -42))
            self.scene().addItem(tag)
            self._blocked_items += [it, tag]

    def set_obstacles(self, obstacles: list[dict[str, Any]]) -> None:
        """Each ``{"x", "y", "kind": person|moving|static|unclassified, "size": (w, h) m}``."""
        for it in self._obstacle_items:
            self.scene().removeItem(it)
        self._obstacle_items = []
        for ob in obstacles:
            ic, col, cap = OBSTACLE_STYLE.get(ob.get("kind", "unclassified"), OBSTACLE_STYLE["unclassified"])
            w, h = ob.get("size", (0.4, 0.4))
            if ob.get("kind") == "person":
                body = QGraphicsEllipseItem(ob["x"] - 0.22, ob["y"] - 0.22, 0.44, 0.44)
            else:
                body = QGraphicsPathItem()
                pp = QPainterPath()
                pp.addRoundedRect(QRectF(ob["x"] - w / 2, ob["y"] - h / 2, w, h), 0.04, 0.04)
                body.setPath(pp)
            body.setBrush(alpha(col, 0.35))
            body.setPen(_cosmetic(col, 1.6))
            body.setZValue(Z_OBST)
            tag = _Tag(ob.get("label", cap), (ob["x"], ob["y"]), col, ic, P.surface, (0, 40))
            for it in (body, tag):
                self.scene().addItem(it)
            self._obstacle_items += [body, tag]

    def show_reroute(self, text: str, at: tuple[float, float] | None = None, time_str: str = "") -> None:
        """Banner + a fading ring at the blockage; the note goes into the reroute history."""
        self.history.insert(0, RerouteNote(time_str, text, at))
        del self.history[20:]
        if self.overlay:
            self.overlay.banner.show_note(text, time_str, len(self.history))
        for it in self._marker:
            self.scene().removeItem(it)
        self._marker = []
        if at:
            ring = QGraphicsEllipseItem(at[0] - 0.45, at[1] - 0.45, 0.9, 0.9)
            ring.setPen(_cosmetic(P.alarm, 2))
            ring.setBrush(alpha(P.alarm, 0.10))
            ring.setZValue(Z_MARK)
            self.scene().addItem(ring)
            self._marker = [ring]

    def clear_reroute(self) -> None:
        """The blockage has cleared: remove the ring and hide the banner (the note stays in the history)."""
        for it in self._marker:
            self.scene().removeItem(it)
        self._marker = []
        if self.overlay:
            self.overlay.banner.hide()

    # ------------------------------------------------------------------ Testing / station editor layers
    STOP_FORWARD = [(0.39, 0.25), (0.39, -0.25), (-0.10, -0.25), (-0.10, 0.25)]   # nav2_room101.yaml StopZone
    SLOW_RADIUS = 0.60                                                             # SlowZone [PROPOSED]

    def set_pick(self, xy: tuple[float, float] | None) -> None:
        """Crosshair at the point picked by a double-click (None = hide)."""
        for it in getattr(self, "_pick_items", []):
            self.scene().removeItem(it)
        self._pick_items = []
        if xy is None:
            return
        x, y = xy
        cross = QPainterPath(QPointF(x - 0.25, y))
        cross.lineTo(QPointF(x + 0.25, y))
        cross.moveTo(QPointF(x, y - 0.25))
        cross.lineTo(QPointF(x, y + 0.25))
        c = QGraphicsPathItem(cross)
        c.setPen(_cosmetic(P.text, 1.4))
        ring = QGraphicsEllipseItem(x - 0.12, y - 0.12, 0.24, 0.24)
        ring.setPen(_cosmetic(P.text, 1.4))
        for it in (c, ring):
            it.setZValue(Z_MARK)
            self.scene().addItem(it)
            self._pick_items.append(it)

    def set_safety_zones(self, pose: tuple[float, float, float] | None) -> None:
        """Simulation overlay: the configured stop box (ahead) and slow circle round the robot."""
        for it in getattr(self, "_zone_items", []):
            self.scene().removeItem(it)
        self._zone_items = []
        if pose is None:
            return
        x, y, yaw = pose
        c, s = math.cos(yaw), math.sin(yaw)
        slow = QGraphicsEllipseItem(x - self.SLOW_RADIUS, y - self.SLOW_RADIUS, 2 * self.SLOW_RADIUS,
                                    2 * self.SLOW_RADIUS)
        slow.setPen(_cosmetic(alpha(P.warn, 0.7), 1.2, Qt.DashLine))
        slow.setBrush(alpha(P.warn, 0.05))
        stop = QGraphicsPathItem()
        pp = QPainterPath()
        pp.addPolygon(_poly([(x + px * c - py * s, y + px * s + py * c) for px, py in self.STOP_FORWARD]))
        pp.closeSubpath()
        stop.setPath(pp)
        stop.setPen(_cosmetic(alpha(P.alarm, 0.85), 1.3))
        stop.setBrush(alpha(P.alarm, 0.10))
        for it in (slow, stop):
            it.setZValue(Z_PATH - 0.2)
            self.scene().addItem(it)
            self._zone_items.append(it)

    def set_preview(self, shapes: list[dict[str, Any]]) -> None:
        """Station editor preview: ``{"kind": poly|line|dot, "pts": [...], "color", "dashed", "fill"}``."""
        for it in getattr(self, "_preview_items", []):
            self.scene().removeItem(it)
        self._preview_items = []
        for sh in shapes:
            col = sh.get("color", P.accent)
            pen = _cosmetic(col, sh.get("width", 2.0), Qt.DashLine if sh.get("dashed") else Qt.SolidLine)
            pts = sh["pts"]
            if sh["kind"] == "dot":
                r = sh.get("r", 0.08)
                it = QGraphicsEllipseItem(pts[0][0] - r, pts[0][1] - r, 2 * r, 2 * r)
                it.setBrush(QColor(col))
                it.setPen(Qt.NoPen)
            else:
                path = QPainterPath()
                if sh["kind"] == "poly":
                    path.addPolygon(_poly(pts))
                    path.closeSubpath()
                else:
                    path.moveTo(QPointF(*pts[0]))
                    for q in pts[1:]:
                        path.lineTo(QPointF(*q))
                it = QGraphicsPathItem(path)
                it.setPen(pen)
                if sh.get("fill"):
                    it.setBrush(alpha(col, sh["fill"]))
            it.setZValue(Z_MARK - 0.5)
            self.scene().addItem(it)
            self._preview_items.append(it)
        for sh in shapes:
            if sh.get("label"):
                tag = _Tag(sh["label"], tuple(sh["pts"][0]), sh.get("color", P.accent), None, P.surface, (0, -16))
                tag.setZValue(Z_LABEL)
                self.scene().addItem(tag)
                self._preview_items.append(tag)

    def rebuild(self, site: Site) -> None:
        """Redraw the static layers for a changed site (station editor); live layers stay."""
        hidden = {k for k, items in self._layers.items() if items and not items[0].isVisible()}
        for items in self._layers.values():
            for it in items:
                self.scene().removeItem(it)
        self._layers = {}
        self.site = site
        self._build_static()
        for k in hidden:
            self.set_layer_visible(k, False)
        if self.overlay is not None and hasattr(self.overlay, "rebuild_legend"):
            self.overlay.rebuild_legend()

    def set_layer_visible(self, layer: str, on: bool) -> None:
        for it in self._layers.get(layer, []):
            it.setVisible(on)
        if layer == "path":
            self.path_item.setVisible(on)
            self.path_glow.setVisible(on)
            self.goal_item.setVisible(on)

    # ------------------------------------------------------------------ view
    def fit(self, rect: QRectF | None = None) -> None:
        r = rect or self._fit_rect
        self.resetTransform()
        vw, vh = max(self.viewport().width(), 10), max(self.viewport().height(), 10)
        s = min(vw / r.width(), vh / r.height()) * 0.97
        self.setTransform(QTransform.fromScale(s, -s))
        self.centerOn(r.center())

    def zoom(self, factor: float, animate: bool = True) -> None:
        if not animate:
            self.scale(factor, factor)
            return
        if self._zoom_anim:
            self._zoom_anim.stop()
        anim = QVariantAnimation(self)
        anim.setDuration(160)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.setStartValue(1.0)
        anim.setEndValue(factor)
        state = {"last": 1.0}

        def step(v) -> None:
            f = float(v) / state["last"]
            state["last"] = float(v)
            self.scale(f, f)

        anim.valueChanged.connect(step)
        anim.start()
        self._zoom_anim = anim

    def wheelEvent(self, e) -> None:  # noqa: N802
        f = 1.0015 ** e.angleDelta().y()
        s = abs(self.transform().m11())
        if (s < 15 and f < 1) or (s > 600 and f > 1):
            return
        self.scale(f, f)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        if not getattr(self, "_fitted", False) or self.width() != getattr(self, "_last_w", 0):
            self.fit()
            self._fitted = True
            self._last_w = self.width()
        if self.overlay:
            self.overlay.place()

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        pt = self.mapToScene(e.position().toPoint())
        self.pointClicked.emit(pt.x(), pt.y())


class _Banner(QFrame):
    """Reroute explanation at the top-left of the map, with a History button."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setStyleSheet(f"_Banner {{ background: {rgba(P.surface, .94)}; border: 1px solid {rgba(P.alarm, .45)};"
                           f" border-left: 3px solid {P.alarm}; border-radius: 8px; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 8, 8)
        lay.setSpacing(10)
        lay.addWidget(icon_label("route", P.alarm, 18))
        col = QVBoxLayout()
        col.setSpacing(1)
        self.title = label("REROUTE", "Caption")
        self.text = QLabel()
        self.text.setFont(ui_font(10, QFont.Medium))
        self.text.setWordWrap(True)
        col.addWidget(self.title)
        col.addWidget(self.text)
        lay.addLayout(col, 1)
        self.hist = button("History", "ghost", None, "history")
        lay.addWidget(self.hist)
        self.close_btn = button("", "ghost", self.hide, "x")
        self.close_btn.setFixedWidth(30)
        lay.addWidget(self.close_btn)
        self.hide()

    def show_note(self, text: str, time_str: str, count: int) -> None:
        self.title.setText(f"REROUTE  ·  {time_str}" if time_str else "REROUTE")
        self.text.setText(text)
        self.hist.setText(f"History ({count})")
        self.setFixedWidth(min(640, max(380, self.parent().width() - 360)))
        self.fit_height()
        self.show()


def _fit_height(self) -> None:
    """Height for the wrapped message at the banner's current width (layouts don't do this for overlays)."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QFontMetrics
    fixed = 12 + 18 + 10 + self.hist.sizeHint().width() + 10 + 30 + 8 + 10
    avail = max(120, self.width() - fixed)
    fm = QFontMetrics(self.text.font())
    h = fm.boundingRect(QRect(0, 0, avail, 2000), int(Qt.TextWordWrap), self.text.text()).height()
    self.text.setFixedHeight(h)
    self.setFixedHeight(h + self.title.sizeHint().height() + 1 + 16 + 2)


_Banner.fit_height = _fit_height


class _Legend(QFrame):
    def __init__(self, parent: QWidget, site: Site):
        super().__init__(parent)
        self.setStyleSheet(f"_Legend {{ background: {rgba(P.surface, .92)}; border: 1px solid {P.border};"
                           " border-radius: 8px; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(12)
        for z in site.zones.values():
            row = QHBoxLayout()
            row.setSpacing(5)
            row.addWidget(Swatch(ZONE.get(z.color, ZONE["grey"]), 9))
            row.addWidget(label(z.label.split(" (")[0], "Faint"))
            lay.addLayout(row)
        for col, text in ((P.accent, "Robot path"), (P.alarm, "Blocked")):
            row = QHBoxLayout()
            row.setSpacing(5)
            line = QFrame()
            line.setFixedSize(16, 3)
            line.setStyleSheet(f"background: {col}; border-radius: 1px;")
            row.addWidget(line)
            row.addWidget(label(text, "Faint"))
            lay.addLayout(row)


class _Overlays:
    """Floating controls over the map viewport (not scaled with it)."""

    def __init__(self, view: MapCanvas):
        self.view = view
        vp = view.viewport()
        self.banner = _Banner(vp)
        self.banner.hist.clicked.connect(self.show_history)
        self.legend = _Legend(vp, view.site)
        self.tools = QFrame(vp)
        self.tools.setStyleSheet(f"QFrame {{ background: {rgba(P.surface, .92)}; border: 1px solid {P.border};"
                                 " border-radius: 8px; }")
        tl = QVBoxLayout(self.tools)
        tl.setContentsMargins(3, 3, 3, 3)
        tl.setSpacing(2)
        for name, tip, slot in (("plus", "Zoom in", lambda: view.zoom(1.35)), ("minus", "Zoom out",
                                lambda: view.zoom(1 / 1.35)), ("fit", "Fit the room", view.fit)):
            b = button("", "ghost", slot, name, tip)
            b.setFixedSize(32, 30)
            b.setStyleSheet("padding: 0; border: none;")
            tl.addWidget(b)
        self.layers = QFrame(vp)
        self.layers.setStyleSheet(f"QFrame {{ background: {rgba(P.surface, .92)}; border: 1px solid {P.border};"
                                  " border-radius: 8px; }")
        ll = QHBoxLayout(self.layers)
        ll.setContentsMargins(4, 3, 4, 3)
        ll.setSpacing(2)
        ll.addWidget(icon_label("layers", P.text_3, 16))
        self.layer_buttons = {}
        for key, text in (("path", "Path"), ("graph", "Route graph"), ("zones", "Zones"), ("labels", "Labels")):
            b = button(text, "seg", checkable=True)
            b.setChecked(True)
            b.toggled.connect(lambda on, k=key: view.set_layer_visible(k, on))
            self.layer_buttons[key] = b
            ll.addWidget(b)

    def rebuild_legend(self) -> None:
        self.legend.hide()
        self.legend.deleteLater()
        self.legend = _Legend(self.view.viewport(), self.view.site)
        self.legend.show()
        self.place()

    def show_history(self) -> None:
        """Reroute history (newest first, last 20) as a drop-down under the banner."""
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self.banner)
        menu.setStyleSheet(f"QMenu {{ background: {P.raised}; border: 1px solid {P.border_strong}; padding: 6px; }}"
                           f"QMenu::item {{ padding: 6px 12px; color: {P.text}; }}"
                           f"QMenu::item:disabled {{ color: {P.text_2}; }}")
        if not self.view.history:
            menu.addAction("No reroutes yet").setEnabled(False)
        for note in self.view.history:
            act = menu.addAction(f"{note.time}   {note.text}")
            if note.at:
                act.triggered.connect(lambda _c=False, at=note.at: self.view.centerOn(QPointF(*at)))
        menu.exec(self.banner.mapToGlobal(self.banner.rect().bottomLeft()))

    def place(self) -> None:
        vp = self.view.viewport()
        w, h = vp.width(), vp.height()
        m = 12
        self.banner.move(m, m)
        self.banner.setFixedWidth(min(640, max(360, w - self.layers.sizeHint().width() - 3 * m)))
        self.banner.fit_height()
        self.legend.adjustSize()
        self.legend.move(m, h - self.legend.height() - m)
        self.tools.adjustSize()
        self.tools.move(w - self.tools.width() - m, h - self.tools.height() - m)
        self.layers.adjustSize()
        self.layers.move(w - self.layers.width() - m, m)
