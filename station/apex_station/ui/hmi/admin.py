"""Admin mode for the station HMI: a PIN (``hmi.admin_pin`` in station.yaml) unlocks station editing and
part-icon / category editing only. Everything else stays available to every operator.

This is a convenience lock against accidental edits, not security: anyone with the PC can read the
YAML. Real user accounts are out of scope (the station has none).
"""

from __future__ import annotations

import hmac

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QInputDialog, QLineEdit, QWidget

DEFAULT_PIN = "2580"            # change in station.yaml (hmi.admin_pin) before the station is shared


class AdminSession(QObject):
    changed = Signal(bool)

    def __init__(self, pin: str = DEFAULT_PIN, parent: QObject | None = None):
        super().__init__(parent)
        self._pin = str(pin or DEFAULT_PIN)
        self.active = False

    def check(self, pin: str) -> bool:
        return hmac.compare_digest(str(pin).strip(), self._pin)

    def unlock(self, parent: QWidget | None = None) -> bool:
        """Ask for the PIN; True when admin mode is on afterwards."""
        if self.active:
            return True
        pin, ok = QInputDialog.getText(parent, "Admin sign-in", "Admin PIN (station editing, part icons):",
                                       QLineEdit.Password)
        if ok and self.check(pin):
            self.set_active(True)
        return self.active

    def set_active(self, on: bool) -> None:
        if on != self.active:
            self.active = on
            self.changed.emit(on)

    def toggle(self, parent: QWidget | None = None) -> None:
        if self.active:
            self.set_active(False)
        else:
            self.unlock(parent)
