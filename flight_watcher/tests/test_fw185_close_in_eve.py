"""1.8.5 (g6, audit R4A-3; Ryan's yes of Dec 13, 2026: one more FLICA page load a check, only on a bid period's last
day, HST): the next bid period's close-in folder on its eve. The Watcher read the close-in folder of today's bid period
only, so the next period's first-day close-in trips were seen from its first day. On a bid period's last day (HST:
Dec 1 for November, Dec 31 for December) each check now also reads the next period's close-in folder once its BCID is
known (learned, named by a menu, or derived +1 from today's), with the same parsing, finds, alerts and first-read
baseline (no alert flood); at the next period's first day it becomes the close-in folder with its baseline. Its
trips' pairing pages, pickups and schedule triggers wait for that day (no load beyond the one page). The FLICA
accounting counts the page (pot_pages, close_in_h, check_tokens, opt_cap, the host pace) on every instance.
Bid periods: November Nov 1 to Dec 1, December Dec 2 to 31, January Jan 1 to 30. Synthetic data only: made-up pairings
H39xx, no names, no FLICA (a fake browser answers)."""
import json
import os

import pytest

import pot as P
from test_fw181_pot_month import DEC, JAN, NOT_OPEN, NOV_D1, STUBS, at, page
from test_release_a_flica import mk, real_fl  # noqa: F401

LAB = "Close in Opentime: &lt;16 Hrs to RPT"
PERIODS = (("2026-11", "2026-11-01", "2026-12-01"), ("2026-12", "2026-12-02", "2026-12-31"),
           ("2027-01", "2027-01-01", "2027-01-30"))


def _menu(*months):
    """A left menu naming each (month word, pot BCID, close-in BCID or '') (shape and words made up)."""
    pot = "".join(f'<div>{w}</div>'
                  f'<a href="/full/mobileopentimepot.cgi?BCID={p}&amp;From=MainMenu">View Opentime Pot</a>'
                  for w, p, _ in months)
    ci = "".join(f'<b>{LAB}</b><div>{w}</div>'
                 f'<a href="/full/mobileopentimepot.cgi?BCID={c}&amp;From=MainMenu">View Opentime Pot</a>'
                 for w, _, c in months if c)
    return f"<html><body><b>OPEN TIME- Add/Swap/Drop requests</b>{pot}{ci}</body></html>"


def _periods(W):
    """The pairing files' period bounds, as pdfs.py writes them."""
    os.makedirs(W.CARD_PAIRINGS, exist_ok=True)
    for m, a, b in PERIODS:
        with open(os.path.join(W.CARD_PAIRINGS, f"pairings_{m}.json"), "w") as f:
            json.dump({"start": a, "end": b, "cols": [], "rows": []}, f)


def _watcher(mk, inst, t, pages, menu, details=(), real=()):  # noqa: F811
    """A Watcher (This month) whose pairing pages are real reads (pot_details, enrich): the rows in `details` have
    their pairing pages on hand already, so any pairing page load in a check shows in its loads. 1.8.5 (g6) review:
    menu may be a callable (the menu now), real names more reads left real (requests_check: empty request lists).
    A page may be an Exception (the read fails)."""
    W = mk(inst, t=t)
    for f in STUBS:
        if f not in ("pot_details", "enrich", *real):
            setattr(W, f, lambda *a, **k: None)
    W.crew_index_check = lambda *a, **k: "ok"
    W.S["pot_month"], W.S["pot_urls"] = "This month", {}
    W.row_date = lambda s, today=None: P.row_date(s, today or W.local_now().date())
    _periods(W)
    W.S["details"] = {k: {**{f: "" for f in W.DETAIL_FIELDS}, "duties": []} for k in details}

    def answer(u):
        if "leftmenu" in u:
            return menu() if callable(menu) else menu
        if "opentimepot" in u:
            return pages.get(W.bcid(u), NOT_OPEN)
        if "mobileotrequest" in u:
            return "<html><body>open time requests</body></html>"  # an empty request list
        if "TB_MyRequests" in u:
            return "<html><body>my requests</body></html>"
        return "<html><body>Check In: 08:00</body></html>"
    return W, real_fl(W, answer)


