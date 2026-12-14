"""1.8.5 (g1): the year of a pot row's DDMon in the two Home Assistant pushes (ha/automations_flight_watcher.yaml,
'Flight Watcher new pairing' and 'Flight Watcher hidden trip'). Both dated '05JAN' and '01JAN' with now().year, so in
December a January trip and the last day of a 31DEC-01JAN trip got last year's January and the push showed the wrong
weekday ('Mo Jan 5' for Tue Jan 5 2027). Now the start takes the year nearest now's month (a month more than six from
now's is the neighbouring year's: the schedule and pot cards' rule) and an end before its start rolls forward a year.

Rendered with jinja2 and HA's strptime(value, format, default) and now(); synthetic data only (made-up H39xx
pairings, "Doe, Jane"). Nothing else in the two automations changes: test_fw171_r2 and the push isolation guard
cover the rest of the text, the conditions and the targets."""
import os
from datetime import datetime, timedelta, timezone

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SNAPSHOT = os.path.join(ROOT, "ha", "automations_flight_watcher.yaml")
HST = timezone(timedelta(hours=-10))  # HA's now() on Pako: Hawaii time, aware


def _env(now):
    jinja2 = pytest.importorskip("jinja2")
    env = jinja2.Environment()

    def strptime(s, fmt, default=None):
        try:
            return datetime.strptime(s, fmt)
        except (TypeError, ValueError):
            return default
    env.globals.update(now=lambda: now, strptime=strptime)
    return env


def _msg(alias, now, ev):
    yaml = pytest.importorskip("yaml")
    autos = yaml.safe_load(open(SNAPSHOT, encoding="utf-8"))
    a = next(x for x in autos if x["alias"] == alias)
    tpl = next(s["variables"]["msg"] for s in a["actions"] if "variables" in s and "msg" in s["variables"])
    return _env(now).from_string(tpl).render(p=ev)


ALIASES = ["Flight Watcher new pairing", "Flight Watcher hidden trip"]
DEC13 = datetime(2026, 12, 13, 9, 0, tzinfo=HST)  # a December day: January's trips are next year's
JAN02 = datetime(2027, 1, 2, 9, 0, tzinfo=HST)  # a January day: a trip from Dec 31 is last year's
DEC13_27 = datetime(2027, 12, 13, 9, 0, tzinfo=HST)  # 2028 is a leap year


def _ev(start, end, dates):
    return {"pairing": "H3990", "start": start, "end": end, "dates": dates, "captain": "Doe, Jane", "depart": "08:00",
            "arrive": "18:30", "credit": "15:00", "soft": "1:30", "fit": "Fits", "days": 2, "layover": "LAX",
            "source": "pot"}


@pytest.mark.parametrize("alias", ALIASES)
@pytest.mark.parametrize("now,start,end,want", [
    (DEC13, "05JAN", "06JAN", "Tu Jan 5 - We Jan 6"),  # 2027: was 'Mo Jan 5 - Tu Jan 6' (2026's weekdays)
    (DEC13, "31DEC", "01JAN", "Th Dec 31 - Fr Jan 1"),  # the end rolls to 2027: was 'Th Jan 1' (2026)
    (DEC13, "14DEC", "16DEC", "Mo Dec 14 - We Dec 16"),  # this month: unchanged
    (DEC13, "20DEC", None, "Su Dec 20"),  # a one-day turn (no end): one day, no ' - '
    (DEC13, "20DEC", "20DEC", "Su Dec 20"),  # end == start: never rolled a year on
    (JAN02, "31DEC", "02JAN", "Th Dec 31 - Sa Jan 2"),  # in January a December start is last year's
    (DEC13_27, "29FEB", "01MAR", "Tu Feb 29 - We Mar 1"),  # Feb 29 2028 parses (was 2027: no date, p.dates shown)
])
def test_the_push_dates_a_pot_row_in_the_nearest_year(alias, now, start, end, want):
    first = _msg(alias, now, _ev(start, end, f"{start}-{end or start}")).split("\n")[0]
    assert first == want + " | Doe", (alias, now.date(), start, end, first)


@pytest.mark.parametrize("alias", ALIASES)
def test_no_start_still_shows_the_dates_text(alias):
    """No start (or one that is not a DDMon): the push shows p.dates as before."""
    for start in (None, "", "TBD"):
        first = _msg(alias, DEC13, _ev(start, None, "Dec 31 - Jan 1")).split("\n")[0]
        assert first == "Dec 31 - Jan 1 | Doe", (alias, start, first)
