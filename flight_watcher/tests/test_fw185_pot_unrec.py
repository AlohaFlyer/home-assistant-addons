"""1.8.5 (g4): an open time page is_pot_page does not recognise, 3 checks in a row, stops the Watcher as before, but no
longer for good (James's instance sat stopped Dec 10 to 13, 2026 while Ryan's read the same pot). Each unrecognised
page logs one line with its <title> only (never body text: pages carry names). The stop re-arms itself (Re-arm's
path: one FLICA login) after 15 min, then 30 min, 1 h, 2 h, then every 4 h while it keeps failing; a Re-arm press or a
FLICA credentials save starts the back-off again, and (since the review) recognised pages only after a run of them (3
in a row over at least 1 h); at most 8 self re-arm logins in any 24 h; Pause on holds it. Every other stop (CAPTCHA,
MFA, layout change, 3 check errors, no FLICA details) stays permanent, and so does a CAPTCHA/MFA page at the self
re-arm's own login, which alerts the pilot; a login error there goes back on the back-off. Since the re-review the
self re-arm is a pilot's only: the admin's stop stays permanent, as before 1.8.5 (his HA push). FLICA is never reached:
a fake browser answers with synthetic pages (made-up pairings H39xx, "Doe, Jane" 10001) on a fake clock."""
import json
import logging
import os

import pytest

from test_fw181_pot_month import DEC, NOT_OPEN, STUBS, at, page
from test_release_a_flica import mk, real_fl  # noqa: F401
from test_release_a_review import Stop, _cmd, _run_main

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # the repo (ha/)
BODY_NAME = "Doe, Jane"
UNREC = ("<html><head><title>FLICA.Net -   Scheduled\n Maintenance &amp; Notice</title></head><body>"
         f"<h3>{BODY_NAME} (10001)</h3><p>This page is not available right now.</p></body></html>")
UNREC_TITLE = "FLICA.Net - Scheduled Maintenance & Notice"
CAPTCHA = '<html><body><div class="g-recaptcha"></div>I am not a robot</body></html>'
ANSWERS = {"good": page(DEC), "bad": UNREC, "captcha": CAPTCHA}
STOP_NOTE = "open time page no longer recognised (3 in a row)"
SELF_LOGIN = "logged in (re-armed itself after an unrecognised open time page)"


def _w(mk, instance="pilot2"):  # noqa: F811
    """A pilot's Watcher (James's case) whose December pot (BCID 003.153) answers pages['003.153']."""
    W = mk(instance, t=at(2026, 12, 10))
    for f in STUBS:
        setattr(W, f, lambda *a, **k: None)
    W.close_in_check = lambda *a, **k: ({}, "ok")
    W.crew_index_check = lambda *a, **k: "ok"
    W.OPTS.update(username="u", password="p")
    W.S["pot_urls"] = {}
    pages = {"003.153": page(DEC)}
    fl = real_fl(W, lambda u: pages.get(W.bcid(u), NOT_OPEN) if "opentimepot" in u else "<html><body>x</body></html>")
    return W, fl, pages


def _check(W, fl):
    W.RUN.update(check=True, aborted="", skipped=set())
    try:
        return W.check(fl)
    finally:
        W.RUN["check"] = False
        W.CLOCK.t += 400


def _stopped(W, fl, pages, rec=None):
    """A good read (the month's pot is learned), then 3 unrecognised pages: the stop. Returns its time. rec: the
    back-off record S pot_rearm before the 3 pages (a good page has none)."""
    assert _check(W, fl) == "ok" and "pot_rearm" not in W.S
    if rec is not None:
        W.S["pot_rearm"] = rec
    pages["003.153"] = UNREC
    assert [_check(W, fl) for _ in range(3)] == ["retry", "retry", "stop"]
    assert W.S["machine"] == "stopped_unexpected"
    return W.CLOCK.t - 400


def _moves(W, monkeypatch):
    """(time, state, note) of every set_machine call from now on, after the state as it is now."""
    got = [(W.CLOCK.t, W.S.get("machine"), W.S.get("note") or "")]
    real = W.set_machine

    def rec(st, note="", **kw):
        got.append((W.CLOCK.t, st, note))
        return real(st, note, **kw)
    monkeypatch.setattr(W, "set_machine", rec)
    return got


def _stops(moves):
    """(time, note) of each move into stopped_unexpected (the first entry is the state before)."""
    out, prev = [], moves[0][1]
    for t, st, note in moves[1:]:
        if st == "stopped_unexpected" and prev != st:
            out.append((t, note))
        prev = st
    return out


def _main(W, fl, pages, monkeypatch, plan, until, script=None, login="ok", max_sleeps=3000):
    """The real main() and the real check() on the fake browser: check n reads ANSWERS[plan[n]] (the last entry
    repeats; plan may also be a function of n giving the answer). Ends at the first loop sleep once the clock is past
    until. Returns (logins, checks): their times."""
    orig = W.check
    n = {"c": 0}

    def chk():
        n["c"] += 1
        pages["003.153"] = ANSWERS[plan(n["c"]) if callable(plan) else plan[min(n["c"], len(plan)) - 1]]
        return orig(fl)

    def tick(i):
        if script:
            script(i)
        if W.CLOCK.t > until:
            raise Stop("done")
    return _run_main(W, monkeypatch, tick, login=login, check=chk, max_sleeps=max_sleeps)