def _check(W, fl, t):
    """One check at t: (result, every FLICA load it made, the open time pages among them as BCIDs)."""
    W.CLOCK.t = t
    n = len(fl.loads)
    W.RUN.update(check=True, aborted="", skipped=set())
    try:
        res = W.check(fl)
    finally:
        W.RUN["check"] = False
    loads = [u for _, u in fl.loads[n:]]
    return res, loads, [W.bcid(u) for u in loads if "mobileopentimepot" in u]


def _new(W):
    return [(e["pairing"], e.get("folder"), e.get("month")) for e in
            (json.loads(p) for t, p in W.MQ.msgs if t == f"{W.T}/event/new_pairing")]


def _find(W, k):
    r = W.DB.db.execute("SELECT month, gone_at FROM finds WHERE key=?", (k,)).fetchone()
    return dict(zip(("month", "gone_at"), r)) if r else None


def _keys(rows):
    return [f"{p}|{s}" for p, s in rows]


DEC_CI = [("H3941", "31Dec")]  # a December close-in trip (reports inside 16 h on Dec 31)


@pytest.mark.parametrize("inst", ["", "pilot2"])
def test_dec_31_also_reads_januarys_close_in_folder_one_more_load_a_check(mk, inst):  # noqa: F811
    """Ryan's Watcher and a pilot's. Dec 30 reads December's close-in folder 008.153 only. Dec 31, December's last day:
    each check reads January's 008.154 too (derived +1: the menu names December's only), exactly one more FLICA load a
    check (no pairing page of its trips). Its first read is its baseline (no alert); a January trip that shows on its
    second read alerts once, as a close-in find; a find that leaves it is stamped gone with no pickup load; neither
    folder's read stamps the other's finds gone. Jan 1 reads one folder, January's, with the baseline of its eve, so a
    trip that came overnight alerts at the first check."""
    pages = {"003.153": page(DEC), "003.154": page(JAN), "008.153": page(DEC_CI), "008.154": page([("H3931", "01Jan")])}
    menu = _menu(("December", "003.153", "008.153"))
    W, fl = _watcher(mk, inst, at(2026, 12, 30, 12), pages, menu, details=_keys(DEC + DEC_CI))
    W.S["schedule"] = {"2027-01": {"items": [{"trip": "H3931", "start": "2027-01-01", "end": "2027-01-02"}]}}
    res, _, ot = _check(W, fl, at(2026, 12, 30, 12))
    assert res == "ok" and ot == ["003.153", "008.153"]
    assert (W.S["close_in"]["bcid"], W.S["close_in_bcid"]) == ("008.153", "008.153")
    pages["008.153"] = page(DEC_CI + [("H3942", "31Dec")])  # a December close-in find
    res, _, ot = _check(W, fl, at(2026, 12, 30, 12, 5))
    assert ot == ["003.153", "008.153"] and _new(W) == [("H3942", "close-in", "closein")]
    res, dec30, ot = _check(W, fl, at(2026, 12, 30, 12, 10))
    assert res == "ok" and ot == ["003.153", "008.153"] and len(dec30) == 2  # Dec 30: one close-in folder
    assert W.close_in_n() == 1 and "close_in_next" not in W.S

    res, dec31, ot = _check(W, fl, at(2026, 12, 31, 0, 10))  # December's last day (HST)
    assert W.this_month_key() == "2026-12"
    assert res == "ok" and ot == ["003.153", "008.153", "008.154"]
    assert len(dec31) == len(dec30) + 1  # exactly one more FLICA load a check
    st = W.S["close_in_next"]
    assert (st["period"], st["bcid"], st["how"], st["verified"]) == ("2027-01", "008.154", "derived", True)
    assert (W.S["close_in"]["bcid"], W.S["close_in_bcid"]) == ("008.153", "008.153")  # today's folder stays
    assert len(_new(W)) == 1  # January's folder: its first read sets its baseline only
    rows = W.MQ.last(f"{W.T}/pot/state")["pairings"]
    assert {r["pairing"]: (r.get("src"), r.get("folder")) for r in rows if r.get("src") == "C"} == {
        "H3941": ("C", "close-in"), "H3942": ("C", "close-in"), "H3931": ("C", "close-in")}

    pages["008.154"] = page([("H3931", "01Jan"), ("H3932", "01Jan")])
    res, loads, ot = _check(W, fl, at(2026, 12, 31, 0, 20))
    assert ot == ["003.153", "008.153", "008.154"] and len(loads) == len(dec30) + 1
    assert _new(W)[1:] == [("H3932", "close-in", "closein")]
    res, loads, ot = _check(W, fl, at(2026, 12, 31, 0, 30))
    assert len(loads) == len(dec30) + 1 and _new(W)[1:] == [("H3932", "close-in", "closein")]  # once
    assert _find(W, "H3932|01Jan") == {"month": "closein", "gone_at": None}  # today's read never stamps it gone
    assert _find(W, "H3942|31Dec") == {"month": "closein", "gone_at": None}  # nor the eve's read December's
    assert W._trig()["b"] == {}  # his own January trip in the folder: no schedule read on the eve (loads)

    pages["008.154"] = page([("H3931", "01Jan")])  # H3932 left January's folder
    res, loads, ot = _check(W, fl, at(2026, 12, 31, 0, 40))
    assert len(loads) == len(dec30) + 1
    assert _find(W, "H3932|01Jan")["gone_at"] and "H3932|01Jan" not in W.S.get("pickup_pending", {})
    assert _find(W, "H3942|31Dec")["gone_at"] is None

    pages["008.154"] = page([("H3931", "01Jan"), ("H3933", "01Jan")])  # came overnight
    res, _, ot = _check(W, fl, at(2027, 1, 1, 0, 10))  # January's bid period
    assert W.this_month_key() == "2027-01"
    assert res == "ok" and ot == ["003.154", "008.154"]  # one close-in folder, January's
    assert (W.S["close_in"]["bcid"], W.S["close_in_bcid"]) == ("008.154", "008.154") and "close_in_next" not in W.S
    assert _new(W)[1:] == [("H3932", "close-in", "closein"), ("H3933", "close-in", "closein")]
    res, _, ot = _check(W, fl, at(2027, 1, 1, 0, 20))
    assert ot == ["003.154", "008.154"] and len(_new(W)) == 3


