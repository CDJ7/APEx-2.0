"""Is the robot's localisation current? Used by the Nav2 adapter before it sends a goal.

AMCL re-broadcasts ``map -> odom`` every time it processes a laser scan (also while the robot stands
still), so the arrival of that transform is a good "localisation is live" signal. When it is missing for
a while, Nav2 cannot place the robot in the map: a goal sent then fails at once ("extrapolation into
the past") and the job machine reads it as a blocked route.

Seen on the real robot, 2026-12-01: the TurtleBot 4 power saver keeps the lidar off on the dock and only
starts it when the robot undocks. The idle return-to-dock goal went out in the same second the lidar
restarted, 16 s after AMCL's last update -> goal failed -> fault NAV_BLOCKED "no clear direction to dock".
The same race would hit every job that starts on the dock (undock, then the first route at once).

No ROS imports here, so the logic is unit-tested without ROS (tests/test_localization_watch.py).
"""

from __future__ import annotations

import time
from typing import Callable


class LocalizationWatch:
    """Counts ``map -> odom`` updates and says whether they are fresh.

    * ``fresh_s``        - the last update is at most this old (wall clock) -> localisation is live.
    * ``settle_updates`` - after a gap, wait for this many NEW updates before trusting it again (the
                           first scan after a lidar restart is the one AMCL may still be catching up on).
    """

    def __init__(self, fresh_s: float = 1.0, settle_updates: int = 2,
                 clock: Callable[[], float] = time.monotonic):
        self.fresh_s = fresh_s
        self.settle_updates = settle_updates
        self._clock = clock
        self._count = 0
        self._last: float | None = None

    def update(self) -> None:
        """Call on every ``map -> odom`` transform received."""
        self._count += 1
        self._last = self._clock()

    def age(self) -> float | None:
        """Seconds since the last update (None = never)."""
        return None if self._last is None else self._clock() - self._last

    def is_fresh(self) -> bool:
        age = self.age()
        return age is not None and age <= self.fresh_s

    def mark(self) -> int:
        """Remember the update count now (start of a wait)."""
        return self._count

    def settled_since(self, mark: int) -> bool:
        """At least ``settle_updates`` new updates since ``mark`` and the latest one is fresh."""
        return self._count - mark >= self.settle_updates and self.is_fresh()