def _alerts(W, monkeypatch):
    """The portal events from now on (each goes to ntfy too): (kind, the state note then)."""
    events = []
    monkeypatch.setattr(W, "portal_event", lambda kind, p: events.append((kind, W.S.get("note"))))
    W.EXPORT["on"] = True
    return events


def _in_any_day(times):
    """The most of these times that fall in any 24 h."""
    return max([sum(1 for u in times if t <= u < t + 86400) for t in times] or [0])


def _pot_loads(fl, t0, t1):
    return [t for t, u in fl.loads if "opentimepot" in u and t0 < t <= t1]


# ---------------------------------------------------------------- (a) one log line per unrecognised page: its title
def test_each_unrecognised_page_logs_its_title_and_never_its_body(mk, caplog):  # noqa: F811
    W, fl, pages = _w(mk, instance="")  # the admin's log keeps the title as it is
    with caplog.at_level(logging.INFO, logger="flight_watcher"):
        _stopped(W, fl, pages)
    lines = [r.getMessage() for r in caplog.records if "not recognised (" in r.getMessage()]
    assert lines == [f'open time page 2026-12 not recognised ({k} of 3): title "{UNREC_TITLE}"' for k in (1, 2, 3)]
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "Doe" not in text and "10001" not in text and "not available" not in text


def test_a_pilots_line_is_one_line_with_his_log_mask_over_the_title(mk, caplog):  # noqa: F811
    W, fl, pages = _w(mk)
    assert _check(W, fl) == "ok"
    pages["003.153"] = f"<html><head><title>Notice \x1b[2J for Doe, Jane</title></head><body>{BODY_NAME}</body></html>"
    with caplog.at_level(logging.INFO, logger="flight_watcher"):
        assert _check(W, fl) == "retry"
    lines = [r.getMessage() for r in caplog.records if "not recognised (" in r.getMessage()]
    assert len(lines) == 1 and lines[0].startswith('open time page 2026-12 not recognised (1 of 3): title "Notice ')
    assert "\x1b" not in lines[0] and "\\x1b" in lines[0]  # a control character is shown as an escape
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "Doe" not in text and "Jane" not in text  # the pilot's mask: no name, even one in a title


def test_an_empty_title_is_said_so_and_a_long_one_is_trimmed_to_80(mk, caplog):  # noqa: F811
    W, fl, pages = _w(mk)
    assert _check(W, fl) == "ok"
    long = "FLICA " + "x" * 200
    with caplog.at_level(logging.INFO, logger="flight_watcher"):
        pages["003.153"] = f"<html><body>{BODY_NAME}</body></html>"
        assert _check(W, fl) == "retry"
        pages["003.153"] = f"<html><head><title>{long}</title></head><body>{BODY_NAME}</body></html>"
        assert _check(W, fl) == "retry"
    lines = [r.getMessage() for r in caplog.records if "not recognised (" in r.getMessage()]
    assert lines == ["open time page 2026-12 not recognised (1 of 3): the page has no title",
                     f'open time page 2026-12 not recognised (2 of 3): title "{long[:80]}"']
    assert BODY_NAME not in "\n".join(r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------- (b) the self re-arm and its back-off
def test_it_rearms_itself_after_15_min_then_30_and_one_good_page_resets_nothing(mk, monkeypatch):  # noqa: F811
    """1.8.5 (g4): (g4-r2) one recognised page between bad runs no longer starts the back-off again."""
    W, fl, pages = _w(mk)
    moves = _moves(W, monkeypatch)
    t0 = W.CLOCK.t
    plan = ["good"] + ["bad"] * 6 + ["good"] + ["bad"] * 3 + ["good"]
    logins, checks = _main(W, fl, pages, monkeypatch, plan, until=t0 + 6 * 3600)
    stops = _stops(moves)
    assert len(stops) == 3, stops
    (s1, n1), (s2, n2), (s3, n3) = stops
    assert logins == [s1 + 900, s2 + 1800, s3 + 3600], (logins, stops)  # 15 min, 30 min, then 1 h: no reset
    assert n1 == f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(s1 + 900)} HST (in 15 min)"
    assert n2 == f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(s2 + 1800)} HST (in 30 min)"
    assert n3 == f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(s3 + 3600)} HST (in 1 h)"
    for s, t in zip((s1, s2, s3), logins):  # stopped: no check and no FLICA load until the self re-arm's login
        assert not [c for c in checks if s < c < t] and not _pot_loads(fl, s, t)
    assert [n for _, st, n in moves if n.startswith("logged in")] == [SELF_LOGIN] * 3
    assert W.S["machine"] in ("idle", "hunting") and "pot_rearm" not in W.S  # the hour of good pages at the end did


def _hour_of_good(W, minutes):
    """A plan (a function of the check's number): the page is recognised for `minutes` after each FLICA login (and
    from the start), then unrecognised until the next login."""
    W.S["login_ts"] = W.CLOCK.t
    return lambda n: "good" if W.CLOCK.t - float(W.S.get("login_ts") or 0) < minutes * 60 else "bad"