@pytest.mark.parametrize("inst", ["", "pilot2"])
def test_dec_1_is_novembers_last_day_both_folders_read(mk, inst):  # noqa: F811
    """November's bid period runs Nov 1 to Dec 1: Nov 30 reads November's close-in folder 008.152 only, Dec 1 reads
    November's and December's 008.153 (the one the menu names for December), and Dec 2 December's only. A December
    trip in it on Dec 1 alerts after its first read, and a draft of a December close-in trip names 008.153 on Dec 1
    (1.8.2: it named none, December's folder was not read)."""
    pages = {"003.152": page(NOV_D1), "003.153": page(DEC), "008.152": page(), "008.153": page([("H3951", "02Dec")])}
    menu = _menu(("November", "003.152", "008.152"), ("December", "003.153", "008.153"))
    W, fl = _watcher(mk, inst, at(2026, 11, 30, 12), pages, menu, details=_keys(NOV_D1 + DEC))
    res, _, ot = _check(W, fl, at(2026, 11, 30, 12))
    assert res == "ok" and ot == ["003.152", "008.152"]
    res, nov30, ot = _check(W, fl, at(2026, 11, 30, 23, 50))
    assert ot == ["003.152", "008.152"] and W.draft_close_in("2026-12") is None
    res, dec1, ot = _check(W, fl, at(2026, 12, 1, 0, 10))
    assert W.this_month_key() == "2026-11" and ot == ["003.152", "008.152", "008.153"]
    assert len(dec1) == len(nov30) + 1
    st = W.S["close_in_next"]
    assert (st["period"], st["bcid"], st["how"]) == ("2026-12", "008.153", "menu") and _new(W) == []
    assert W.draft_close_in("2026-12") == "008.153" and W.draft_close_in("2026-11") == "008.152"
    pages["008.153"] = page([("H3951", "02Dec"), ("H3952", "02Dec")])
    res, loads, ot = _check(W, fl, at(2026, 12, 1, 0, 20))
    assert ot == ["003.152", "008.152", "008.153"] and len(loads) == len(nov30) + 1
    assert _new(W) == [("H3952", "close-in", "closein")]
    res, _, ot = _check(W, fl, at(2026, 12, 2, 0, 10))
    assert W.this_month_key() == "2026-12" and ot == ["003.153", "008.153"]
    assert (W.S["close_in"]["bcid"], W.S["close_in_bcid"]) == ("008.153", "008.153")
    assert _new(W) == [("H3952", "close-in", "closein")]


