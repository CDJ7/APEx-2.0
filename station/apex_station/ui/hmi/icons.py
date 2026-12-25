"""Line icons drawn in code (24 x 24 grid, round caps, one stroke weight) - no external icon assets.

Two sets share one style:

* **part categories** (``PART_ICONS``): shown next to every part name; admins pick one per part;
* **UI icons** (``UI_ICONS``): top bar, buttons, map tools.

``icon(name, color, size)`` returns a cached ``QIcon``; ``pixmap(...)`` a ``QPixmap``. Unknown names fall
back to ``"box"``. Each drawing is a small function taking a ``QPainterPath``-like painter on the 24-unit grid.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from apex_station.ui.hmi.tokens import P

Draw = Callable[[QPainter], None]


def _poly(p: QPainter, *pts: tuple[float, float], close: bool = False) -> None:
    path = QPainterPath(QPointF(*pts[0]))
    for pt in pts[1:]:
        path.lineTo(QPointF(*pt))
    if close:
        path.closeSubpath()
    p.drawPath(path)


def _circle(p: QPainter, x: float, y: float, r: float) -> None:
    p.drawEllipse(QPointF(x, y), r, r)


def _hexagon(p: QPainter, cx: float, cy: float, r: float) -> None:
    _poly(p, *[(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in range(0, 360, 60)],
          close=True)


# ----------------------------------------------------------------- part categories
def _bolt(p):  # hex head + threaded shank
    _poly(p, (8, 3), (16, 3), (17.5, 6), (16, 9), (8, 9), (6.5, 6), close=True)
    _poly(p, (10, 9), (10, 21), (14, 21), (14, 9))
    for y in (12, 15, 18):
        _poly(p, (10, y), (14, y - 1.2))


def _nut(p):
    _hexagon(p, 12, 12, 8.5)
    _circle(p, 12, 12, 3.4)


def _washer(p):
    _circle(p, 12, 12, 8.5)
    _circle(p, 12, 12, 3.8)


def _bearing(p):
    _circle(p, 12, 12, 9)
    _circle(p, 12, 12, 4)
    for a in range(0, 360, 60):
        _circle(p, 12 + 6.5 * math.cos(math.radians(a)), 12 + 6.5 * math.sin(math.radians(a)), 1.1)


def _cable(p):  # connector + curved lead
    p.drawRoundedRect(QRectF(3, 4, 7, 6), 1.5, 1.5)
    _poly(p, (5, 4), (5, 2))
    _poly(p, (8, 4), (8, 2))
    path = QPainterPath(QPointF(6.5, 10))
    path.cubicTo(QPointF(6.5, 19), QPointF(17.5, 13), QPointF(17.5, 20))
    p.drawPath(path)
    _circle(p, 17.5, 20.5, 1.6)


def _fuse(p):
    p.drawRoundedRect(QRectF(5, 8, 14, 8), 2, 2)
    _poly(p, (2, 12), (5, 12))
    _poly(p, (19, 12), (22, 12))
    _poly(p, (8, 12), (10.5, 10.5), (13.5, 13.5), (16, 12))


def _relay(p):
    p.drawRoundedRect(QRectF(4, 3, 16, 14), 2, 2)
    _poly(p, (8, 7), (8, 13))
    _poly(p, (8, 10), (15, 7))
    for x in (7, 12, 17):
        _poly(p, (x, 17), (x, 21))


def _sensor(p):  # cylindrical prox sensor with sensing waves
    p.drawRoundedRect(QRectF(3, 9, 11, 6), 1.5, 1.5)
    _poly(p, (14, 10.5), (16, 10.5), (16, 13.5), (14, 13.5))
    for r in (3, 6):
        path = QPainterPath()
        path.arcMoveTo(QRectF(16 - r, 12 - r, 2 * r, 2 * r), -40)
        path.arcTo(QRectF(16 - r, 12 - r, 2 * r, 2 * r), -40, 80)
        p.drawPath(path)


def _pad(p):  # gripper finger pad
    _poly(p, (5, 4), (11, 4), (11, 20), (5, 20), close=True)
    _poly(p, (13, 8), (19, 8), (19, 16), (13, 16), close=True)
    for y in (8, 12, 16):
        _poly(p, (7, y), (9, y))


def _spring(p):
    _poly(p, (12, 2), (12, 4))
    _poly(p, (12, 4), (18, 6), (6, 9), (18, 12), (6, 15), (18, 18), (12, 20))
    _poly(p, (12, 20), (12, 22))


def _gear(p):
    _circle(p, 12, 12, 3)
    path = QPainterPath()
    n = 8
    for i in range(n * 2):
        a = math.pi * i / n
        r = 9 if i % 2 == 0 else 7
        pt = QPointF(12 + r * math.cos(a), 12 + r * math.sin(a))
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    p.drawPath(path)


def _chip(p):  # electronics board
    p.drawRoundedRect(QRectF(6, 6, 12, 12), 1.5, 1.5)
    for v in (9, 12, 15):
        _poly(p, (v, 3), (v, 6))
        _poly(p, (v, 18), (v, 21))
        _poly(p, (3, v), (6, v))
        _poly(p, (18, v), (21, v))


def _wrench(p):
    path = QPainterPath(QPointF(14.5, 4))
    path.arcTo(QRectF(12, 2.5, 9, 9), 160, -250)
    path.lineTo(QPointF(6.5, 19.5))
    path.arcTo(QRectF(3, 17, 4, 4), 45, 180)
    path.lineTo(QPointF(12.5, 9.5))
    path.lineTo(QPointF(14.5, 4))
    p.drawPath(path)


def _box(p):
    _poly(p, (12, 3), (20, 7), (20, 17), (12, 21), (4, 17), (4, 7), close=True)
    _poly(p, (4, 7), (12, 11), (20, 7))
    _poly(p, (12, 11), (12, 21))


PART_ICONS: dict[str, tuple[str, Draw]] = {
    "bolt": ("Bolt / screw", _bolt), "nut": ("Nut", _nut), "washer": ("Washer", _washer),
    "bearing": ("Bearing", _bearing), "cable": ("Cable", _cable), "fuse": ("Fuse", _fuse),
    "relay": ("Relay", _relay), "sensor": ("Sensor", _sensor), "pad": ("Gripper pad", _pad),
    "spring": ("Spring", _spring), "gear": ("Gear", _gear), "electronics": ("Electronics", _chip),
    "tool": ("Tool", _wrench), "box": ("Other", _box),
}


# ----------------------------------------------------------------- UI icons
def _bell(p):
    path = QPainterPath(QPointF(6, 16))
    path.lineTo(QPointF(6, 10.5))
    path.cubicTo(QPointF(6, 6.5), QPointF(8.7, 4), QPointF(12, 4))
    path.cubicTo(QPointF(15.3, 4), QPointF(18, 6.5), QPointF(18, 10.5))
    path.lineTo(QPointF(18, 16))
    path.lineTo(QPointF(19.5, 17.5))
    path.lineTo(QPointF(4.5, 17.5))
    path.closeSubpath()
    p.drawPath(path)
    _poly(p, (10, 20.5), (14, 20.5))


def _user(p):
    _circle(p, 12, 8.5, 4)
    path = QPainterPath(QPointF(4.5, 20.5))
    path.cubicTo(QPointF(5, 15.5), QPointF(8, 13.5), QPointF(12, 13.5))
    path.cubicTo(QPointF(16, 13.5), QPointF(19, 15.5), QPointF(19.5, 20.5))
    p.drawPath(path)


def _search(p):
    _circle(p, 10.5, 10.5, 6)
    _poly(p, (15, 15), (20, 20))


def _robot(p):  # top view of a round mobile base with heading notch
    _circle(p, 12, 12, 8.5)
    _poly(p, (12, 6), (15.5, 11), (8.5, 11), close=True)


def _battery(p):
    p.drawRoundedRect(QRectF(3, 8, 16, 8), 1.5, 1.5)
    _poly(p, (21, 10.5), (21, 13.5))
    _poly(p, (6, 11), (6, 13))
    _poly(p, (9, 11), (9, 13))


def _plug(p):
    _poly(p, (9, 3), (9, 7))
    _poly(p, (15, 3), (15, 7))
    p.drawRoundedRect(QRectF(6, 7, 12, 6), 2, 2)
    _poly(p, (12, 13), (12, 17))
    path = QPainterPath(QPointF(12, 17))
    path.cubicTo(QPointF(12, 21), QPointF(18, 19), QPointF(19, 22))
    p.drawPath(path)


def _pin(p):
    path = QPainterPath(QPointF(12, 21))
    path.cubicTo(QPointF(7, 15), QPointF(5, 12), QPointF(5, 9.5))
    path.cubicTo(QPointF(5, 5.5), QPointF(8.2, 2.5), QPointF(12, 2.5))
    path.cubicTo(QPointF(15.8, 2.5), QPointF(19, 5.5), QPointF(19, 9.5))
    path.cubicTo(QPointF(19, 12), QPointF(17, 15), QPointF(12, 21))
    p.drawPath(path)
    _circle(p, 12, 9.5, 2.5)


def _route(p):
    _circle(p, 6, 18, 2.2)
    _circle(p, 18, 6, 2.2)
    path = QPainterPath(QPointF(8.2, 18))
    path.lineTo(QPointF(14, 18))
    path.cubicTo(QPointF(18, 18), QPointF(18, 12), QPointF(14, 12))
    path.lineTo(QPointF(10, 12))
    path.cubicTo(QPointF(6, 12), QPointF(6, 6), QPointF(10, 6))
    path.lineTo(QPointF(15.8, 6))
    p.drawPath(path)


def _clock(p):
    _circle(p, 12, 12, 8.5)
    _poly(p, (12, 7), (12, 12), (15.5, 14))


def _check(p):
    _poly(p, (5, 12.5), (10, 17.5), (19, 7))


def _x(p):
    _poly(p, (6, 6), (18, 18))
    _poly(p, (18, 6), (6, 18))


def _alert(p):
    _poly(p, (12, 3.5), (21, 19.5), (3, 19.5), close=True)
    _poly(p, (12, 9), (12, 13.5))
    _circle(p, 12, 16.5, 0.3)


def _play(p):
    _poly(p, (8, 5), (19, 12), (8, 19), close=True)


def _stop(p):
    p.drawRoundedRect(QRectF(6, 6, 12, 12), 2, 2)


def _plus(p):
    _poly(p, (12, 5), (12, 19))
    _poly(p, (5, 12), (19, 12))


def _minus(p):
    _poly(p, (5, 12), (19, 12))


def _fit(p):
    _poly(p, (4, 9), (4, 4), (9, 4))
    _poly(p, (15, 4), (20, 4), (20, 9))
    _poly(p, (20, 15), (20, 20), (15, 20))
    _poly(p, (9, 20), (4, 20), (4, 15))


def _history(p):
    path = QPainterPath()
    path.arcMoveTo(QRectF(4, 4, 16, 16), 160)
    path.arcTo(QRectF(4, 4, 16, 16), 160, -320)
    p.drawPath(path)
    _poly(p, (4.5, 6.5), (4.6, 10.8), (8.8, 10.2))
    _poly(p, (12, 8), (12, 12), (14.5, 14))


def _cart(p):
    _poly(p, (3, 4), (6, 4), (8.5, 15), (18, 15), (20, 7.5), (7, 7.5))
    _circle(p, 9.5, 19, 1.5)
    _circle(p, 17, 19, 1.5)


def _repeat(p):
    path = QPainterPath()
    path.arcMoveTo(QRectF(4, 4, 16, 16), 30)
    path.arcTo(QRectF(4, 4, 16, 16), 30, 260)
    p.drawPath(path)
    _poly(p, (19, 4.5), (19, 9.5), (14, 9.5))


def _layers(p):
    _poly(p, (12, 4), (21, 8.5), (12, 13), (3, 8.5), close=True)
    _poly(p, (3, 12.5), (12, 17), (21, 12.5))
    _poly(p, (3, 16), (12, 20.5), (21, 16))


def _network(p):
    _circle(p, 12, 18, 1.4)
    for r in (5, 9):
        path = QPainterPath()
        path.arcMoveTo(QRectF(12 - r, 18 - r, 2 * r, 2 * r), 45)
        path.arcTo(QRectF(12 - r, 18 - r, 2 * r, 2 * r), 45, 90)
        p.drawPath(path)


def _plc(p):
    p.drawRoundedRect(QRectF(3, 5, 18, 14), 2, 2)
    for x in (7, 11, 15):
        p.drawRoundedRect(QRectF(x - 1.2, 8, 2.4, 8), 0.8, 0.8)
    _circle(p, 18, 9, 0.6)


def _arm(p):  # articulated arm side view
    _poly(p, (4, 20), (12, 20))
    _poly(p, (8, 20), (8, 17))
    _circle(p, 8, 15.5, 1.6)
    _poly(p, (9.2, 14.4), (14, 8.5))
    _circle(p, 15, 7.5, 1.6)
    _poly(p, (16.5, 7.8), (20, 10.5))
    _poly(p, (20, 10.5), (21, 13))
    _poly(p, (20, 10.5), (18.5, 13))


def _edit(p):
    _poly(p, (4, 20), (4.8, 15.8), (15.5, 5.1), (18.9, 8.5), (8.2, 19.2), close=True)
    _poly(p, (13.5, 7.1), (16.9, 10.5))


def _trash(p):
    _poly(p, (4, 7), (20, 7))
    _poly(p, (9, 7), (9.5, 4), (14.5, 4), (15, 7))
    _poly(p, (6, 7), (7, 20), (17, 20), (18, 7))


def _target(p):
    _circle(p, 12, 12, 8)
    _circle(p, 12, 12, 3.5)
    _circle(p, 12, 12, 0.4)


def _crosshair(p):
    _circle(p, 12, 12, 6.5)
    for a, b in (((12, 2), (12, 7)), ((12, 17), (12, 22)), ((2, 12), (7, 12)), ((17, 12), (22, 12))):
        _poly(p, a, b)


def _flask(p):
    _poly(p, (9, 3), (15, 3))
    _poly(p, (10, 3), (10, 9.5), (4.5, 19), (5.5, 21), (18.5, 21), (19.5, 19), (14, 9.5), (14, 3))
    _poly(p, (7, 15), (17, 15))


def _home(p):
    _poly(p, (3, 11.5), (12, 4), (21, 11.5))
    _poly(p, (6, 9.5), (6, 20), (18, 20), (18, 9.5))
    _poly(p, (10, 20), (10, 14), (14, 14), (14, 20))


def _inbox(p):
    _poly(p, (3, 13), (7, 4), (17, 4), (21, 13), (21, 20), (3, 20), close=True)
    _poly(p, (3, 13), (8, 13), (9.5, 16), (14.5, 16), (16, 13), (21, 13))


def _lock(p):
    p.drawRoundedRect(QRectF(5, 11, 14, 10), 2, 2)
    path = QPainterPath(QPointF(8, 11))
    path.lineTo(QPointF(8, 8))
    path.arcTo(QRectF(8, 4, 8, 8), 180, -180)
    path.lineTo(QPointF(16, 11))
    p.drawPath(path)


def _person(p):
    _circle(p, 12, 5, 2.3)
    _poly(p, (12, 7.5), (12, 14))
    _poly(p, (7.5, 10.5), (12, 9), (16.5, 10.5))
    _poly(p, (8.5, 21), (12, 14), (15.5, 21))


def _obstacle(p):
    p.drawRoundedRect(QRectF(5, 7, 14, 12), 1.5, 1.5)
    _poly(p, (5, 11), (19, 11))


def _list(p):
    for y in (7, 12, 17):
        _poly(p, (9, y), (20, y))
        _circle(p, 5, y, 0.6)


UI_ICONS: dict[str, Draw] = {
    "bell": _bell, "user": _user, "search": _search, "robot": _robot, "battery": _battery, "plug": _plug,
    "pin": _pin, "route": _route, "clock": _clock, "check": _check, "x": _x, "alert": _alert, "play": _play,
    "stop": _stop, "plus": _plus, "minus": _minus, "fit": _fit, "history": _history, "cart": _cart,
    "repeat": _repeat, "layers": _layers, "network": _network, "plc": _plc, "arm": _arm, "edit": _edit,
    "trash": _trash, "target": _target, "crosshair": _crosshair, "flask": _flask, "home": _home,
    "inbox": _inbox, "lock": _lock, "person": _person, "obstacle": _obstacle, "list": _list,
}


def _draw(name: str) -> Draw:
    if name in UI_ICONS:
        return UI_ICONS[name]
    return PART_ICONS.get(name, PART_ICONS["box"])[1]


@lru_cache(maxsize=512)
def pixmap(name: str, color: str = P.steel_light, size: int = 20, stroke: float = 1.6, dpr: float = 2.0) -> QPixmap:
    """Render one icon at ``size`` logical px (``dpr`` x for sharp edges on high-DPI screens)."""
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(dpr)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 24.0
    p.scale(s, s)
    pen = QPen(QColor(color), stroke / max(s, 0.4) * s if s < 1 else stroke)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    _draw(name)(p)
    p.end()
    return pm


def icon(name: str, color: str = P.steel_light, size: int = 20) -> QIcon:
    return QIcon(pixmap(name, color, size))
