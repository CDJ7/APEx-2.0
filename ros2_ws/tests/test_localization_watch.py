"""LocalizationWatch: the Nav2 adapter's "is AMCL's map -> odom fresh?" check before each goal."""

from apex_orchestrator.localization_watch import LocalizationWatch


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_never_seen_is_not_fresh():
    w = LocalizationWatch(clock=Clock())
    assert w.age() is None
    assert not w.is_fresh()
    assert not w.settled_since(w.mark())


def test_fresh_while_amcl_updates_then_stale():
    c = Clock()
    w = LocalizationWatch(fresh_s=1.0, clock=c)
    w.update()
    c.t += 0.5
    assert w.is_fresh()                       # normal driving: AMCL ~7 Hz -> goal goes out at once
    c.t += 0.6
    assert not w.is_fresh()                   # 1.1 s without an update


def test_after_a_gap_needs_new_updates():
    """The 2026-12-01 case: lidar off on the dock, AMCL's last update 16 s old, then the lidar restarts."""
    c = Clock()
    w = LocalizationWatch(fresh_s=1.0, settle_updates=2, clock=c)
    w.update()
    c.t += 16.0
    assert not w.is_fresh()
    m = w.mark()
    w.update()                                # first scan after the restart
    assert w.is_fresh() and not w.settled_since(m)
    c.t += 0.15
    w.update()
    assert w.settled_since(m)


def test_settled_needs_the_latest_update_fresh():
    c = Clock()
    w = LocalizationWatch(fresh_s=1.0, settle_updates=2, clock=c)
    m = w.mark()
    w.update()
    w.update()
    c.t += 2.0                                # updates stopped again (lidar died)
    assert not w.settled_since(m)
