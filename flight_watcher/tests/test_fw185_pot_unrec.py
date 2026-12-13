"""1.8.5 (g4): an open time page is_pot_page does not recognise, 3 checks in a row, stops the Watcher as before, but no
longer for good (James's instance sat stopped Dec 10 to 13, 2026 while Ryan's read the same pot). Each unrecognised
page logs one line with its <title> only (never body text: pages carry names). The stop re-arms itself (Re-arm's
path: one FLICA login) after 15 min, then 30 min, 1 h, 2 h, then every 4 h while it keeps failing; a recognised page,
a Re-arm press or a FLICA credentials save starts the back-off again; Pause on holds it. Every other stop (CAPTCHA,
MFA, layout change, 3 check errors) stays permanent. FLICA is never reached: a fake browser answers with synthetic
pages (made-up pairings H39xx, "Doe, Jane" 10001) on a fake clock."""
import json
import logging

from test_fw181_pot_month import DEC, NOT_OPEN, STUBS, at, page
from test_release_a_flica import mk, real_fl  # noqa: F401
from test_release_a_review import Stop, _cmd, _run_main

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


def _main(W, fl, pages, monkeypatch, plan, until, script=None):
    """The real main() and the real check() on the fake browser: check n reads ANSWERS[plan[n]] (the last entry
    repeats). Ends at the first loop sleep once the clock is past until. Returns (logins, checks): their times."""
    orig = W.check
    n = {"c": 0}

    def chk():
        n["c"] += 1
        pages["003.153"] = ANSWERS[plan[min(n["c"], len(plan)) - 1]]
        return orig(fl)

    def tick(i):
        if script:
            script(i)
        if W.CLOCK.t > until:
            raise Stop("done")
    return _run_main(W, monkeypatch, tick, login="ok", check=chk, max_sleeps=3000)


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
def test_the_stop_rearms_itself_after_15_min_then_30_and_a_good_page_resets_it(mk, monkeypatch):  # noqa: F811
    W, fl, pages = _w(mk)
    moves = _moves(W, monkeypatch)
    t0 = W.CLOCK.t
    plan = ["good"] + ["bad"] * 6 + ["good"] + ["bad"] * 3 + ["good"]
    logins, checks = _main(W, fl, pages, monkeypatch, plan, until=t0 + 6 * 3600)
    stops = _stops(moves)
    assert len(stops) == 3, stops
    (s1, n1), (s2, n2), (s3, n3) = stops
    assert logins == [s1 + 900, s2 + 1800, s3 + 900], (logins, stops)  # 15 min, 30 min, reset: 15 min again
    assert n1 == f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(s1 + 900)} HST (in 15 min)"
    assert n2 == f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(s2 + 1800)} HST (in 30 min)"
    assert n3 == f"{STOP_NOTE}; it re-arms itself at {W.hst_hm(s3 + 900)} HST (in 15 min)"
    for s, t in zip((s1, s2, s3), logins):  # stopped: no check and no FLICA load until the self re-arm's login
        assert not [c for c in checks if s < c < t] and not _pot_loads(fl, s, t)
    assert [n for _, st, n in moves if n.startswith("logged in")] == [SELF_LOGIN] * 3
    assert W.S["machine"] in ("idle", "hunting") and "pot_rearm" not in W.S  # the good page at the end reset it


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
    # a self re-arm costs one login (2 loads) and 3 checks with one pot page each: at most 9 a day, under 50 FLICA
    # loads in all, about half of one normal hunting hour (a check every 30 to 50 s; a pilot's budget 100 an hour)
    assert 8 <= len(day) <= 9 and len(pots) <= 3 * len(day) + 4
    assert 2 * len(day) + len(pots) < 50
    assert [n for _, st, n in moves if n.startswith("logged in")] == [SELF_LOGIN] * len(logins)


def test_pause_on_holds_the_self_rearm_until_it_is_off(mk, monkeypatch):  # noqa: F811
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages)
    seen = {}

    def script(i):
        if i == 1:
            _cmd(W, "pause/set", b"ON")
        if W.CLOCK.t >= s1 + 3 * 3600 and "off" not in seen:
            seen["note"], seen["off"] = W.S["note"], W.CLOCK.t
            _cmd(W, "pause/set", b"OFF")
    logins, checks = _main(W, fl, pages, monkeypatch, ["bad"], until=s1 + 4 * 3600, script=script)
    assert seen["note"] == f"{STOP_NOTE}; it re-arms itself once Pause is off", seen
    assert logins and seen["off"] <= logins[0] < seen["off"] + 60, (logins, seen)
    assert not [c for c in checks if c < logins[0]] and not _pot_loads(fl, s1, logins[0])


def test_a_credentials_save_resets_the_back_off(mk, monkeypatch):  # noqa: F811
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages, rec={"step": 3, "at": None})  # three stops in this run already
    assert W.S["pot_rearm"] == {"step": 4, "at": s1 + 120 * 60}  # its next try in 2 h
    monkeypatch.setattr(W, "restart_later", lambda: None)
    json.dump({"username": "u", "password": "p"}, open(W.CREDS_FILE, "w"))
    W.settings_cmd(json.dumps({"username": "u", "password": "p2"}))
    assert W.S["pot_rearm"] == {"step": 1, "at": W.CLOCK.t + 900} and W.S["machine"] == "stopped_unexpected"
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


def test_a_stop_from_before_1_8_5_rearms_itself_after_the_update(mk, monkeypatch):  # noqa: F811
    W, fl, pages = _w(mk)
    W.S.update(machine="stopped_unexpected", note=STOP_NOTE)
    W.save_state(W.S)
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, ["good"], until=t0 + 3600)
    assert len(logins) == 1 and 900 <= logins[0] - t0 < 910  # the first step from the start (its 2 s wait)
    assert W.S["machine"] in ("idle", "hunting") and "pot_rearm" not in W.S


def test_only_the_first_stop_of_a_run_alerts_the_pilot(mk, monkeypatch):  # noqa: F811
    W, fl, pages = _w(mk)
    events = []
    monkeypatch.setattr(W, "portal_event", lambda kind, p: events.append(kind))
    W.EXPORT["on"] = True
    t0 = W.CLOCK.t
    logins, checks = _main(W, fl, pages, monkeypatch, ["good", "bad"], until=t0 + 4 * 3600)
    assert len(logins) >= 2
    assert [k for k in events if k == "stopped_*"] == ["stopped_*"]  # the re-stops after a self re-arm are quiet