def test_a_next_folder_that_is_no_open_time_page_rests_and_never_touches_todays(mk):  # noqa: F811
    """January's derived 008.154 answers no open time page (not open yet): after CLOSE_IN_BAD_MAX reads it rests
    CLOSE_IN_NEXT_REST_S (no load, not counted in the pace), then is read again; today's folder is never dropped."""
    pages = {"003.153": page(DEC), "008.153": page()}
    W, fl = _watcher(mk, "", at(2026, 12, 31, 0, 10), pages, _menu(("December", "003.153", "008.153")),
                     details=_keys(DEC))
    t = at(2026, 12, 31, 0, 10)
    for i in range(W.CLOSE_IN_BAD_MAX):
        _, _, ot = _check(W, fl, t + 600 * i)
        assert ot == ["003.153", "008.153", "008.154"]
    assert not W.S["close_in_next"].get("verified") and W.close_in_n() == 1
    _, _, ot = _check(W, fl, t + 600 * W.CLOSE_IN_BAD_MAX)
    assert ot == ["003.153", "008.153"]  # resting
    assert (W.S["close_in"]["bcid"], W.S["close_in_bcid"]) == ("008.153", "008.153")
    pages["008.154"] = page()  # FLICA opened it
    _, _, ot = _check(W, fl, t + 600 * W.CLOSE_IN_BAD_MAX + W.CLOSE_IN_NEXT_REST_S)
    assert ot == ["003.153", "008.153", "008.154"] and W.S["close_in_next"]["verified"]


def _known(W, t):
    W.CLOCK.t = t
    W.S["pot_month"] = "This month"
    W.S["pot_urls"] = {"2026-12": W.mobile_pot_url("003.153")}
    W.S["close_in"] = {"bcid": "008.153", "verified": True, "menu_at": t}
    W.S["close_in_bcid"] = "008.153"
    W.S["freq"] = {"hunt_s": 5, "normal_min": 1}


@pytest.mark.parametrize("hunt", [False, True])
def test_the_flica_accounting_counts_the_eves_page_on_each_instance(mk, hunt):  # noqa: F811
    """The pilot's budget (100 an hour) and the admin's host pace count the next period's folder on its eve: a page of
    each normal check (pot_pages), its reads an hour while hunting (close_in_h: 24, not 12), the loads a check needs
    to start (check_tokens) and the room left for optional reads (opt_cap). Dec 30 and Jan 1: as before."""
    P2 = mk("pilot2")
    _periods(P2)
    P2.FLAGS["hunt"] = hunt
    seen = {}
    for day, t in (("dec30", at(2026, 12, 30, 12)), ("dec31", at(2026, 12, 31, 12)), ("jan1", at(2027, 1, 1, 0, 30))):
        _known(P2, t)
        seen[day] = (P2.close_in_n(), P2.pot_pages(), P2.close_in_h(), P2.check_tokens())
    one, two = (1, 1, 12.0) if hunt else (1, 2, 0.0), (2, 1, 24.0) if hunt else (2, 3, 0.0)
    assert seen["dec30"][:3] == one and seen["jan1"][:3] == one and seen["dec31"][:3] == two
    assert seen["dec31"][3] == seen["dec30"][3] + 1 == seen["jan1"][3] + 1
    _known(P2, at(2026, 12, 30, 12))
    before = P2.budget_pace_s()
    _known(P2, at(2026, 12, 31, 12))
    room = 100 - 2 * P2.SCHED_TRIES_PER_READ - P2.GATE_CHECK_TOKENS - P2.opt_hour() - P2.close_in_h()
    assert P2.budget_pace_s() == pytest.approx(P2.pot_pages() * 3600 / room) and P2.budget_pace_s() > before
    assert P2.opt_cap() == P2.opt_hour()  # the pace keeps the optional reads' hour with the eve's page counted
    A = mk("")
    _periods(A)
    A.FLAGS["hunt"] = hunt
    _known(A, at(2026, 12, 30, 12))
    before = A.host_pace_s()
    _known(A, at(2026, 12, 31, 12))
    room = 480 - 4 * A.SCHED_TRIES_PER_READ - A.GATE_CHECK_TOKENS - A.ADMIN_OPT_RESERVE_H - (12 if hunt else 0)
    assert A.host_pace_s() == pytest.approx(A.pot_pages() * 3600 / room) and A.host_pace_s() > before
    assert A.budget_pace_s() == 0 and A.opt_cap() is None  # the admin has no budget of his own


