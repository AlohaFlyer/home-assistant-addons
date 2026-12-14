"""1.8.5 (integration review): a pilot's self re-arm after an unrecognised open time page (g4) keeps the record of
his own FLICA logins (S kills), so his next login still gets the longer yield. Synthetic data only."""
from test_fw185_pot_unrec import ANSWERS, _main, _stopped, _w
from test_release_a_flica import mk  # noqa: F401

KILLED = "<html><body>A new session under this account was detected. This session has ended.</body></html>"


def test_self_rearm_keeps_the_kills_record(mk, monkeypatch):
    W, fl, pages = _w(mk)
    s1 = _stopped(W, fl, pages)
    # the pilot logged in to FLICA himself twice in the last 2 h (two yields: 30 min, then 60 min)
    W.S["kills"] = [s1 - 7200, s1 - 3600]
    W.OPTS["yield_cooldown_min"] = 30
    ANSWERS["killed"] = KILLED
    seen = {}

    def script(i):
        if W.S.get("machine") == "yielded" and "cool" not in seen:
            seen["cool"] = round((W.S["yield_until"] - W.CLOCK.t) / 60)
            seen["kills"] = len(W.S.get("kills") or [])
    try:
        logins, checks = _main(W, fl, pages, monkeypatch, ["killed"], until=s1 + 3600, script=script)
    finally:
        ANSWERS.pop("killed", None)
    print("self re-arm logins", [round((t - s1) / 60) for t in logins], "yield", seen)
    assert logins, "no self re-arm"
    # his own logins at s1-2h and s1-1h are still within 6 h: a 3rd kill yields 2 h (30 min x 4), as before the stop
    assert seen.get("kills") == 3, seen
    assert seen.get("cool", 0) >= 115, seen


def test_control_no_stop(mk, monkeypatch):
    W, fl, pages = _w(mk)
    t0 = W.CLOCK.t
    W.S["kills"] = [t0 - 7200, t0 - 3600]
    W.OPTS["yield_cooldown_min"] = 30
    ANSWERS["killed"] = KILLED
    seen = {}

    def script(i):
        if W.S.get("machine") == "yielded" and "cool" not in seen:
            seen["cool"] = round((W.S["yield_until"] - W.CLOCK.t) / 60)
            seen["kills"] = len(W.S.get("kills") or [])
    try:
        _main(W, fl, pages, monkeypatch, ["killed"], until=t0 + 600, script=script)
    finally:
        ANSWERS.pop("killed", None)
    print("control yield", seen)
    assert seen == {"cool": 120, "kills": 3}, seen