@pytest.mark.parametrize("minutes,wait,alerted", [(75, 900, True), (45, 1800, False)])
def test_an_hour_of_good_pages_starts_the_back_off_again_and_less_does_not(mk, monkeypatch, minutes, wait,  # noqa: F811
                                                                           alerted):
    """1.8.5 (g4): (g4-r2) 3 recognised pages in a row over at least 1 h start the back-off again (the next
    stop waits 15 min and alerts the pilot as a new one); 45 min of them do not (30 min, quiet). The checks come
    every 5 to 7 min (not hunting): 75 min always hold one at least an hour after the first."""
    W, fl, pages = _w(mk)
    moves = _moves(W, monkeypatch)
    events = _alerts(W, monkeypatch)
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, _hour_of_good(W, minutes), until=t0 + 5 * 3600)
    stops = _stops(moves)
    assert len(stops) >= 2 and logins[:2] == [stops[0][0] + 900, stops[1][0] + wait], (logins, stops)
    alerts = [n for k, n in events if k == "stopped_*"]
    assert alerts[:2] == ([stops[0][1], stops[1][1]] if alerted else [stops[0][1]]), (alerts, stops)


def test_a_run_of_good_pages_needs_3_of_them_and_an_hour(mk):  # noqa: F811
    W, fl, pages = _w(mk)
    t = W.CLOCK.t
    W.S["pot_rearm"] = {"step": 2, "at": None}
    assert not W.pot_rearm_good(t) and not W.pot_rearm_good(t + 3700)  # two pages over an hour: not yet
    assert W.S["pot_rearm"]["good"] == 2 and W.S["pot_rearm"]["good_at"] == t
    W.pot_unrec_seen()  # an unrecognised page between: the run starts again
    assert W.S["pot_rearm"]["good"] == 0 and W.S["pot_rearm"]["good_at"] is None
    assert not W.pot_rearm_good(t + 3800) and not W.pot_rearm_good(t + 3900) and not W.pot_rearm_good(t + 7300)
    assert W.pot_rearm_good(t + 7400) is True and "pot_rearm" not in W.S  # 4 in a row, from t + 3800: over an hour


def test_the_back_off_goes_15_30_60_120_then_every_4_h_and_costs_few_loads_a_day(mk, monkeypatch):  # noqa: F811
    """The worst case: a pilot hunting (his fastest checks) and his pot page never recognised for a whole day."""
    W, fl, pages = _w(mk)
    W.FLAGS["hunt"] = True
    moves = _moves(W, monkeypatch)
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, ["good", "bad"], until=t0 + 86400 + 4 * 3600)
    stops = _stops(moves)
    waits = [round((t - s) / 60) for (s, _), t in zip(stops, logins)]
    assert waits[:7] == [15, 30, 60, 120, 240, 240, 240], waits
    assert [n.rsplit("(in ", 1)[1] for _, n in stops[:6]] == ["15 min)", "30 min)", "1 h)", "2 h)", "4 h)", "4 h)"]
    day = [t for t in logins if t <= t0 + 86400]
    pots = _pot_loads(fl, t0 - 1, t0 + 86400)
    # a self re-arm costs one login (2 loads) and 3 checks with one pot page each: at most 8 a day, so 40 FLICA loads
    # (and the 4 pot pages before the first stop), under half of one normal hunting hour (a pilot's budget 100 an hour)
    assert len(day) == 8 and _in_any_day(logins) <= 8 and len(pots) <= 3 * len(day) + 4
    assert 2 * len(day) + len(pots) <= 44
    assert [n for _, st, n in moves if n.startswith("logged in")] == [SELF_LOGIN] * len(logins)


def test_a_page_recognised_once_between_bad_runs_makes_8_logins_a_day_and_one_alert(mk, monkeypatch):  # noqa: F811
    """1.8.5 (g4): (g4-r2) good, bad, bad, bad over and over while hunting: before the review each good page
    started the back-off again (74 logins and 75 stop alerts in 24 h). Now it grows as if never recognised."""
    W, fl, pages = _w(mk)
    W.FLAGS["hunt"] = True
    events = _alerts(W, monkeypatch)
    t0 = W.CLOCK.t
    cyc = ["good", "bad", "bad", "bad"]
    logins, checks = _main(W, fl, pages, monkeypatch, lambda n: cyc[(n - 1) % 4], until=t0 + 86400, max_sleeps=20000)
    assert len([t for t in logins if t <= t0 + 86400]) <= 8, len(logins)
    assert [k for k, _ in events].count("stopped_*") == 1, events


