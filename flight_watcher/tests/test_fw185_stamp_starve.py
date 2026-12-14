"""1.8.5 (g2): the closed month's daily read never starves behind FLICA's schedule stamp. Live (Dec 2026): FLICA's
whole-schedule stamp moved every 1 to 2 h, each move marked January for an early read (1.8.1's stamp rule:
stamp_marks), and other_months_order ranked that mark ahead of a month that already waited a read past its freshness,
so January took every spare load and the closed November (fresh SCHED_PAST_FRESH_S, 24 h) was not read for 47 h.
Now a late month (overdue by a read or more) outranks a stamp mark: the closed month is read once a day, at the
first read once it is late on Schedule Lookup (about 24.5 h), two reads later at most on the mobile path (the totals
and then January may each take one read first: about 26 h at most), and the stamp-moved month is read early the rest
of the time. A trigger's, a refresh press's or Check now's mark still goes first. The real read (schedule_check,
other_months_check, totals_first) runs on a fake clock with synthetic pages: made-up pairings H39xx, "Doe, Jane"
10001. FLICA is never reached."""
import json
import logging
from datetime import datetime

import pytest

from test_fw181_pot_month import at
from test_fw182_sched_fresh import MIN, _lk, _tick, _w
from test_release_a_flica import INVALID, _mobile, mk, real_fl  # noqa: F401

MONTHS = ("1126", "1226", "0127")  # November closed, December current, January a later month
PG = {"1126": [("05", "H3901", "LAX")], "1226": [("12", "H3913", "SYD")], "0127": [("08", "H3921", "SEA")]}
UP0 = "Nov 22, 2026 13:52:55"  # the stamp _lk writes
DEC_MOBILE = _mobile(2026, 12, 31, 2, {12: ("H3913", "SYD", 4)}).replace("<p>Block 80.00</p><p>Credit 90.00</p>", "")
MOBILE_UP0 = "Dec 1, 2026 09:00:00"  # the stamp _mobile writes
STAMP_LINE = "via Schedule Lookup (bd=0127) (FLICA's schedule stamp moved)"
ONE_READ = 30 * MIN + 6 * MIN + 60  # a read's gap, the check's 6 min step and the pacing waits


def _stamp(W):
    """FLICA's whole-schedule stamp, moved a minute before the clock (so before every read)."""
    return datetime.fromtimestamp(W.CLOCK.t - 60, W.HST).strftime("%b %d, %Y %H:%M:%S")


def _setup(mk, mobile):
    """Dec 10 (December current, its bid period well under way): Schedule Lookup lists November, December and January;
    on the mobile path December's page (bid period 153) has no Block / Credit (FW-0019's totals: Lookup bd=1226). Two
    hours with FLICA's stamp still put every month on file; (W, F, st), st['up'] the stamp on every page."""
    W, F = _w(mk, t=at(2026, 12, 10, 0, 0), mobile=mobile)
    st = {"up": UP0}

    def answer(u):
        if "cmschedules" in u:
            bd = u.split("bd=")[1][:4]
            return _lk(bd, PG[bd], MONTHS).replace(UP0, st["up"]) if bd in PG else INVALID
        if "mobileschedule" in u:
            return DEC_MOBILE.replace(MOBILE_UP0, st["up"]) if "BCID=001.153" in u else INVALID
        return F.answer(u)
    F.fl = real_fl(W, answer)
    while W.CLOCK.t < at(2026, 12, 10, 2, 0):
        _tick(W, F)
    assert {"2026-11", "2026-12", "2027-01"} <= set(W.S["schedule"]), sorted(W.S["schedule"])
    assert W.sched_month() == "2026-12" and W.other_month_fresh_s("2026-11", "2026-12") == W.SCHED_PAST_FRESH_S
    return W, F, st


def _changed(W):
    return [json.loads(p) for t, p in W.MQ.msgs if t == f"{W.T}/event/schedule_changed"]


