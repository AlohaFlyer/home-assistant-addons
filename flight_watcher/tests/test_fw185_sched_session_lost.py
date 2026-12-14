"""1.8.5 (g5): FLICA drops the session (Ryan's app log, Dec 10 to 13, 2026: about every 6 h) and the schedule read is
the first load to meet it. Schedule Lookup came back blank, then the mobile schedule fallback answered "flica.net -
application error initializesessiondata() failed", which counted as "mobile schedule: not a schedule page" against the
mobile path's breaker. That path is only loaded when Schedule Lookup fails, so no good read ever closed its breaker:
the 3rd drop stopped it 30 min and every later drop at once, 1 h, 2 h, 4 h, then 6 h ("FLICA schedule read paused
until ... HST: mobile schedule: not a schedule page"). The read also counted as a failed read, so December waited the
10 min back-off after the login. Now that page on the mobile path is a lost session, as on the open time pot (1.7.6,
t1301): the check ends and the Watcher logs in again, nothing counts against the path, and the read is due at the first
check after the login. The same text on Schedule Lookup alone is still a failed Schedule Lookup read (FW-0069: a hidden
lookup prints it on a live session). FLICA is never reached: a fake browser on a fake clock answers with synthetic
pages (made-up pairings H39xx, "Doe, Jane" 10001)."""
import logging

from test_fw181_pot_month import at, page
from test_fw182_sched_fresh import Flica
from test_release_a_flica import DEC, mk  # noqa: F401

MIN = 60
# the mobile shape seen live (Dec 10 to 13): the OT drop view of the bid period
MOBILE = "/full/mobileschedule.cgi?BCID=003.{n}&Priority=1&From=MobileOTDrop"
LOST = "<html><body><p>flica.net - Application Error</p><p>InitializeSessionData() failed</p></body></html>"
BLANK = "<html><head><title></title></head><body></body></html>"  # Schedule Lookup on the dropped session (no text)
POTS = {"003.153": page([("H3911", "12Dec")]), "003.154": page([("H3921", "04Jan")])}


class Fl(Flica):
    """The fake FLICA of the 1.8.2 schedule tests, and a dropped session (dead): Schedule Lookup blank, every mobile
    page (the schedule, the open time pot) FLICA's session lost page. lookup / mobile: a page to answer instead."""

    def __init__(self, W, **kw):
        self.dead, self.lookup, self.mobile_page = False, None, None
        super().__init__(W, pots=POTS, **kw)

    def answer(self, u):
        if self.dead:
            return BLANK if "cmschedules" in u else LOST
        if self.lookup is not None and "cmschedules" in u:
            return self.lookup
        if self.mobile_page is not None and "mobileschedule" in u:
            return self.mobile_page
        return super().answer(u)


def _w(mk, t=None):
    W = mk("", t=t or at(2026, 12, 10, 0, 0))
    W.S["own_emp"] = "10001"
    W.S["sched_shape"], W.S["sched_shape_mobile"] = "lookup", MOBILE  # Ryan's: Schedule Lookup first, then mobile
    return W, Fl(W)


def _dec(loads):
    return [t for t, u in loads if "cmschedules" in u and "bd=1226" in u]


def _checker(mk):
    """check() for real (the schedule read, the pot pages) with the slow reads around them stubbed (as the 1.8.2
    tests' _checker). chk() runs one check: (its result, the URLs it loaded)."""
    W, F = _w(mk, t=at(2026, 12, 10, 8, 0))
    for f in ("own_trip_times", "publish_working_flight", "versions_check", "uploads_check", "capture",
              "detail_probe", "pot_details", "email_check", "pickup_check", "tradeboard_check", "requests_check",
              "grid_check", "publish_finds", "publish_tickets", "enrich", "swap_scan", "drop_scan",
              "publish_near_misses"):
        setattr(W, f, lambda *a, **k: None)
    W.close_in_check = lambda *a, **k: ({}, "ok")
    W.crew_index_check = lambda *a, **k: "ok"
    W.S["pot_month"], W.S["pot_urls"] = "Both", {}

    def chk():
        n = len(F.fl.loads)
        W.RUN.update(check=True, aborted="", skipped=set())
        try:
            res = W.check(F.fl)
        finally:
            W.RUN["check"] = False
        return res, [u for _, u in F.fl.loads[n:]]
    return W, F, chk