# ---------------------------------------------------------------- 1.8.5 (g6) review
def _eve(mk, t, pages, menu, real=()):  # noqa: F811
    """Ryan's Watcher on December's last bid days: December's pot 003.153 and close-in folder 008.153 (the menu names
    December's), January's derived close-in folder 008.154."""
    pages = {"003.153": page(DEC), "003.154": page(JAN), "008.153": page(DEC_CI), "008.154": page([("H3931", "01Jan")]),
             **pages}
    W, fl = _watcher(mk, "", t, pages, menu, details=_keys(DEC + DEC_CI), real=real)
    return W, fl, pages


def _menu_reads(W, loads):
    return [u for u in loads if "leftmenu" in u]


def test_a_menus_name_on_the_eve_replaces_a_guess_already_read(mk):  # noqa: F811
    """Review R1 (pot_pick's order: the menu's name first). Dec 31 00:10 reads January's derived 008.154 (an open time
    page of the category, so learned). The day's menu read (Dec 31 12:10, a day after Dec 30's) names January's
    close-in folder 009.154: that check reads 009.154 (its first read is its baseline: no alert), never 008.154 again.
    Jan 1 it is the close-in folder with that baseline (no menu read needed), so a trip that came to it overnight
    alerts at the first check. Before the fix the guess was kept and rolled over; the menu's folder was read a day
    later as a first read, so that trip never alerted."""
    menu = {"m": _menu(("December", "003.153", "008.153"))}
    W, fl, pages = _eve(mk, at(2026, 12, 30, 12, 5), {"009.154": page([("H3961", "01Jan")])}, lambda: menu["m"])
    _, loads, _ = _check(W, fl, at(2026, 12, 30, 12, 5))
    assert len(_menu_reads(W, loads)) == 1  # the day's menu read
    _, loads, ot = _check(W, fl, at(2026, 12, 31, 0, 10))
    assert ot == ["003.153", "008.153", "008.154"] and not _menu_reads(W, loads)
    assert (W.S["close_in_next"]["how"], W.S["close_in_next"]["verified"]) == ("derived", True)
    menu["m"] = _menu(("December", "003.153", "008.153"), ("January", "003.154", "009.154"))
    _, loads, ot = _check(W, fl, at(2026, 12, 31, 12, 10))
    assert len(_menu_reads(W, loads)) == 1 and W.S["close_in_named"]["154"] == "009.154"
    assert ot == ["003.153", "008.153", "009.154"]
    st = W.S["close_in_next"]
    assert (st["bcid"], st["how"], st["verified"], st["baseline"]) == ("009.154", "menu", True, ["H3961|01Jan"])
    assert _new(W) == []
    _, _, ot = _check(W, fl, at(2026, 12, 31, 12, 20))
    assert ot == ["003.153", "008.153", "009.154"]
    pages["009.154"] = page([("H3961", "01Jan"), ("H3962", "01Jan")])  # came overnight
    _, loads, ot = _check(W, fl, at(2027, 1, 1, 0, 10))
    assert ot == ["003.154", "009.154"] and not _menu_reads(W, loads)  # named by the menu: settled
    assert (W.S["close_in"]["bcid"], W.S["close_in_bcid"]) == ("009.154", "009.154")
    assert not W.S["close_in"].get("eve_guess") and _new(W) == [("H3962", "close-in", "closein")]


