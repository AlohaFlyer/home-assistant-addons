"""1.8.5 (g3): no 'Schedule changed' for a reorder. sched_change diffs a month read again by its trips (trip and start);
a read whose trip set did not change (the same trips in another order, or a row given twice) is no change: no
'SCHEDULE changed' line, no event/schedule_changed (a push on a pilot's portal and ntfy) and no FW-0064 moves. Its read
is still noted for its month (note_month_read, G1A-2). A real add or drop is still exactly one event. FLICA is never
reached; pairings are made up (H39xx)."""
import logging

import pytest

from test_fw182_bid_month_sched import _copy, _ev, _it
from test_fw182_sched_fresh import _lines, _w
from test_release_a_flica import mk  # noqa: F401

H3901 = _it("H3901", "2026-12-04", "2026-12-05", "LAX")
H3913 = _it("H3913", "2026-12-12", "2026-12-15", "SYD")
H3950 = _it("H3950", "2026-12-20", "2026-12-22")
H3901_MOVED = _it("H3901", "2026-12-06", "2026-12-07", "LAX")  # H3901 moved to a new start
UP0, UP1 = "Nov 23, 2026 00:00:00", "Nov 23, 2026 01:00:00"


def _run(mk, was, now, caplog, src="lookup"):  # noqa: F811
    """One read of December again (copy on file: was; this read: now): W, its result, its log lines, read_at."""
    W, _ = _w(mk)
    t = W.now_iso()
    with caplog.at_level(logging.INFO, logger="flight_watcher"):
        got = W.sched_change(_copy("2026-12", was, UP0), _copy("2026-12", now, UP1, src=src), t)
    return W, got, _lines(caplog, "SCHEDULE changed"), t


@pytest.mark.parametrize("now", [
    [H3950, H3913, H3901],         # the same trips in another order
    [H3901, H3913, H3913, H3950],  # a row given twice
    [H3950, H3901, H3950, H3913],  # both
], ids=["reorder", "duplicate", "both"])
@pytest.mark.parametrize("src", ["lookup", None])
def test_the_same_trips_read_again_are_no_change(mk, caplog, now, src):  # noqa: F811
    """1.8.5 (g3): before, a reorder or a duplicated row (the lists differ, the trip sets do not) published
    event/schedule_changed with empty added and removed: a false 'Schedule changed' push."""
    W, got, lines, t = _run(mk, [H3901, H3913, H3950], now, caplog, src=src)
    assert got is False
    assert not _ev(W, "schedule_changed") and lines == []
    assert not W.S.get("sched_moves")
    assert W.S["sched_read_at_by_month"]["2026-12"]["at"] == t  # G1A-2: the read is still noted for its month


def test_a_duplicated_row_on_file_read_once_is_no_change(mk, caplog):  # noqa: F811
    W, got, lines, _ = _run(mk, [H3901, H3901, H3913], [H3913, H3901], caplog)
    assert got is False and not _ev(W, "schedule_changed") and lines == [] and not W.S.get("sched_moves")


@pytest.mark.parametrize("was,now,removed,added", [
    ([H3901, H3913], [H3913, H3950, H3901], [], ["H3950 2026-12-20"]),           # an add, in another order
    ([H3901, H3913, H3950], [H3950, H3901, H3901], ["H3913 2026-12-12"], []),    # a drop, a duplicate row
    # 1.8.5 (g3): the trip count stays the same in these two, so a size-only check (len(a) == len(b)) fails them
    ([H3901, H3913], [H3950, H3901, H3901], ["H3913 2026-12-12"], ["H3950 2026-12-20"]),  # a trade, a duplicate row
    # the same trips by number, one at a new start: a trip-only check (no start) fails it too
    ([H3901, H3913], [H3913, H3901_MOVED, H3913], ["H3901 2026-12-04"], ["H3901 2026-12-06"]),  # a move, both
], ids=["add", "drop", "trade", "moved"])
def test_a_real_add_or_drop_is_still_one_event(mk, caplog, was, now, removed, added):  # noqa: F811
    """1.8.5 (g3): a real change is one event, also when a reorder or a duplicated row is mixed in, when one trip is
    traded for another (the same count) and when a trip moves to a new start (the same trip numbers)."""
    W, got, lines, _ = _run(mk, was, now, caplog)
    assert got is True and len(lines) == 1
    (ev,) = _ev(W, "schedule_changed")
    assert (ev["month"], ev["removed"], ev["added"]) == ("2026-12", removed, added)
    assert [(m["side"], m["trip"]) for m in W.S["sched_moves"]] == [("drop", r[:5]) for r in removed] + [
        ("add", a[:5]) for a in added]