def test_drops_every_6_h_never_stop_the_mobile_fallback(mk):
    """Seven drops 6 h apart, each met by a due schedule read, checks 6 min apart and a login right after each drop.
    Before 1.8.5 the mobile path's stop after each drop was 0, 0, 30 min, 1 h, 2 h, 4 h, 6 h (the live note); now
    the read ends as a lost session every time and the path is never stopped or counted against."""
    W, F = _w(mk)
    stops, res, end = [], [], W.CLOCK.t + 44 * 3600
    next_drop = W.CLOCK.t + 6 * 3600
    while W.CLOCK.t < end:
        drop = W.CLOCK.t >= next_drop and W.schedule_due(False)
        F.dead = drop
        r = W.schedule_check(F.fl, force=not W.S.get("schedule"))
        if drop:
            res.append(r)
            stops.append(round(max(0.0, W.BRK.until("schedule") - W.CLOCK.t)))
            F.dead = False  # the main loop logs in again (needs_login); the session works from here
            next_drop = W.CLOCK.t + 6 * 3600
        W.CLOCK.t += 6 * MIN
    assert len(stops) == 7
    assert stops == [0] * 7, stops  # 1.8.4: [0, 0, 1800, 3600, 7200, 14400, 21600]
    assert res == ["needs_login"] * 7, res
    assert not (W.S.get("breakers") or {}).get("schedule", {}).get("fails")
    assert "schedule read paused" not in W.BRK.note()


def test_a_lost_session_at_the_read_ends_the_check_and_december_is_read_right_after_the_login(mk, caplog):
    """In a real check: the read meets the dropped session, the check ends with needs_login before the open time pot
    is loaded on the dead session, no failed read is counted, and the first check after the login (the main loop's
    1 min back-off) reads December on Schedule Lookup. Before 1.8.5 the pot page was loaded too and December waited
    the failed read's 10 min back-off."""
    W, F, chk = _checker(mk)
    res, loads = chk()
    assert res == "ok" and any("bd=1226" in u for u in loads)
    for _ in range(10):  # checks 6 min apart until December's read is due (30 min): the drop comes at that check
        W.CLOCK.t += 6 * MIN
        if W.schedule_due(False):
            break
        assert chk()[0] == "ok"
    assert W.schedule_due(False)
    F.dead = True
    with caplog.at_level(logging.INFO, logger="flight_watcher"):
        res, loads = chk()
    assert res == "needs_login"
    assert [u.split("?")[-1] for u in loads if "cmschedules" not in u] == ["BCID=003.153&Priority=1&From=MobileOTDrop"]
    assert not [u for u in loads if "opentimepot" in u], loads  # 1.8.4: the pot page was loaded on the dead session
    assert W.S["sched_fail"] == 0 and W.BRK.allow("schedule")
    assert not (W.S.get("breakers") or {}).get("schedule", {}).get("fails")
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("schedule read")]
    assert len(lines) == 1 and "FLICA session lost" in lines[0] and "logging in again" in lines[0], lines
    assert "10001" not in lines[0]  # never the employee number
    st = W.S["sched_status"]
    assert st["ok"] is False and "session lost" in st["why"]
    W.CLOCK.t += 1 * MIN  # BACKOFF_MIN[0]; the login (try_login) clears the pot links
    F.dead, W.S["pot_urls"] = False, {}
    res, loads = chk()
    assert res == "ok"
    assert [u for u in loads if "bd=1226" in u], loads  # 1.8.4: no schedule load until the 10 min back-off ended
    assert W.S["sched_status"]["ok"] is True and W.S["sched_fail"] == 0


def test_a_refresh_press_the_lost_read_could_not_serve_is_read_right_after_the_login(mk):
    """The refresh button pressed 12 min after December's read (not due by the 30 min gap): its forced read meets the
    dropped session, the press stays queued and its mark goes back unforced, so the first check after the login
    reads December and answers the press. Before 1.8.5 the press waited the failed read's 10 min back-off."""
    W, F, chk = _checker(mk)
    assert chk()[0] == "ok"
    W.CLOCK.t += 12 * MIN
    W.S["sched_stale"] = {"2026-12": {"why": W.SCHED_REFRESH_WHY, "at": W.CLOCK.t, "forced": False}}
    W.S["sched_refresh"] = {"month": "2026-12", "state": "queued", "why": "", "at": W.now_iso()}
    F.dead = True
    res, loads = chk()
    assert res == "needs_login" and [u for u in loads if "bd=1226" in u]
    assert W.S["sched_stale"]["2026-12"]["forced"] is False and W.S["sched_refresh"]["state"] == "queued"
    W.CLOCK.t += 1 * MIN
    F.dead, W.S["pot_urls"] = False, {}
    res, loads = chk()
    assert res == "ok" and [u for u in loads if "bd=1226" in u], loads
    assert "2026-12" not in W.S["sched_stale"] and W.S["sched_refresh"]["state"] == "read"