@pytest.mark.parametrize("mobile", [False, True])
def test_the_closed_month_is_read_once_a_day_while_flicas_stamp_keeps_moving(mk, caplog, mobile):
    """FLICA's stamp moves before every 30 min read for 30 h and no month changes. November (closed, read at the
    warm-up) is read once, at the first read once it waited a read past its 24 h (late) on Schedule Lookup; on the
    mobile path the totals and then January may each take one read first (two more at most, every phase: the sweep
    test below); January is read early on the stamp on every other read, waiting one read at most (and, on the mobile
    path, the totals' read every 2 h); every read loads two pages at most; nothing is sent."""
    W, F, st = _setup(mk, mobile)
    nov0 = W.S["schedule"]["2026-11"]["read_ts"]
    t0, reads = W.CLOCK.t, []
    with caplog.at_level(logging.INFO, logger="flight_watcher"):
        while W.CLOCK.t < t0 + 30 * 3600:
            st["up"] = _stamp(W)  # the whole schedule's stamp moved; every month's trips stay as they were
            got = _tick(W, F)
            if got:
                reads.append(got)
    assert len(reads) >= 58 and max(len(r) for r in reads) <= W.SCHED_TRIES_PER_READ, len(reads)
    assert all(r[0][1] == ("mobile" if mobile else "1226") for r in reads), reads  # December first on every read
    nov = [t for r in reads for t, bd in r if bd == "1126"]
    jan = [t for r in reads for t, bd in r if bd == "0127"]
    hrs = [round((t - nov0) / 3600, 2) for t in nov]
    assert len(nov) == 1, hrs  # once a day, never starved and never on every read
    # 1.8.5 (g2, review g2-corr-1): the bound every phase meets, not only this one (24.54 h here on both paths)
    late = nov0 + 24 * 3600 + W.SCHED_FUTURE_FRESH_S  # other_month_late: it waited a read past its 24 h
    assert late <= nov[0] <= late + (3 if mobile else 1) * ONE_READ, hrs
    gaps = [b - a for a, b in zip(jan, jan[1:])]
    assert max(gaps) <= 2 * ONE_READ, [round(g / 60) for g in gaps]  # one read waited at most
    # every January read is the stamp's early read (its mark), every read but November's (and the totals' ones)
    lines = [r.getMessage() for r in caplog.records if "(bd=0127)" in r.getMessage()]
    assert len(lines) == len(jan) and all(STAMP_LINE in m for m in lines), lines[:3]
    if not mobile:
        assert len(jan) == len(reads) - 1, (len(jan), len(reads))
    else:
        tot = [t for r in reads for t, bd in r if bd == "1226"]
        assert len(jan) + len(tot) + 1 == len(reads) and len(jan) >= 2 * len(tot), (len(jan), len(tot), len(reads))
    assert W.S["sched_status"]["ok"] and not W.S.get("sched_other_fail") and not _changed(W)


@pytest.mark.parametrize("mobile", [False, True])
def test_wherever_the_closed_month_turns_late_it_waits_two_reads_at_most_and_january_one(mk, mobile):
    """1.8.5 (g2, review g2-corr-1, T3): November's late point (a read past its 24 h) swept over two hours in 15 min
    steps, so it meets every phase of January's stamp reads and of the totals' 2 h cycle on the mobile path; FLICA's
    stamp moves before every read. On Schedule Lookup November is read at the first read it is late. On the mobile
    path the totals (2 h old: totals_first) may take that read, and then January, late too as it waited that read,
    goes first (1.8.2: a closed month never before a next month that already waited a read; its stamp mark changes
    nothing among late months): November waits two reads at most, January one."""
    waited = []
    for d in range(0, 120, 15):
        W, F, st = _setup(mk, mobile)
        t0 = W.CLOCK.t
        nov0 = W.S["schedule"]["2026-11"]["read_ts"] = t0 - 24 * 3600 + d * MIN
        late = nov0 + 24 * 3600 + W.SCHED_FUTURE_FRESH_S  # other_month_late
        reads = []
        while W.CLOCK.t < t0 + 4.5 * 3600:
            st["up"] = _stamp(W)
            got = _tick(W, F)
            if got:
                reads.append(got)
        nov = [t for r in reads for t, bd in r if bd == "1126"]
        jan = [t for r in reads for t, bd in r if bd == "0127"]
        assert len(nov) == 1, (d, reads)
        # the spare loads of the reads before November's at which it was late (their first load after it turned late)
        k = next(i for i, r in enumerate(reads) if "1126" in [bd for _, bd in r])
        skip = [bd for r in reads[:k] if r[0][0] >= late for _, bd in r[1:]]
        assert skip in ([[]] if not mobile else [[], ["0127"], ["1226"], ["1226", "0127"]]), (d, skip)
        assert late <= nov[0] <= late + (1 + len(skip)) * ONE_READ, (d, round((nov[0] - nov0) / 3600, 2))
        gaps = [b - a for a, b in zip(jan, jan[1:])]
        assert max(gaps) <= 2 * ONE_READ, (d, [round(g / 60) for g in gaps])  # January: one read waited at most
        waited.append(len(skip))
    assert max(waited) == (2 if mobile else 0), waited  # the sweep meets the two-read case on the mobile path


