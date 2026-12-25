"""Toast notifications in the HMI style: bottom centre, at most three, auto-dismiss, duplicates merged.

Same ``show(level, text)`` API as the old :class:`~apex_station.ui.widgets.ToastManager`, so existing pages
keep working. Levels: info, success, warning, error. Errors stay twice as long.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from apex_station.ui.hmi import icons
from apex_station.ui.hmi.components import button, fade_in
from apex_station.ui.hmi.tokens import P, rgba, ui_font

LEVEL = {"info": (P.info, "bell"), "success": (P.ok, "check"), "warning": (P.warn, "alert"),
         "error": (P.alarm, "alert")}
MAX_TOASTS = 3
SHOW_MS = 4500


class _Toast(QFrame):
    def __init__(self, parent: QWidget, level: str, text: str):
        super().__init__(parent)
        c, ic = LEVEL.get(level, LEVEL["info"])
        self.text = text
        self.setStyleSheet(f"_Toast {{ background: {P.overlay}; border: 1px solid {rgba(c, .5)};"
                           f" border-left: 3px solid {c}; border-radius: 8px; }} QLabel {{ background: transparent; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 6, 10)
        lay.setSpacing(10)
        ico = QLabel()
        ico.setPixmap(icons.pixmap(ic, c, 18))
        lay.addWidget(ico, 0, Qt.AlignTop)
        self.lbl = QLabel(text)
        self.lbl.setWordWrap(True)
        self.lbl.setFont(ui_font(9.5))
        lay.addWidget(self.lbl, 1)
        x = button("", "ghost", self.close, "x", "Dismiss")
        x.setFixedSize(26, 24)
        x.setStyleSheet("padding: 0;")
        lay.addWidget(x, 0, Qt.AlignTop)
        self.setFixedWidth(360)
        self.setAttribute(Qt.WA_DeleteOnClose)


class ToastStack(QObject):
    def __init__(self, host: QWidget):
        super().__init__(host)
        self.host = host
        self.toasts: list[_Toast] = []
        self._recent: dict[str, float] = {}
        host.installEventFilter(self)

    def show(self, level: str, text: str) -> None:
        now = time.monotonic()
        if now - self._recent.get(text, -99) < 3.0:          # same message again within 3 s: once is enough
            return
        self._recent = {k: v for k, v in self._recent.items() if now - v < 10} | {text: now}
        t = _Toast(self.host, level, text)
        t.destroyed.connect(lambda _o=None, t=t: self._remove(t))
        self.toasts.append(t)
        while len(self.toasts) > MAX_TOASTS:
            self.toasts.pop(0).deleteLater()
        t.adjustSize()
        t.show()
        t.raise_()
        fade_in(t)
        self._place()
        QTimer.singleShot(SHOW_MS * (2 if level == "error" else 1), t.close)

    def _remove(self, t: _Toast) -> None:
        if t in self.toasts:
            self.toasts.remove(t)
        try:
            self._place()
        except RuntimeError:                  # window already gone (shutdown)
            pass

    def _place(self) -> None:
        y = self.host.height() - 18
        for t in reversed(self.toasts):
            try:
                t.adjustSize()
                y -= t.height()
                t.move((self.host.width() - t.width()) // 2, y)      # bottom centre: over the map, not the panels
                y -= 8
            except RuntimeError:                                  # already deleted
                pass

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if obj is self.host and ev.type() == QEvent.Resize:
            self._place()
        return False