def test_at_most_8_self_rearm_logins_in_any_24_h(mk, monkeypatch):  # noqa: F811
    """1.8.5 (g4): (g4-r2) a page recognised for 75 min after each login, then not: each run starts the
    back-off again (15 min), so about 13 self re-arms a day; the day's cap holds them to 8 in any 24 h, the 9th waits
    until the first is a day old, and its note says when."""
    W, fl, pages = _w(mk)  # not hunting: a check every 5 to 7 min (a fast test); the same while hunting
    moves = _moves(W, monkeypatch)
    events = _alerts(W, monkeypatch)
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, _hour_of_good(W, 75), until=t0 + 30 * 3600, max_sleeps=20000)
    assert len(logins) >= 9 and _in_any_day(logins) == 8, logins
    assert logins[8] - logins[0] >= 86400 and logins[8] - logins[0] < 86400 + 5, (logins[0], logins[8])
    capped = [(t, n) for t, n in _stops(moves) if logins[7] < t < logins[8]]
    assert len(capped) == 1 and capped[0][1] == (
        f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(logins[0] + 86400)} HST "
        f"(in {W._pot_rearm_words(logins[0] + 86400 - capped[0][0])})"), capped
    assert " h " in capped[0][1]  # hours and minutes
    # each run's first stop alerts: at most one more than the self re-arms of a day, an hour or more apart
    assert _in_any_day([t for t, _ in _stops(moves)]) <= 9 and [k for k, _ in events].count("stopped_*") >= 9


def test_pause_on_holds_the_self_rearm_until_it_is_off(mk, monkeypatch):  # noqa: F811
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages)
    seen = {}

    def script(i):
        if i == 1:
            _cmd(W, "pause/set", b"ON")
        if i == 2:  # 1.8.5 (g4): (g4-r3) the note says so at once, not only once the time has passed
            seen["early"], seen["early_t"] = W.S["note"], W.CLOCK.t
        if W.CLOCK.t >= s1 + 3 * 3600 and "off" not in seen:
            seen["note"], seen["off"] = W.S["note"], W.CLOCK.t
            _cmd(W, "pause/set", b"OFF")
    logins, checks = _main(W, fl, pages, monkeypatch, ["bad"], until=s1 + 4 * 3600, script=script)
    assert seen["early_t"] < s1 + 900 and seen["early"] == f"{STOP_NOTE}; it re-arms itself once Pause is off", seen
    assert seen["note"] == f"{STOP_NOTE}; it re-arms itself once Pause is off", seen
    assert logins and seen["off"] <= logins[0] < seen["off"] + 60, (logins, seen)
    assert not [c for c in checks if c < logins[0]] and not _pot_loads(fl, s1, logins[0])


def test_a_credentials_save_resets_the_back_off(mk, monkeypatch):  # noqa: F811
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages, rec={"step": 3, "at": None})  # three stops in this run already
    assert W.S["pot_rearm"]["step"] == 4 and W.S["pot_rearm"]["at"] == s1 + 120 * 60  # its next try in 2 h
    monkeypatch.setattr(W, "restart_later", lambda: None)
    json.dump({"username": "u", "password": "p"}, open(W.CREDS_FILE, "w"))
    W.settings_cmd(json.dumps({"username": "u", "password": "p2"}))
    assert W.S["pot_rearm"]["step"] == 1 and W.S["pot_rearm"]["at"] == W.CLOCK.t + 900
    assert W.S["machine"] == "stopped_unexpected"
    assert W.S["note"] == f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(W.CLOCK.t + 900)} HST (in 15 min)"
    W.S["pot_rearm"] = {"step": 2, "at": None}
    W.CLOCK.t += 3600
    W.S.update(machine="idle", note="")
    W.settings_cmd(json.dumps({"username": "u", "password": "p3"}))  # not stopped: the count starts again
    assert "pot_rearm" not in W.S


def test_a_rearm_press_resets_the_back_off(mk, monkeypatch):  # noqa: F811
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages, rec={"step": 3, "at": None})
    assert W.S["pot_rearm"]["at"] == s1 + 7200
    moves = _moves(W, monkeypatch)
    press = {}

    def script(i):
        if i == 1:
            press["t"] = W.CLOCK.t
            _cmd(W, "rearm/press")
    logins, checks = _main(W, fl, pages, monkeypatch, ["bad"], until=s1 + 3 * 3600, script=script)
    stops = _stops(moves)
    assert logins[0] - press["t"] < 60 and logins[0] < s1 + 7200  # the press logs in now
    assert [n for _, st, n in moves if n.startswith("logged in")][:2] == ["logged in (re-arm)", SELF_LOGIN]
    assert logins[1] == stops[0][0] + 900  # failing again after the press: the first step, 15 min


# ---------------------------------------------------------------- the other stops stay permanent
def test_a_captcha_stop_stays_permanent_even_after_a_self_rearm(mk, monkeypatch):  # noqa: F811
    W, fl, pages = _w(mk)
    moves = _moves(W, monkeypatch)
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, ["good", "bad", "bad", "bad", "captcha"], until=t0 + 12 * 3600)
    stops = _stops(moves)
    assert len(logins) == 1 and logins[0] == stops[0][0] + 900  # the unrecognised page's stop re-armed itself
    assert W.S["machine"] == "stopped_unexpected" and W.S["note"].startswith("FLICA showed a CAPTCHA page")
    assert not [c for c in checks if c > logins[0] + 3600]  # then no login and no check for 11 h: permanent


def test_a_stop_of_another_kind_never_rearms_itself(mk, monkeypatch):  # noqa: F811
    W, fl, pages = _w(mk)
    W.S.update(machine="stopped_unexpected", note="3 check errors in a row: boom", pot_rearm={"step": 2, "at": None})
    W.save_state(W.S)
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, ["good"], until=t0 + 10 * 3600)
    assert logins == [] and checks == [] and W.S["machine"] == "stopped_unexpected"


