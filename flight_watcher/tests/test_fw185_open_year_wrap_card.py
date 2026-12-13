"""1.8.5 (g1): the schedule card's Open column across the year end. The pot gives a trip's days as DDMon with no year
('31Dec', '01Jan'). The card dated each with the viewed month's year, so on December's page a pot trip 31Dec-01Jan
ended on 2026-01-01, before it started: the clash test with his own trips and the blocked day test never matched and
the trip showed green 'fits' next to a trip of his on Dec 31. On January's page a December carry-in start ('31Dec',
a bid period that starts on Dec 31) became 2027-12-31: no row, and no O mark for it in the Ideas. Now a DDMon takes
the year nearest the viewed month and an end before its start rolls forward a year.

Rendered in Chromium (Python Playwright) with the cross-month harness. Synthetic data only: made-up pairings H39xx,
no crew names; FLICA is never reached."""
import pytest

from test_card_cross_month_review import COLS, _days, _render, _states, _two
from test_pairing_panel_card import _browser

OPEN, IDEAS = 14, 15  # the schedule table's columns
H3964 = {"trip": "H3964", "start": "2026-12-29", "end": "2026-12-31", "lay": "LAX"}
OWN = {"H3964|2026-12-29": {"report": "08:00", "last_arr": "15:00", "blk": "10:00", "credit": "12:00", "seat": "FO",
                            "crew": [], "duties": _two(540, 840, 300, 3480, 3780, 300, "LAX")}}
LAY = {"2026-12-29": ("H3964", "LAX"), "2026-12-30": ("", "-"), "2026-12-31": ("", "HNL")}
PKG_DEC = {"cols": COLS, "rows": []}
# January's bid period starts on Dec 31 (FW-0014's case): its package lists a pairing on Dec 31 as day "31"
PKG_JAN = {"cols": COLS, "start": "2026-12-31", "end": "2027-01-30", "rows": [
    ["H3975", "08:00", "0900", "18:00", 0, 600, "HNL-LAX-HNL", "10h00", "10h00", "31", "9h00", "CA01FO01"]]}


def _months(dec_items, jan=False):
    m = {"2026-12": {"items": [dict(i) for i in dec_items], "days": _days(LAY if dec_items else {}, "2026-12-01",
                                                                          "2026-12-31", ""),
                     "totals": {"block": "10:00", "credit": "12:00"}}}
    if jan:  # January's page starts on its bid period's first day, Dec 31 (the trip in progress has no code day)
        m["2027-01"] = {"items": [], "days": _days(LAY if dec_items else {}, "2026-12-31", "2027-01-31", ""),
                        "totals": {"block": "0:00", "credit": "0:00"}}
    return m


def _st(months, offset, pot, blocked=(), own=None):
    st = _states(months, OWN if own is None else own, offset, pot=pot)
    st["sensor.flight_watcher_blocked_days"] = {"state": str(len(blocked)), "attributes": {"days": list(blocked)},
                                                "last_updated": "a", "last_changed": "a"}
    return st


def _span(cls, title, city, pairing):
    return f'<span class="{cls}" title="{title}">{city}({pairing})</span>'


def test_december_page_a_pot_trip_into_january_clashes_with_his_trip_on_dec_31():
    """His H3964 Dec 29 to 31; pot H3971 31Dec-01Jan and H3973 (dates only) 31Dec-02Jan both clash with it. A mid-month
    pot trip still fits and one inside his trip still clashes (unchanged)."""
    pot = [{"pairing": "H3971", "start": "31Dec", "end": "01Jan", "layover": "LAX"},
           {"pairing": "H3973", "dates": "31Dec-02Jan", "layover": "SFO"},
           {"pairing": "H3981", "start": "15Dec", "end": "17Dec", "layover": "SEA"},
           {"pairing": "H3982", "start": "29Dec", "end": "30Dec", "layover": "OGG"}]
    with _browser() as b:
        r = _render(b, _st(_months([H3964]), 1, pot), "2026-12", files={"2026-12": PKG_DEC})
    assert not r["errors"], r["errors"]
    rows = r["rows"]
    dec31 = rows["2026-12-31"]["html"][OPEN]
    assert _span("clash", "clashes with H3964", "LAX", "H3971") in dec31, dec31
    assert _span("clash", "clashes with H3964", "SFO", "H3973") in dec31, dec31
    assert 'class="fit"' not in dec31, dec31
    assert _span("fit", "fits", "SEA", "H3981") in rows["2026-12-15"]["html"][OPEN], rows["2026-12-15"]["html"][OPEN]
    assert _span("clash", "clashes with H3964", "OGG", "H3982") in rows["2026-12-29"]["html"][OPEN], \
        rows["2026-12-29"]["html"][OPEN]