def test_the_same_text_on_schedule_lookup_alone_is_still_a_failed_lookup_read(mk):
    """FW-0069: a hidden Schedule Lookup prints FLICA's session lost text on a live session, so on Schedule Lookup it
    stays a failed Schedule Lookup read (the mobile page after it decides), never a login."""
    W, F = _w(mk)
    F.lookup = LOST  # the mobile page answers FLICA's own refusal (INVALID): a failed read
    assert W.schedule_check(F.fl, force=True) is None
    assert W.S["sched_fail"] == 1 and W.S["sched_next_at"] == W.CLOCK.t + 10 * MIN
    assert W.S["breakers"]["lookup"]["fails"] == 1 and W.S["breakers"]["schedule"]["fails"] == 1
    W2, F2 = _w(mk)
    F2.lookup = LOST
    F2.mobile_page = DEC  # a December mobile page: the read is done on it
    assert W2.schedule_check(F2.fl, force=True) is None
    assert W2.S["sched_fail"] == 0 and "2026-12" in W2.S["schedule"]
    assert W2.S["breakers"]["lookup"]["fails"] == 1 and W2.BRK.allow("schedule")


def test_a_stopped_mobile_path_never_delays_the_schedule_lookup_reads(mk):
    """(2): the 6 h stop of the mobile path holds no Schedule Lookup read: with checks 6 min apart December is read
    every 30 to 36 min on Schedule Lookup alone while the mobile path stays stopped, and the mobile page is never
    loaded. Longer gaps between December's reads come from outside the read (the checks' own waits)."""
    W, F = _w(mk)
    W.S["breakers"] = {"schedule": {"open_until": W.CLOCK.t + 6 * 3600, "trips": 5, "fails": 0, "kind": "error",
                                    "why": "mobile schedule: not a schedule page"}}
    end = W.CLOCK.t + 6 * 3600 - 6 * MIN
    while W.CLOCK.t < end:
        W.schedule_check(F.fl, force=not W.S.get("schedule"))
        W.CLOCK.t += 6 * MIN
    dec = _dec(F.fl.loads)
    gaps = [b - a for a, b in zip(dec, dec[1:])]
    assert len(dec) >= 10 and max(gaps) <= 36 * MIN and min(gaps) >= 30 * MIN, gaps
    assert not [u for _, u in F.fl.loads if "mobileschedule" in u]
    assert not W.BRK.allow("schedule")  # still stopped all the while


# 1.8.5 (g5): (review) FLICA's other ends of a session as the schedule read meets them (synthetic pages)
KILLED = "<html><body>A new session under this account was detected. This session has ended.</body></html>"
EXPIRED = '<html><body><p>Your session has expired.</p><form><input type="password" name="pw"></form></body></html>'


def _login(W, F, res):
    """The main loop's answer to a check that ended needs_login (watcher.py main): a 6th login in a row parks it; else
    relogin_streak + 1, BACKOFF_MIN's wait, then try_login (the pot links planned again) and the session works.
    Returns True when parked."""
    assert res == "needs_login", res
    streak = W.S.get("relogin_streak", 0)
    if streak >= len(W.BACKOFF_MIN):
        return True
    W.S["relogin_streak"] = streak + 1
    W.CLOCK.t += W.BACKOFF_MIN[streak] * MIN
    F.dead, W.S["pot_urls"] = False, {}
    return False


def _with_january(F):
    F.months = ["1026", "1126", "1226", "0127"]
    F.pg["0127"] = [("08", "H3931", "LAX")]