@pytest.mark.parametrize("old_note", [STOP_NOTE, STOP_NOTE + " (still stopped after restart, press Re-arm)"])
def test_a_stop_from_before_1_8_5_rearms_itself_after_the_update(mk, monkeypatch, old_note):  # noqa: F811
    """Kept on purpose: a stop of this kind from before 1.8.5 (its note as it was, or as a restart left it) adopts the
    back-off at the first start of 1.8.5: one FLICA login about 15 min later (Pause on holds it)."""
    W, fl, pages = _w(mk)
    W.S.update(machine="stopped_unexpected", note=old_note)
    W.save_state(W.S)
    t0 = W.CLOCK.t
    seen = {}

    def script(i):
        if i == 1:
            seen["note"] = W.S["note"]
    logins, checks = _main(W, fl, pages, monkeypatch, ["good"], until=t0 + 3600, script=script)
    assert len(logins) == 1 and 900 <= logins[0] - t0 < 910  # the first step from the start (its 2 s wait)
    assert seen["note"] == f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(logins[0])} HST (in 15 min)", seen
    assert W.S["machine"] in ("idle", "hunting") and W.S["pot_rearm"]["at"] is None


def test_only_the_first_stop_of_a_run_alerts_the_pilot(mk, monkeypatch):  # noqa: F811
    W, fl, pages = _w(mk)
    events = []
    monkeypatch.setattr(W, "portal_event", lambda kind, p: events.append(kind))
    W.EXPORT["on"] = True
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, ["good", "bad"], until=t0 + 4 * 3600)
    assert len(logins) >= 2
    assert [k for k in events if k == "stopped_*"] == ["stopped_*"]  # the re-stops after a self re-arm are quiet


# ---------------------------------------------------------------- 1.8.5 (g4): the review's issues
NO_CREDS = "enter your FLICA username and password: dashboard Settings tab"
CAPTCHA_LOGIN = "FLICA asked for captcha/MFA/password change during login"


def test_a_captcha_at_the_self_rearms_own_login_alerts_the_pilot_and_stays(mk, monkeypatch):  # noqa: F811
    """g4-r1: the state stays stopped_unexpected, but it is a new stop: the pilot hears of it (portal, ntfy), and it
    is permanent (no login, no check after it)."""
    W, fl, pages = _w(mk)
    events = _alerts(W, monkeypatch)
    moves = _moves(W, monkeypatch)
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, ["good", "bad"], until=t0 + 12 * 3600, login="blocked")
    stops = _stops(moves)
    assert len(logins) == 1 and logins[0] == stops[0][0] + 900
    assert W.S["machine"] == "stopped_unexpected" and W.S["note"] == CAPTCHA_LOGIN
    assert [k for k, _ in events] == ["stopped_*", "stopped_*"] and events[1][1] == CAPTCHA_LOGIN, events
    assert not [c for c in checks if c > logins[0]] and W.S["pot_rearm"]["at"] is None  # 11 h on: still stopped


def test_flica_refusing_the_details_at_the_self_rearm_stays_blocked_and_alerts(mk, monkeypatch):  # noqa: F811
    """The login form came back (no login error): FLICA refused these details. Never tried again unattended."""
    W, fl, pages = _w(mk)
    events = _alerts(W, monkeypatch)
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, ["good", "bad"], until=t0 + 12 * 3600, login="failed")
    assert len(logins) == 1 and W.S["machine"] == "stopped_login_failed" and W.S.get("flica_refused")
    assert [k for k, _ in events] == ["stopped_*", "stopped_*"], events


def test_a_login_error_at_the_self_rearm_goes_back_on_the_back_off(mk, monkeypatch):  # noqa: F811
    """g4-r5: one load error (a timeout) at the self re-arm's login: no stopped_login_failed waiting for a Re-arm
    press (nor its alert); the stop goes back on its back-off, next step (30 min), and its note says why."""
    W, fl, pages = _w(mk)
    moves = _moves(W, monkeypatch)
    events = _alerts(W, monkeypatch)
    real, n = W.try_login, {"k": 0}

    def try_login(fl_, reason, **kw):
        n["k"] += 1
        fl_.login_error = "TimeoutError" if n["k"] == 1 else None  # Flica.login names a load error so
        return real(fl_, reason, **kw)
    monkeypatch.setattr(W, "try_login", try_login)
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, ["good", "bad", "bad", "bad", "good"], until=t0 + 3 * 3600,
                           login=lambda: "failed" if n["k"] == 1 else "ok")
    stops = _stops(moves)
    assert len(stops) == 1 and logins[0] == stops[0][0] + 900 and 1800 <= logins[1] - logins[0] < 1810, logins
    again = [nt for _, st, nt in moves if "its FLICA login failed" in nt]
    assert again == [f"{STOP_NOTE}; its FLICA login failed (TimeoutError); it re-arms itself at "
                     f"{W.hst_hm(logins[1])} HST (in 30 min)"], again
    assert not [st for _, st, _ in moves if st == "stopped_login_failed"] and W.S["machine"] in ("idle", "hunting")
    assert [k for k, _ in events] == ["stopped_*"], events


