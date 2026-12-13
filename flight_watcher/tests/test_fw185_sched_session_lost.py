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