def test_check_now_met_by_a_drop_reads_december_at_the_first_check_after_the_login(mk):
    """1.8.5 (g5): (review r1) Check now 3 min after December's read forces a read (its totals are fresh, so no mark:
    FLAGS full forced it) and that read meets the drop. The read did not happen, so it is due at the first check after
    the login. bd10cb1 left it to the 30 min gap from the read before (30 min after the login); 1.8.4 to the failed
    read's 10 min back-off (12 min)."""
    W, F, chk = _checker(mk)
    assert chk()[0] == "ok"
    t_read = W.S["sched_checked_at"]
    W.CLOCK.t += 3 * MIN
    W.FLAGS["full"] = True
    F.dead = True
    res, loads = chk()
    assert [u for u in loads if "bd=1226" in u] and not [u for u in loads if "opentimepot" in u]
    assert W.S["sched_checked_at"] == t_read  # the lost read is no read: the read before stays the read before
    assert not _login(W, F, res)
    res, loads = chk()
    assert res == "ok" and [u for u in loads if "bd=1226" in u], loads
    assert W.S["sched_status"]["ok"] is True and "sched_lost_at" not in W.S


def test_a_future_month_press_met_by_a_drop_is_read_at_the_first_check_after_the_login(mk):
    """1.8.5 (g5): (review r1) the refresh button pressed on January; the forced read it asked for meets the drop with
    January's mark forced (its spare load). The mark goes back unforced and the read is due after the login, so the
    first check after it reads January and answers the press (bd10cb1: 24 min after the login, its forced mark left for
    the next due read; 1.8.4: 12 min)."""
    W, F, chk = _checker(mk)
    _with_january(F)
    assert chk()[0] == "ok"
    W.CLOCK.t += 6 * MIN
    assert chk()[0] == "ok"
    W.CLOCK.t += 2 * MIN
    W.wake_check = lambda why: True
    W.schedule_refresh_cmd('{"month": "2027-01"}')
    assert W.S["sched_refresh"]["state"] == "queued"
    F.dead = True
    res, loads = chk()
    assert W.S["sched_stale"]["2027-01"]["forced"] is False, W.S["sched_stale"]
    assert not _login(W, F, res)
    res, loads = chk()
    assert res == "ok" and [u for u in loads if "bd=0127" in u], loads
    assert "2027-01" not in W.S["sched_stale"] and W.S["sched_refresh"]["state"] == "read"


def test_a_lost_read_due_by_the_back_off_shows_no_next_try_in_the_past(mk):
    """1.8.5 (g5): (review r3) a failed read, then the drop met by the read its back-off made due 2 min before. The
    card's status (sensor.<prefix>_schedule read_status, published at once) says the session was lost and logs in again,
    with no 'next try' (bd10cb1: the back-off's due time, already past)."""
    W, F, chk = _checker(mk)
    assert chk()[0] == "ok"
    W.CLOCK.t += 31 * MIN
    F.lookup = "<html><body>Schedule Lookup: no schedule</body></html>"
    F.mobile_page = "<html><body>flica.net - Mobile Schedule Invalid or unspecified bid period</body></html>"
    assert chk()[0] == "ok" and W.S["sched_fail"] == 1
    F.lookup = F.mobile_page = None
    W.CLOCK.t = W.S["sched_next_at"] + 2 * MIN
    F.dead = True
    res, _ = chk()
    assert res == "needs_login" and W.S["sched_fail"] == 1
    for st in (W.S["sched_status"], W.MQ.last("flight_watcher/schedule")["read_status"]):
        assert st["ok"] is False and st["why"] == "mobile schedule: FLICA session lost; logging in again", st
        assert st["next_try"] == "" and st["next_hst"] == "", st
    assert not _login(W, F, res)
    res, loads = chk()
    assert res == "ok" and [u for u in loads if "bd=1226" in u] and W.S["sched_fail"] == 0