def test_a_restart_says_when_it_rearms_itself_and_never_press_rearm(mk, monkeypatch):  # noqa: F811
    """g4-r3: a start (an app restart, a Settings save) no longer adds "press Re-arm" to this stop's note: it says
    the time again, with the minutes left."""
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages)
    W.CLOCK.t = s1 + 300
    seen = {}

    def script(i):
        if i == 1:
            seen["note"] = W.S["note"]
    logins, checks = _main(W, fl, pages, monkeypatch, ["good"], until=s1 + 3600, script=script)
    assert seen["note"] == f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(s1 + 900)} HST (in 10 min)", seen
    assert logins[0] == s1 + 900


def test_pause_says_so_at_once_and_off_brings_the_time_back(mk):  # noqa: F811
    """g4-r3: Pause on before the self re-arm is due: the note says it waits for Pause off at once; Pause off before
    the due time: the time again."""
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages)
    W.FLAGS["pause"] = True
    W.CLOCK.t = s1 + 60
    assert W.pot_rearm_tick() == 3600 and W.S["note"] == f"{STOP_NOTE}; it re-arms itself once Pause is off"
    W.FLAGS["pause"] = False
    W.CLOCK.t = s1 + 120
    assert W.pot_rearm_tick() == 780 and not W.FLAGS["rearm"]
    assert W.S["note"] == f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(s1 + 900)} HST (in 13 min)"


def test_a_stop_of_another_kind_takes_a_pending_self_rearm_away(mk, monkeypatch):  # noqa: F811
    """g4-r4: a stop of another kind set over a pending self re-arm (here the no FLICA details stop main() sets at a
    start) takes it away: it never logs in by itself. 1.8.5 (g4): (g4-rr2) on a pilot's Watcher: the admin's stop
    never has a self re-arm to take."""
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages)
    assert W.S["pot_rearm"]["at"] == s1 + 900
    W.set_machine("stopped_unexpected", NO_CREDS)  # as main() at that start
    assert W.S["pot_rearm"]["at"] is None and W.S["pot_rearm"]["step"] == 1
    W.CLOCK.t = s1 + 901
    assert W.pot_rearm_tick() == 3600 and not W.FLAGS["rearm"]
    W.S["pot_rearm"]["at"] = s1 + 900  # and a time pending under another stop's note (a hand edit) is never used
    assert W.pot_rearm_tick() == 3600 and not W.FLAGS["rearm"]
    W.S.update(machine="stopped_unexpected", note=NO_CREDS)
    W.save_state(W.S)
    logins, checks = _main(W, fl, pages, monkeypatch, ["good"], until=s1 + 6 * 3600)  # a start with that stop
    assert logins == [] and checks == [] and W.S["pot_rearm"]["at"] is None


def test_pause_in_the_last_instant_keeps_the_self_rearm_due(mk, monkeypatch):  # noqa: F811
    """g4-t1: Pause turned on after rearm_claim took the self re-arm, before FLICA is reached (try_login's last look):
    no login, the self re-arm stays due (and is not counted for the day), and it logs in once Pause is off."""
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages)
    real_claim = W.rearm_claim
    done = {}

    def claim():
        ok, note = real_claim()
        if ok and note == W.POT_SELF_REARM_NOTE and "on" not in done:
            done["on"] = W.CLOCK.t
            _cmd(W, "pause/set", b"ON")  # the pilot's tap, in the last instant before the login
        return ok, note
    monkeypatch.setattr(W, "rearm_claim", claim)

    def script(i):
        if "on" in done and "off" not in done and W.CLOCK.t >= done["on"] + 3600:
            done["off"], done["note"], done["day"] = W.CLOCK.t, W.S["note"], list(W.S.get("pot_rearm_day") or [])
            _cmd(W, "pause/set", b"OFF")
    logins, _ = _main(W, fl, pages, monkeypatch, ["bad"], until=s1 + 4 * 3600, script=script)
    assert done["on"] == s1 + 900 and "off" in done, done
    assert done["note"] == f"{STOP_NOTE}; it re-arms itself once Pause is off" and done["day"] == [], done
    assert [t for t in logins if t < done["off"]] == [] and [t for t in logins if t > done["off"]], (logins, done)


def test_the_same_details_saved_while_stopped_bring_the_self_rearm_to_15_min(mk, monkeypatch):  # noqa: F811
    """g4-t2: a save of the same FLICA details does not restart the Watcher: the reset happens in place, and the
    stopped loop's wait follows the new time at once (WAKE)."""
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages, rec={"step": 3, "at": None})
    assert W.S["pot_rearm"]["at"] == s1 + 7200
    monkeypatch.setattr(W, "restart_later", lambda: None)
    json.dump({"username": "u", "password": "p"}, open(W.CREDS_FILE, "w"))
    saved = {}

    def script(i):
        if i == 1:
            saved["t"] = W.CLOCK.t
            W.settings_cmd(json.dumps({"username": "u", "password": "p"}))  # the same details saved again
    logins, _ = _main(W, fl, pages, monkeypatch, ["bad"], until=s1 + 3 * 3600, script=script)
    assert logins and abs(logins[0] - (saved["t"] + 900)) < 5, (logins, saved, s1)