@pytest.mark.parametrize("blocked,cls,title", [
    (["2026-12-31"], "clash", "clashes with a blocked day"),
    (["2027-01-01"], "clash", "clashes with a blocked day"),
    ([], "fit", "fits"),
    (["2026-01-01"], "fit", "fits"),  # a day of last year's January is not the trip's
])
def test_december_page_a_pot_trip_into_january_on_a_blocked_day(blocked, cls, title):
    """No trip of his near the year end; pot H3971 31Dec-01Jan. Dec 31 or Jan 1 (2027) blocked: it shows blocked."""
    pot = [{"pairing": "H3971", "start": "31Dec", "end": "01Jan", "layover": "LAX"}]
    with _browser() as b:
        r = _render(b, _st(_months([]), 1, pot, blocked, own={}), "2026-12", files={"2026-12": PKG_DEC})
    assert not r["errors"], r["errors"]
    cell = r["rows"]["2026-12-31"]["html"][OPEN]
    assert cell == _span(cls, title, "LAX", "H3971"), (blocked, cell)


def test_january_page_a_december_carry_in_start_is_last_year_and_clashes():
    """January's page (its bid period from Dec 31): pot H3972 31Dec-02Jan is dated 2026-12-31, on the Dec 31 row, and
    clashes with his H3964 Dec 29 to 31 from December's page."""
    pot = [{"pairing": "H3972", "start": "31Dec", "end": "02Jan", "layover": "LAX"},
           {"pairing": "H3983", "start": "05Jan", "end": "06Jan", "layover": "SEA"}]
    with _browser() as b:
        r = _render(b, _st(_months([H3964], jan=True), 2, pot), "2027-01", files={"2027-01": PKG_JAN})
    assert not r["errors"], r["errors"]
    rows = r["rows"]
    cell = rows["2026-12-31"]["html"][OPEN]
    assert cell == _span("clash", "clashes with H3964", "LAX", "H3972"), cell
    assert rows["2027-01-05"]["html"][OPEN] == _span("fit", "fits", "SEA", "H3983"), rows["2027-01-05"]["html"][OPEN]


@pytest.mark.parametrize("src", ["pot", "tradeboard"])
def test_january_page_ideas_mark_a_december_carry_in_trip_open(src):
    """January's page, Dec 31 free: the package's H3975 on Dec 31 is in the pot or on the Tradeboard (31Dec): the
    Ideas count it open now (the O or T mark); from the pot the Open column shows it fits."""
    row3975 = {"pairing": "H3975", "start": "31Dec", "end": "31Dec", "layover": "LAX"}
    st = _st(_months([], jan=True), 2, [row3975] if src == "pot" else [], own={})
    if src == "tradeboard":
        st["sensor.flight_watcher_tradeboard_pickups"] = {"state": "1", "attributes": {"pairings": [row3975]},
                                                          "last_updated": "a", "last_changed": "a"}
    with _browser() as b:
        r = _render(b, st, "2027-01", files={"2027-01": PKG_JAN})
    assert not r["errors"], r["errors"]
    row = r["rows"]["2026-12-31"]
    if src == "pot":
        assert row["html"][OPEN] == _span("fit", "fits", "LAX", "H3975"), row["html"][OPEN]
    assert "1 open now, 1 in the package" in row["html"][IDEAS], row["html"][IDEAS]
