"""1.8.10 (Ryan, Dec 19, 2026: "Do all of these"): door closure pay on the schedule card. The Dec 22 advice paid
"PLT - Door Closure Pay" 0.90 h ($277.00) for November: the LOA 25-03 transition plan (HAL MEC Special Update, Dec 31,
2025) pays each pairing the month's average door closure to wheels moving and brake set to door open, by fleet and
station, pay only, no credit, above any rig. The card pays DOOR_MIN_LEG minutes per operated leg (no deadhead) flown
in the bid period (PWA 4.A, as fwSplit). Made-up pairings and crew only."""
import json
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "www", "flight-watcher-schedule-card.js")


def _leg(day, dh, flt, a, b):
    return [day, dh, flt, a, b, "08:00", "12:00", "4h00", "0:00" if dh else "4:00", "", "332"]


TURN = {"det": {"duties": [{"legs": [_leg("1", "", "865", "HNL", "PPG"), _leg("1", "", "866", "PPG", "HNL")], "tblk": "11h20"}]}}
WITH_DH = {"det": {"duties": [{"legs": [_leg("1", "DH", "1126", "HNL", "OGG"), _leg("1", "", "933", "OGG", "LAX")], "tblk": "5h20"},
                              {"legs": [_leg("3", "", "934", "LAX", "HNL")], "tblk": "5h50"}]}}
LAS = [{"d": 0, "dep": 1422, "blk": 353}, {"d": 2, "dep": 3184, "blk": 391}]
KIX = [{"d": 0, "dep": 833, "blk": 549}, {"d": 2, "dep": 2990, "blk": 414}]  # Nov 30 out, Dec 2 HST back
CASES = [
    ("2026-11-06", LAS, None, "2026-11-01", "2026-12-01"),          # own duties, no package: one leg a duty
    ("2026-11-30", KIX, None, "2026-11-01", "2026-12-01"),          # across the edge: the return pays in December
    ("2026-11-30", KIX, None, "2026-12-02", "2026-12-31"),
    ("2026-11-10", [{"d": 0, "dep": 990, "blk": 680}], TURN, "2026-11-01", "2026-12-01"),  # a turn: two legs, one duty
    ("2026-11-10", [{"d": 0, "dep": 780, "blk": 320}, {"d": 2, "dep": 3300, "blk": 350}], WITH_DH, "2026-11-01", "2026-12-01"),
    ("2026-11-10", [{"d": 0, "dep": 780, "blk": 0}, {"d": 2, "dep": 3300, "blk": 350}], None, "2026-11-01", "2026-12-01"),  # all-DH duty
    ("2026-11-10", [], None, "2026-11-01", "2026-12-01"),           # nothing on file
]
WANT = [{"n": 2, "all": 2}, {"n": 1, "all": 2}, {"n": 1, "all": 2}, {"n": 2, "all": 2}, {"n": 2, "all": 2}, {"n": 1, "all": 1}, None]


def _run(tmp_path, expr):
    src = open(SRC, encoding="utf-8").read()
    head = src[:src.index("class FlightWatcherScheduleCard")]
    f = tmp_path / "door.js"
    f.write_text(head.replace("customElements", "//") + f"\nconsole.log(JSON.stringify({expr}));")
    out = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_door_legs_count_operated_legs_in_the_bid_period(tmp_path):
    got = _run(tmp_path, f"{json.dumps(CASES)}.map((c) => fwDoorLegs(c[0], c[1], c[2], c[3], c[4]))")
    assert got == WANT


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_november_2026_calibration_pays_the_advice(tmp_path):
    """11 legs flown in the November 2026 bid period (H3815B, H3620 twice, H3681, H3606B, H3607's first leg) at
    DOOR_MIN_LEG are the advice's 0.90 h, $277.00 at $307.78."""
    h, usd = _run(tmp_path, "[11 * DOOR_MIN_LEG / 60, 11 * DOOR_MIN_LEG / 60 * 307.78]")
    assert round(h, 2) == 0.90 and round(usd, 2) == 277.00


def test_door_pay_is_inside_the_trip_and_month_pay_gross_never_credit():
    src = open(SRC, encoding="utf-8").read()
    assert "const total = gross != null ? gross + roV + erV + lodoV + rclV + doorV : null;" in src
    assert "lodoC * RATE + doorC * RATE : null;" in src  # a trip carried in from the bid period before
    assert 'PMa && Number(PMa.door_min_leg) > 0' in src  # a later month's calibration from the pay model
    assert "sum.cr += doorH" not in src and "sum.cr += doorC" not in src