def test_a_credentials_save_never_puts_a_nearer_self_rearm_later(mk, monkeypatch):  # noqa: F811
    """g4-t3: at most 15 min from the save: a self re-arm due in 5 min stays due in 5 min."""
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages)
    monkeypatch.setattr(W, "restart_later", lambda: None)
    json.dump({"username": "u", "password": "p"}, open(W.CREDS_FILE, "w"))
    W.CLOCK.t = s1 + 600
    W.settings_cmd(json.dumps({"username": "u", "password": "p2"}))
    assert W.S["pot_rearm"]["at"] == s1 + 900 and W.S["pot_rearm"]["step"] == 1
    assert W.S["note"] == f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(s1 + 900)} HST (in 5 min)"


def test_the_days_cap_holds_after_a_save_and_a_stale_time(mk, monkeypatch):  # noqa: F811
    """g4-r2: 8 self re-arm logins in the last 24 h (the oldest 23 h ago): the next one waits for the oldest to be a
    day old, whatever asks for it sooner (a credentials save, a time pending from before)."""
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages)
    now = W.CLOCK.t
    W.S["pot_rearm_day"] = [now - 23 * 3600 + 60 * k for k in range(8)]  # free again at now + 1 h
    monkeypatch.setattr(W, "restart_later", lambda: None)
    json.dump({"username": "u", "password": "p"}, open(W.CREDS_FILE, "w"))
    W.settings_cmd(json.dumps({"username": "u", "password": "p2"}))
    assert W.S["pot_rearm"]["at"] == now + 3600 and W.S["note"].endswith("(in 1 h)"), W.S["note"]
    W.S["pot_rearm"]["at"] = s1 + 900  # a stale time (a hand edit, a restart)
    W.CLOCK.t = s1 + 901
    assert 3000 < W.pot_rearm_tick() <= 3600 and not W.FLAGS["rearm"] and W.S["pot_rearm"]["at"] == now + 3600


def test_a_restart_in_the_middle_of_the_self_rearms_login_never_logs_in_at_once(mk, monkeypatch):  # noqa: F811
    """The self re-arm's time is taken (and its login counted for the day) before the login starts: an app restart
    in the middle of it gives the stop the back-off's step again from the start, never a login at once."""
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages)

    def dies():
        raise Stop("the app restarted in the middle of the login")
    logins, _ = _main(W, fl, pages, monkeypatch, ["bad"], until=s1 + 3600, login=dies)
    assert logins == [s1 + 900] and W.S["pot_rearm"]["at"] is None and W.S["pot_rearm_day"] == [s1 + 900]
    t1 = W.CLOCK.t
    logins, _ = _main(W, fl, pages, monkeypatch, ["bad"], until=t1 + 3600)  # the start after it
    assert logins and 900 <= logins[0] - t1 < 910, (logins, t1)


def test_a_rearm_press_pause_cancelled_on_a_captcha_stop_never_rearms_itself(mk, monkeypatch):  # noqa: F811
    """g4-r4: Pause's cancel note ("press Re-arm after turning Pause off") is one this stop can carry too, but over a
    CAPTCHA stop (after an earlier self re-arm of this kind) it never brings a self re-arm back."""
    W, fl, pages = _w(mk)
    W.S.update(machine="stopped_unexpected", note=CAPTCHA_LOGIN, pot_rearm={"step": 2, "at": None})
    W.S["login_ts"] = W.CLOCK.t  # that login just now: a press waits for the pilot's login floor (10 min)
    W.save_state(W.S)
    t0 = W.CLOCK.t
    seen = {}

    def script(i):
        if i == 1:
            _cmd(W, "rearm/press")
        if i == 2:
            _cmd(W, "pause/set", b"ON")  # while the press waits for the floor: cancelled
        if i == 3:
            seen["note"] = W.S["note"]
            _cmd(W, "pause/set", b"OFF")
    logins, checks = _main(W, fl, pages, monkeypatch, ["good"], until=t0 + 6 * 3600, script=script)
    assert seen["note"] == "Re-arm's FLICA login was cancelled by Pause; press Re-arm after turning Pause off", seen
    assert logins == [] and checks == [] and W.S["machine"] == "stopped_unexpected"


# ---------------------------------------------------------------- 1.8.5 (g4): the re-review's issues
def _real_pushes(W, monkeypatch):
    """portal_event as _portal_event builds its record (PT.event_record, the real id), each record sent through the
    real ntfy dedupe (ntfy.Ntfy.send: one push per (kind, id) in DEDUPE_S) with a stub post. (records, results)."""
    import ntfy as NT
    recs, sent = [], []
    push = NT.Ntfy("fw_test_topic_abcdef123456", post=lambda *a, **k: type("R", (), {"status_code": 200})(),
                   sleep=lambda s: None, now=lambda: W.CLOCK.t)

    def ev(kind, p):
        rec = W.PT.event_record(kind, p, len(recs) + 1, W.now_iso())
        recs.append(rec)
        sent.append(push.send(rec))
        return rec
    monkeypatch.setattr(W, "portal_event", ev)
    W.EXPORT["on"] = True
    return recs, sent