def test_a_guess_taken_over_at_the_new_period_is_settled_by_the_next_menu_read(mk):  # noqa: F811
    """Review R1: a folder read on its eve as a guess (derived +1: no menu named one for January) becomes the close-in
    folder at January's first day, but not settled: the menu is read again CLOSE_IN_GAP_S (6 h) after its last read,
    as before 1.8.5 when a new bid period's folder was looked for then, not a day later. A folder the menu names for
    January then replaces the guess (its own baseline); one that names none settles it (a menu read a day)."""
    menu = {"m": _menu(("December", "003.153", "008.153"))}
    W, fl, pages = _eve(mk, at(2026, 12, 30, 20), {"009.154": page([("H3961", "01Jan")])}, lambda: menu["m"])
    _check(W, fl, at(2026, 12, 30, 20))
    _check(W, fl, at(2026, 12, 31, 0, 10))
    _, loads, _ = _check(W, fl, at(2026, 12, 31, 20, 5))  # the day's menu read names no January folder
    assert len(_menu_reads(W, loads)) == 1 and W.S["close_in_next"]["how"] == "learned"  # 008.154, verified
    menu["m"] = _menu(("December", "003.153", "008.153"), ("January", "003.154", "009.154"))  # after the eve's
    _, loads, ot = _check(W, fl, at(2027, 1, 1, 0, 10))  # 4 h after the last menu read: not yet
    assert ot == ["003.154", "008.154"] and not _menu_reads(W, loads)
    assert (W.S["close_in"]["bcid"], W.S["close_in"]["via"]) == ("008.154", "eve read")  # a guess: not settled
    _, loads, ot = _check(W, fl, at(2027, 1, 1, 2, 10))  # 6 h after it: the menu names January's 009.154
    assert len(_menu_reads(W, loads)) == 1 and ot == ["003.154", "009.154"]
    assert (W.S["close_in"]["bcid"], W.S["close_in_bcid"]) == ("009.154", "009.154")
    assert not W.S["close_in"].get("eve_guess") and _new(W) == []  # its first read: its baseline
    _, loads, ot = _check(W, fl, at(2027, 1, 1, 8, 20))
    assert not _menu_reads(W, loads) and ot == ["003.154", "009.154"]  # settled: a menu read a day

    menu["m"] = _menu(("December", "003.153", "008.153"))  # the same, with a menu that never names January's
    W, fl, pages = _eve(mk, at(2026, 12, 30, 20), {}, lambda: menu["m"])
    for t in (at(2026, 12, 30, 20), at(2026, 12, 31, 0, 10), at(2026, 12, 31, 20, 5), at(2027, 1, 1, 0, 10)):
        _check(W, fl, t)
    _, loads, ot = _check(W, fl, at(2027, 1, 1, 2, 10))
    assert len(_menu_reads(W, loads)) == 1 and ot == ["003.154", "008.154"]
    assert W.S["close_in"]["bcid"] == "008.154" and not W.S["close_in"].get("eve_guess")
    _, loads, _ = _check(W, fl, at(2027, 1, 1, 8, 20))
    assert not _menu_reads(W, loads)


CAPTCHA = '<html><body><div class="g-recaptcha"></div>I am not a robot</body></html>'
BLOCKED = "<html><body>Please enter the verification code</body></html>"
KILLED = "<html><body>A new session under this account was detected</body></html>"
EXPIRED = "<html><body>Your session has expired</body></html>"


@pytest.mark.parametrize("stop, res", [(KILLED, "killed"), (EXPIRED, "needs_login"), (BLOCKED, "stop"),
                                       (CAPTCHA, "stop")])
def test_a_stop_page_on_the_eves_read_ends_the_pass(mk, stop, res):  # noqa: F811
    """Review G6-T1: a stop page on the next period's folder ends the pass like one on today's folder: a session taken
    over elsewhere yields ('killed'), an expired one logs in again, a captcha or MFA page stops the Watcher (never
    answered). No page is loaded after it in that check (CLAUDE.md: one FLICA session, never past a CAPTCHA)."""
    W, fl, pages = _eve(mk, at(2026, 12, 31, 0, 10), {}, _menu(("December", "003.153", "008.153")))
    ran = []
    W.tradeboard_check = lambda *a, **k: ran.append(1)  # a read after the close-in folders
    assert _check(W, fl, at(2026, 12, 31, 0, 10))[0] == "ok" and ran == [1]
    pages["008.154"] = stop
    r, loads, ot = _check(W, fl, at(2026, 12, 31, 0, 20))
    assert r == res and ot == ["003.153", "008.153", "008.154"] and ran == [1]
    assert W.bcid(loads[-1]) == "008.154"  # its page was the check's last load
    if res == "stop":
        assert W.S["machine"] == "stopped_unexpected" and "close-in" in W.S["note"]