def test_the_lost_text_again_right_after_the_login_is_a_failed_read_and_never_parks_the_watcher(mk):
    """1.8.5 (g5): (review r2, T1) should FLICA print its session lost text on the mobile schedule of a live session (as
    it does on a hidden Schedule Lookup, FW-0069), the schedule read only starts a run of logins, never extends one: the
    same page right after the login is a failed read as before 1.8.5 (against the path) and the open time pot decides.
    Over 12 h of checks the Watcher is never parked, every other check reads the pot, the logins thin out as the path's
    breaker stops it, and the mobile page is never trusted twice in a row. bd10cb1 parked it after 6 logins in a row (61
    min) with no pot page read."""
    W, F, chk = _checker(mk)
    assert chk()[0] == "ok"
    W.CLOCK.t += 31 * MIN
    F.lookup, F.mobile_page = BLANK, LOST  # the pot pages still answer: the session is alive
    end, out, logins = W.CLOCK.t + 12 * 3600, [], []
    while W.CLOCK.t < end:
        res, loads = chk()
        out.append((res, sum("opentimepot" in u for u in loads)))
        if res == "needs_login":
            logins.append(W.CLOCK.t)
            assert not _login(W, F, res), out
            assert W.S["relogin_streak"] == 1, out
        else:
            assert res == "ok" and out[-1][1] > 0 and W.S["relogin_streak"] == 0, out
            W.CLOCK.t += 6 * MIN
    assert all(b[0] == "ok" for a, b in zip(out, out[1:]) if a[0] == "needs_login"), out
    assert 3 <= len(logins) <= 9, (len(logins), out)
    gaps = [b - a for a, b in zip(logins, logins[1:])]
    assert gaps[-1] >= 4 * 3600, gaps  # the mobile path stopped (6 h at most): fewer logins
    assert len([r for r, _ in out if r == "ok"]) >= 100


def test_a_mobile_first_pilot_s_drop_ends_the_read_on_the_mobile_page(mk):
    """1.8.5 (g5): (review T2) a pilot whose mobile schedule worked last loads it first. The drop met there ends the
    read at once: no Schedule Lookup load on the dead session, no failed read, nothing against the mobile path."""
    W, F = _w(mk)
    W.S["sched_shape"] = MOBILE
    F.mobile_page = DEC
    assert W.schedule_check(F.fl, force=True) is None and "2026-12" in W.S["schedule"]
    W.CLOCK.t += 31 * MIN
    F.dead = True
    n = len(F.fl.loads)
    assert W.schedule_check(F.fl, force=False) == "needs_login"
    assert [u.split("?")[-1] for _, u in F.fl.loads[n:]] == ["BCID=003.153&Priority=1&From=MobileOTDrop"]
    assert W.S["sched_fail"] == 0 and not (W.S.get("breakers") or {}).get("schedule", {}).get("fails")


def test_a_killed_or_expired_page_at_the_schedule_read_ends_the_check(mk):
    """1.8.5 (g5): (review r4) Ryan's own FLICA login (the killed page) or an expired session met by the schedule read
    ends the check as every other read does: no second schedule page and no pot page on that session, nothing against
    either path (his stored mobile breaker has trips, so one failure stopped it 6 h at once), no failed read. A killed
    page yields; an expired one logs in, and the same page right after that login is a failed read
    (sched_lost_trusted)."""
    for page_, want in ((KILLED, "killed"), (EXPIRED, "needs_login")):
        W, F, chk = _checker(mk)
        assert chk()[0] == "ok"
        W.S["breakers"]["schedule"] = {"open_until": 0, "trips": 5, "fails": 0, "kind": "error",
                                       "why": "mobile schedule: not a schedule page"}
        for first in (True, False):  # Schedule Lookup itself, or the mobile page after a blank lookup
            W.CLOCK.t += 31 * MIN
            F.lookup, F.mobile_page = (page_, None) if first else (BLANK, page_)
            res, loads = chk()
            assert res == want, (page_, first, res)
            assert len(loads) == (1 if first else 2) and not [u for u in loads if "opentimepot" in u], loads
            assert W.S["sched_fail"] == 0 and W.BRK.allow("schedule") and W.BRK.allow("lookup")
            assert W.S["breakers"]["schedule"]["fails"] == 0  # a blank lookup counts as before (good reads close it)
            assert W.S["breakers"].get("lookup", {}).get("fails", 0) == (0 if first else 1), W.S["breakers"]
            assert W.schedule_due(False)  # the read is due at the first check after the login (or the yield)
            F.lookup = F.mobile_page = None
            assert chk()[0] == "ok"
    W.CLOCK.t += 31 * MIN
    W.S["relogin_streak"] = 1  # the check right after the login an expired page asked for
    F.lookup, F.mobile_page = BLANK, EXPIRED
    res, loads = chk()
    assert res == "ok" and [u for u in loads if "opentimepot" in u] and W.S["sched_fail"] == 1