def test_a_captcha_at_the_self_rearms_login_reaches_the_pilots_phone(mk, monkeypatch):  # noqa: F811
    """g4-rr1: the CAPTCHA/MFA stop at the self re-arm's own login keeps the state (stopped_unexpected), so before the
    fix its event had the first stop's since, the same id, and ntfy dropped it as a duplicate: one push in all, the
    first stop's. It is a new occurrence now (its own since): a new id, a second push."""
    W, fl, pages = _w(mk)
    recs, sent = _real_pushes(W, monkeypatch)
    t0 = W.CLOCK.t
    first = {}

    def script(i):
        if W.S.get("machine") == "stopped_unexpected" and "since" not in first:
            first["since"] = W.S["since"]
    logins, _ = _main(W, fl, pages, monkeypatch, ["good", "bad"], until=t0 + 3 * 3600, login="blocked",
                      script=script)
    assert len(logins) == 1 and W.S["machine"] == "stopped_unexpected" and W.S["note"] == CAPTCHA_LOGIN
    assert [r["kind"] for r in recs] == ["stopped_*", "stopped_*"], recs
    assert recs[0]["id"] != recs[1]["id"] and sent == ["sent", "sent"], (sent, [r["id"] for r in recs])
    assert W.S["since"] > first["since"]  # the CAPTCHA stop's own time (the card's "since")


def test_a_stop_under_the_same_state_without_alert_keeps_its_since(mk):  # noqa: F811
    """g4-rr1: only an alert is a new occurrence: a note said again (the time left, a login error's back-off) keeps
    the stop's since, so its event id (and the card's since) stay the first stop's."""
    W, fl, pages = _w(mk)
    _stopped(W, fl, pages)
    since = W.S["since"]
    W.set_machine("stopped_unexpected", W.pot_rearm_note(W.CLOCK.t + 600))
    assert W.S["since"] == since
    W.set_machine("stopped_unexpected", CAPTCHA_LOGIN, alert=True)
    assert W.S["since"] > since


def _ha_state(W, monkeypatch):
    """(time, value) of every publish on <prefix>/state (sensor.<prefix>_state, what HA's automation sees)."""
    got = []
    real = W.pub

    def pub(sub, *a, **k):
        if sub == "state":
            got.append((W.CLOCK.t, a[0] if a else k.get("payload")))
        return real(sub, *a, **k)
    monkeypatch.setattr(W, "pub", pub)
    return got


def _into_stop(states, before):
    """The times sensor.<prefix>_state turns to a stopped_ value (HA's 'to:' state trigger), from `before`."""
    out, prev = [], before
    for t, s in states:
        if str(s).startswith("stopped") and s != prev:
            out.append(t)
        prev = s
    return out


def test_the_admins_unrecognised_page_stop_stays_permanent_one_ha_push(mk, monkeypatch):  # noqa: F811
    """g4-rr2: the admin has no portal (quiet and alert never reach him): his stop push is HA's 'Flight Watcher needs
    you' (ha/automations_flight_watcher.yaml), a time-sensitive push whenever sensor.flight_watcher_state turns to a
    stop. Each quiet re-stop after a self re-arm turned it again (9 pushes in 24 h), and a CAPTCHA at the self re-arm's
    login changed nothing HA sees (no push). So the admin's Watcher never re-arms itself: his stop stays as before 1.8.5
    (one push, its own note, no FLICA login or check until his Re-arm), hunting, for a whole day."""
    import yaml
    with open(os.path.join(ROOT, "ha", "automations_flight_watcher.yaml"), encoding="utf-8") as f:
        autos = yaml.safe_load(f)
    needs = [a for a in autos if a.get("alias") == "Flight Watcher needs you"]
    assert needs and needs[0]["triggers"] == [{"entity_id": "sensor.flight_watcher_state", "trigger": "state",
                                               "to": ["stopped_login_failed", "stopped_unexpected"]}]
    W, fl, pages = _w(mk, instance="")
    W.FLAGS["hunt"] = True
    states = _ha_state(W, monkeypatch)
    before = W.S.get("machine")
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, ["good", "bad"], until=t0 + 86400, max_sleeps=20000)
    into = _into_stop(states, before)
    assert len(into) == 1 and logins == [], (into, logins)
    assert W.S["machine"] == "stopped_unexpected" and W.S["note"] == STOP_NOTE and "pot_rearm" not in W.S
    assert not [c for c in checks if c > into[0]] and not _pot_loads(fl, into[0], W.CLOCK.t)


def test_an_admin_stop_from_before_1_8_5_says_press_rearm_at_a_start(mk, monkeypatch):  # noqa: F811
    """g4-rr2: the admin's stop of this kind is never adopted by a back-off at a start: it says press Re-arm, as
    before 1.8.5, and waits for him."""
    W, fl, pages = _w(mk, instance="")
    W.S.update(machine="stopped_unexpected", note=STOP_NOTE)
    W.save_state(W.S)
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, ["good"], until=t0 + 6 * 3600)
    assert logins == [] and checks == [] and W.S["machine"] == "stopped_unexpected"
    assert W.S["note"] == STOP_NOTE + W.RESTART_NOTE and "pot_rearm" not in W.S