def test_hunting_the_eves_folder_is_read_at_most_every_close_in_read_s(mk):  # noqa: F811
    """Review G6-T2: hunting, the next period's folder keeps today's limit (FW-0035: at most every CLOSE_IN_READ_S,
    the 12 an hour close_in_h counts for each folder, 24 on the eve), never a load each check; between its reads the
    rows of its last good read stay in the pot."""
    W, fl, pages = _eve(mk, at(2026, 12, 31, 0, 10), {}, _menu(("December", "003.153", "008.153")))
    W.FLAGS["hunt"] = True
    t, seen = at(2026, 12, 31, 0, 10), []
    for i in range(7):
        _, _, ot = _check(W, fl, t + 60 * i)
        seen.append((ot.count("008.153"), ot.count("008.154")))
        rows = W.MQ.last(f"{W.T}/pot/state")["pairings"]
        assert {r["pairing"] for r in rows if r.get("src") == "C"} == {"H3941", "H3931"}
    assert seen[:5] == [(1, 1)] + [(0, 0)] * 4 and [b for _, b in seen].count(1) == 2  # read again after 5 min
    assert W.close_in_h() == 24.0


@pytest.mark.parametrize("fail", [RuntimeError("timeout"), "<html><body>Bid period not available</body></html>",
                                  "<html><body>Please wait</body></html>"])
def test_a_failed_eve_read_leaves_its_finds_alone(mk, fail):  # noqa: F811
    """Review G6-T3: when the next period's folder's read fails (an error, a page that is no open time page, a page
    classify skips), today's folder's read, which files its finds under the same key, never stamps the eve's finds
    gone: they stay open and in the pot until a good read of their folder says otherwise."""
    W, fl, pages = _eve(mk, at(2026, 12, 31, 0, 10), {}, _menu(("December", "003.153", "008.153")))
    _check(W, fl, at(2026, 12, 31, 0, 10))  # its baseline
    pages["008.154"] = page([("H3931", "01Jan"), ("H3932", "01Jan")])
    _check(W, fl, at(2026, 12, 31, 0, 20))
    assert _new(W) == [("H3932", "close-in", "closein")] and _find(W, "H3932|01Jan")["gone_at"] is None
    pages["008.154"] = fail
    res, _, ot = _check(W, fl, at(2026, 12, 31, 0, 30))
    assert res == "ok" and ot == ["003.153", "008.153", "008.154"]
    assert _find(W, "H3932|01Jan") == {"month": "closein", "gone_at": None}
    rows = W.MQ.last(f"{W.T}/pot/state")["pairings"]
    assert {r["pairing"] for r in rows if r.get("src") == "C"} == {"H3941", "H3931", "H3932"}


def test_the_eves_folder_loads_no_request_list(mk):  # noqa: F811
    """Review G6-T4: with the request lists read for real (each check forced), Dec 31 loads exactly one more FLICA
    page a check than Dec 30, the next period's open time page: its request list is never read (only today's
    folders' lists: December's pot and close-in folders), before or after it is trusted."""
    W, fl, pages = _eve(mk, at(2026, 12, 30, 12), {}, _menu(("December", "003.153", "008.153")),
                        real=("requests_check",))

    def run(t):
        W.S["req_force"] = True
        return _check(W, fl, t)[1]

    def lists(loads):
        return sorted(W.bcid(u) for u in loads if "mobileotrequest" in u)
    run(at(2026, 12, 30, 12))
    run(at(2026, 12, 30, 12, 10))
    dec30 = run(at(2026, 12, 30, 12, 20))
    assert lists(dec30) == ["003.153", "008.153"]
    for t in (at(2026, 12, 31, 0, 10), at(2026, 12, 31, 0, 20)):
        dec31 = run(t)
        assert lists(dec31) == ["003.153", "008.153"] and len(dec31) == len(dec30) + 1
    assert W.S["close_in_next"]["verified"]
