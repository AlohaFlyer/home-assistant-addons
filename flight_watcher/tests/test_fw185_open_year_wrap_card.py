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


def _months(dec_items, jan=False, jan_items=(), dec_to="2026-12-31"):
    """dec_to: the last day on December's page (FLICA's mobile page can run past the month); jan_items: his January
    trips (January's page is then there too)."""
    m = {"2026-12": {"items": [dict(i) for i in dec_items], "days": _days(LAY if dec_items else {}, "2026-12-01",
                                                                          dec_to, ""),
                     "totals": {"block": "10:00", "credit": "12:00"}}}
    if jan or jan_items:  # January's page: from its bid period's first day, Dec 31 (a trip in progress has no code day)
        m["2027-01"] = {"items": [dict(i) for i in jan_items],
                        "days": _days(LAY if dec_items else {}, "2026-12-31", "2027-01-31", ""),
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
    (["2027-01-02"], "fit", "fits"),  # 1.8.5 (g1) review: the day after its end (Jan 1) is not the trip's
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


# 1.8.5 (g1) review: the end of a span across the year (g1-t1), a one-day turn (g1-t2) and a January start on a
# December page that runs into January (g1-t3)
H3966 = {"trip": "H3966", "start": "2027-01-20", "end": "2027-01-22", "lay": "SFO"}
OWN_JAN = {"H3966|2027-01-20": {"report": "08:00", "last_arr": "15:00", "blk": "10:00", "credit": "12:00", "seat": "FO",
                                "crew": [], "duties": _two(540, 840, 300, 3480, 3780, 300, "SFO")}}


def test_january_page_a_carry_in_trip_ends_this_january_and_fits_before_his_later_trip():
    """January's page, Dec 31 free, his H3966 Jan 20 to 22: pot H3972 31Dec-02Jan ends 2027-01-02, so it fits. An end
    rolled from the viewed year (2028-01-02) or left open would reach H3966 and show a clash."""
    pot = [{"pairing": "H3972", "start": "31Dec", "end": "02Jan", "layover": "LAX"}]
    with _browser() as b:
        r = _render(b, _st(_months([], jan_items=[H3966]), 2, pot, own=OWN_JAN), "2027-01",
                    files={"2027-01": PKG_JAN})
    assert not r["errors"], r["errors"]
    cell = r["rows"]["2026-12-31"]["html"][OPEN]
    assert cell == _span("fit", "fits", "LAX", "H3972"), cell


@pytest.mark.parametrize("blocked,cls,title", [
    (["2027-01-02"], "clash", "clashes with a blocked day"),  # its last day
    (["2027-01-03"], "fit", "fits"),  # the day after its end
])
def test_january_page_a_carry_in_trip_against_a_blocked_day_after_new_year(blocked, cls, title):
    """January's page, nothing of his near: pot H3972 31Dec-02Jan spans 2026-12-31 to 2027-01-02, no further."""
    pot = [{"pairing": "H3972", "start": "31Dec", "end": "02Jan", "layover": "LAX"}]
    with _browser() as b:
        r = _render(b, _st(_months([], jan=True), 2, pot, blocked, own={}), "2027-01", files={"2027-01": PKG_JAN})
    assert not r["errors"], r["errors"]
    cell = r["rows"]["2026-12-31"]["html"][OPEN]
    assert cell == _span(cls, title, "LAX", "H3972"), (blocked, cell)


def test_december_page_a_one_day_turn_stays_one_day():
    """His H3964 Dec 29 to 31. A pot turn with no end (H3984 20Dec) and one whose end is its start (H3987 22Dec-22Dec)
    are one day each: they fit, never rolled a year on to reach H3964. A turn inside his trip still clashes."""
    pot = [{"pairing": "H3984", "start": "20Dec", "turn": "OGG"},
           {"pairing": "H3987", "start": "22Dec", "end": "22Dec", "turn": "KOA"},
           {"pairing": "H3988", "start": "30Dec", "turn": "LIH"}]
    with _browser() as b:
        r = _render(b, _st(_months([H3964]), 1, pot), "2026-12", files={"2026-12": PKG_DEC})
    assert not r["errors"], r["errors"]
    rows = r["rows"]
    assert rows["2026-12-20"]["html"][OPEN] == _span("fit", "fits", "OGG", "H3984"), rows["2026-12-20"]["html"][OPEN]
    assert rows["2026-12-22"]["html"][OPEN] == _span("fit", "fits", "KOA", "H3987"), rows["2026-12-22"]["html"][OPEN]
    assert rows["2026-12-30"]["html"][OPEN] == _span("clash", "clashes with H3964", "LIH", "H3988"), \
        rows["2026-12-30"]["html"][OPEN]


@pytest.mark.parametrize("blocked,cls,title", [
    ([], "fit", "fits"),
    (["2027-01-02"], "clash", "clashes with a blocked day"),
])
def test_december_page_into_january_puts_a_january_start_on_its_row(blocked, cls, title):
    """December's page runs to Jan 2 (FLICA's mobile page runs past the month, as November's runs to Dec 2): pot
    H3985 01Jan-02Jan is next year's, on the 2027-01-01 row, and its Jan 2 is the blocked day's."""
    pot = [{"pairing": "H3985", "start": "01Jan", "end": "02Jan", "layover": "SEA"}]
    with _browser() as b:
        r = _render(b, _st(_months([H3964], dec_to="2027-01-02"), 1, pot, blocked), "2026-12",
                    files={"2026-12": PKG_DEC})
    assert not r["errors"], r["errors"]
    assert "2027-01-01" in r["rows"], sorted(r["rows"])[-3:]
    cell = r["rows"]["2027-01-01"]["html"][OPEN]
    assert cell == _span(cls, title, "SEA", "H3985"), (blocked, cell)


# 1.8.5 (g1): re-review (g1-rr1), the end takes the START's year, not the viewed month's. The cases above all view
# the start's own year or put nothing of his after the end, so an end dated from the viewed year (2027-12-31 for a
# carry-in '31Dec' turn on January's page, 2028-01-02 for 01Jan-02Jan on December's page) passed them all. Here a
# trip of his, or a blocked day, sits after the true end in the following month: only the start's year keeps the
# trip off them.
@pytest.mark.parametrize("later", ["his trip", "a blocked day"])
def test_january_page_a_one_day_carry_in_turn_ends_on_dec_31(later):
    """January's page, Dec 31 free: pot H3975 '31Dec' (no end) and H3976 31Dec-31Dec are one day each, 2026-12-31.
    His H3966 Jan 20 to 22 (or Jan 20 blocked) is not theirs: both fit."""
    pot = [{"pairing": "H3975", "start": "31Dec", "layover": "LAX"},
           {"pairing": "H3976", "start": "31Dec", "end": "31Dec", "turn": "OGG"}]
    if later == "his trip":
        st = _st(_months([], jan_items=[H3966]), 2, pot, own=OWN_JAN)
    else:
        st = _st(_months([], jan=True), 2, pot, ["2027-01-20"], own={})
    with _browser() as b:
        r = _render(b, st, "2027-01", files={"2027-01": PKG_JAN})
    assert not r["errors"], r["errors"]
    cell = r["rows"]["2026-12-31"]["html"][OPEN]
    assert cell == _span("fit", "fits", "LAX", "H3975") + "<br>" + _span("fit", "fits", "OGG", "H3976"), (later, cell)


@pytest.mark.parametrize("later", ["his trip", "a blocked day"])
def test_december_page_into_january_a_january_trip_ends_this_january(later):
    """December's page runs to Jan 2: pot H3985 01Jan-02Jan spans 2027-01-01 to 2027-01-02. His H3966 Jan 20 to 22
    (or Jan 20 blocked) is not on it: it fits."""
    pot = [{"pairing": "H3985", "start": "01Jan", "end": "02Jan", "layover": "SEA"}]
    if later == "his trip":
        st = _st(_months([H3964], jan_items=[H3966], dec_to="2027-01-02"), 1, pot, own={**OWN, **OWN_JAN})
    else:
        st = _st(_months([H3964], jan=True, dec_to="2027-01-02"), 1, pot, ["2027-01-20"])
    with _browser() as b:
        r = _render(b, st, "2026-12", files={"2026-12": PKG_DEC})
    assert not r["errors"], r["errors"]
    cell = r["rows"]["2027-01-01"]["html"][OPEN]
    assert cell == _span("fit", "fits", "SEA", "H3985"), (later, cell)