def test_a_late_month_outranks_a_stamp_mark_and_a_trigger_mark_still_goes_first(mk):
    """other_months_order and next_other_month: November one read past its 24 h goes before January's stamp mark;
    under that (due, not late), the stamp-moved January is read early, even fresh (due only by its mark), and November
    waits a read; a trigger's, a refresh press's or Check now's mark goes before a late month; a late month whose read
    just failed goes after the stamp-moved month until it waited one read past its back-off (a failing month never
    holds another back); a stamp-marked month whose own read just failed still goes before an unmarked month that is
    due, not late; a stamp-marked month that is late itself goes before a late closed month (1.8.2: the next month
    first among late months)."""
    W, F = _w(mk, t=at(2026, 12, 10, 12, 0))
    now = W.CLOCK.t
    W.S["schedule"] = {m: {"month": m, "items": [], "days": [], "src": "lookup", "read_ts": now}
                       for m in ("2026-11", "2026-12", "2027-01")}
    W.S["schedule"]["2026-11"]["read_ts"] = now - 24 * 3600 - 31 * MIN  # late: a read past its 24 h
    W.S["schedule"]["2027-01"]["read_ts"] = now - 30 * MIN  # due (30 min), read at the read before
    W.S["lookup_months"] = {"bds": list(MONTHS), "at": now}
    stamp = {"why": W.SCHED_STAMP_WHY, "at": now, "forced": True}
    W.S["sched_stale"] = {"2027-01": dict(stamp)}
    assert W.other_months_order(MONTHS, "2026-12") == ["2026-11", "2027-01"]
    assert W.next_other_month("2026-12") == ("2026-11", "late")
    assert not W.sched_stale_force(dry=True)  # no read of its own for either
    W.S["schedule"]["2026-11"]["read_ts"] = now - 24 * 3600 - 10 * MIN  # due, not late yet
    # 1.8.5 (g2, review T1): January fresh, due only by its stamp mark, so only the mark puts it first (a due January
    # goes first by 1.8.2's future-first order alone)
    W.S["schedule"]["2027-01"]["read_ts"] = now - 10 * MIN
    assert W.other_months_order(MONTHS, "2026-12") == ["2027-01", "2026-11"]
    assert W.next_other_month("2026-12") == ("2027-01", "marked")
    W.S["schedule"]["2027-01"]["read_ts"] = now - 30 * MIN
    W.S["schedule"]["2026-11"]["read_ts"] = now - 24 * 3600 - 31 * MIN
    for why in ("own trip H3921 2027-01-08 no longer lists you (seat FO is empty)", W.SCHED_REFRESH_WHY,
                W.SCHED_CHECK_NOW_WHY):
        W.S["sched_stale"] = {"2027-01": {"why": why, "at": now, "forced": False}}
        assert W.other_months_order(MONTHS, "2026-12") == ["2027-01", "2026-11"], why
        assert W.next_other_month("2026-12") == ("2027-01", "marked"), why
    W.S["sched_stale"] = {"2027-01": dict(stamp)}
    W.S["sched_other_fail"] = {"2026-11": {"n": 1, "next": now}}  # its back-off ends now
    assert W.other_months_order(MONTHS, "2026-12") == ["2027-01", "2026-11"]
    W.S["sched_other_fail"] = {"2026-11": {"n": 1, "next": now - 30 * MIN}}  # it waited a read past it
    assert W.other_months_order(MONTHS, "2026-12") == ["2026-11", "2027-01"]
    # 1.8.5 (g2, review T2): stamp_marks marks January again once its back-off is over, while its failed read keeps it
    # ranked failed a read more: its stamp mark still puts it before an unmarked November that is due, not late, and
    # a late November still goes first
    W.S["sched_other_fail"] = {"2027-01": {"n": 1, "next": now - 5 * MIN}}
    W.S["schedule"]["2027-01"]["read_ts"] = now - 70 * MIN  # its last good read, before the one that failed
    W.S["schedule"]["2026-11"]["read_ts"] = now - 24 * 3600 - 10 * MIN
    assert W.other_months_order(MONTHS, "2026-12") == ["2027-01", "2026-11"]
    assert W.next_other_month("2026-12") == ("2027-01", "marked")
    W.S["schedule"]["2026-11"]["read_ts"] = now - 24 * 3600 - 31 * MIN
    assert W.other_months_order(MONTHS, "2026-12") == ["2026-11", "2027-01"]
    W.S["sched_other_fail"] = {}
    # 1.8.5 (g2, review T3): January stamp-marked and late itself (it waited a read: on the mobile path the totals
    # took it) beside the late November: January first, as 1.8.2 orders two late months (the next month first)
    W.S["schedule"]["2027-01"]["read_ts"] = now - 61 * MIN
    assert W.other_months_order(MONTHS, "2026-12") == ["2027-01", "2026-11"]
    assert W.next_other_month("2026-12") == ("2027-01", "marked")
    W.S["schedule"]["2027-01"]["read_ts"] = now - 30 * MIN
    # an unmarked January (no stamp move) and a late November: as 1.8.2 (the late month first)
    W.S["sched_stale"] = {}
    assert W.other_months_order(MONTHS, "2026-12") == ["2026-11", "2027-01"]
