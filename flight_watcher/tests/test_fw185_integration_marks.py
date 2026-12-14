"""1.8.5 (integration review): a session drop (g5) leaves FLICA's stamp mark forced, so with g2's order (a late month
before a stamp mark) or a trigger mark on another month, the stamp month gets no forced read of its own after the
login (no extra FLICA loads). Synthetic pages only."""
from test_fw181_pot_month import at
from test_fw182_sched_fresh import MIN, Flica, _tick, _w
from test_release_a_flica import mk  # noqa: F401

MOBILE = "/full/mobileschedule.cgi?BCID=003.{n}&Priority=1&From=MobileOTDrop"
LOST = "<html><body><p>flica.net - Application Error</p><p>InitializeSessionData() failed</p></body></html>"
BLANK = "<html><head><title></title></head><body></body></html>"


class Fl(Flica):
    def __init__(self, W, **kw):
        self.dead = False
        super().__init__(W, **kw)

    def answer(self, u):
        if self.dead:
            return BLANK if "cmschedules" in u else LOST
        return super().answer(u)


def _state(mk):
    W, _ = _w(mk, t=at(2026, 12, 10, 0, 0))
    F = Fl(W)
    W.S["sched_shape_mobile"] = MOBILE
    F.months = ["1126", "1226", "0127"]
    F.pg["0127"] = [("08", "H3921", "SEA")]
    while W.CLOCK.t < at(2026, 12, 10, 2, 0):
        _tick(W, F)
    assert {"2026-11", "2026-12", "2027-01"} <= set(W.S["schedule"])
    now = W.CLOCK.t
    W.S["schedule"]["2026-11"]["read_ts"] = now - 24 * 3600 - 31 * MIN  # late (the closed month's daily read)
    W.S["schedule"]["2027-01"]["read_ts"] = now - 10 * MIN  # fresh: due only by its stamp mark
    W.S["sched_stale"] = {"2027-01": {"why": W.SCHED_STAMP_WHY, "at": now, "forced": True}}
    W.S["sched_checked_at"] = now - 31 * MIN  # December due
    assert W.other_months_order(["1126", "1226", "0127"], "2026-12") == ["2026-11", "2027-01"]
    assert not W.sched_stale_force(dry=True)
    return W, F


def _reads(W, F, n):
    out = []
    for _ in range(n):
        out.append([bd for _, bd in _tick(W, F)])
    return out


def test_control_no_drop(mk):
    W, F = _state(mk)
    got = _reads(W, F, 4)  # 24 min of checks
    assert got[0] == ["1226", "1126"], got
    assert got[1:] == [[], [], []], got  # January waits for the next due read (its mark forces none)


def test_drop_then_login_gives_the_stamp_mark_no_read_of_its_own(mk):
    W, F = _state(mk)
    F.dead = True
    assert W.schedule_check(F.fl, force=W.sched_stale_force()) == "needs_login"
    F.dead = False
    print("stamp mark after the lost read:", W.S["sched_stale"].get("2027-01"))
    W.CLOCK.t += 1 * MIN  # the main loop's 1 min back-off, then the login
    got = _reads(W, F, 4)
    print("reads after the login:", got)
    assert got[0] == ["1226", "1126"], got  # the read after the login (due by sched_lost_at): November late
    # the stamp mark kept its 'never a read of its own': no read 6 min later
    assert got[1:] == [[], [], []], got


def _state_trigger(mk):
    """November not late but marked by a trigger (rank 0), January stamp-marked (forced True), December not due: the
    trigger's mark forces a read (go = [November]) at 12 min after the last read."""
    W, F = _state(mk)
    now = W.CLOCK.t
    W.S["schedule"]["2026-11"]["read_ts"] = now - 2 * 3600  # fresh (24 h)
    W.S["sched_checked_at"] = now - 12 * MIN  # December not due by the gap
    W.S["sched_stale"]["2026-11"] = {"why": "own trip H3901 2026-11-05 test trigger", "at": now, "forced": False}
    assert W.other_months_order(["1126", "1226", "0127"], "2026-12") == ["2026-11", "2027-01"]
    return W, F


def test_trigger_control_no_drop(mk):
    W, F = _state_trigger(mk)
    got = _reads(W, F, 4)
    assert got[0] == ["1226", "1126"], got
    assert got[1:] == [[], [], []], got


def test_trigger_drop_then_login_gives_no_extra_read(mk):
    W, F = _state_trigger(mk)
    F.dead = True
    assert W.schedule_check(F.fl, force=W.sched_stale_force()) == "needs_login"
    F.dead = False
    W.CLOCK.t += 1 * MIN
    got = _reads(W, F, 4)
    print("trigger case, reads after the login:", got)
    assert got[0] == ["1226", "1126"], got
    assert got[1:] == [[], [], []], got
