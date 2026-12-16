"""1.8.5 (p): the paycheck forecast and imputed travel (Ryan, Dec 13, 2026: the Dec 7 advance came in under the
card's net). The advice's earnings line "Imp Travel" (the prior month's imputed travel) is federal taxable and Social
Security / Medicare wages but is not paid in cash. The pay model's new optional attributes: imp_travel (dollars) on
imp_travel_day (7 or 22, default 7), and fed_cal (a factor on the regular federal withholding, clamped 0.85..1.15)
from the fed_cal_from advice. Absent, every number is as before to the cent. Synthetic money only (made-up 300.00)."""
import json

import pytest

from test_paychecks_card import SRC, _run
from test_release_a_schedule_card import _read, _render

# a plain model: a flat 10% table, Social Security base 10,000, no deductions (as test_paychecks_card)
P = {"tables": {"single": [[0, 0, 0.10]]}, "w4": "single", "ss_base": 10000, "addl_med_at": 200000,
     "cap_402g": 24500, "cap_415c": 1000, "k401_pct": 0, "er_pct": 0, "allot": 300}
# a fuller model: brackets, benefits (so P.imputed counts), 401(k), employer share, after-tax, supplemental rate
RICH = {"tables": {"single": [[0, 0, 0.10], [20000, 2000, 0.22], [90000, 17400, 0.24]]}, "w4": "single",
        "ss_base": 184500, "addl_med_at": 200000, "cap_402g": 24500, "cap_415c": 72000, "k401_pct": 0.08,
        "er_pct": 0.15, "allot": 300, "medical": 100, "dental": 5, "imputed": 5, "aftertax": 50, "supp_rate": 0.22,
        "tax_year": 2026}
# three checks in a row on one year to date: a 7th, a 22nd (ER 415(c) excess, a meal line, supplemental pay), a January
RUN3 = ("const run=(P)=>{const Y={year:2026,ss_wages:180000,med_wages:198000,c415:70000,ee401:10000};"
        "const a=fwgCheck({date:'2026-12-07',gross:8000.55,eligible:8000.55,erBase:0},Y,P);"
        "const b=fwgCheck({date:'2026-12-22',gross:9123.45,eligible:9123.45,erBase:17124,meal:12.34,supp:500},Y,P);"
        "const c=fwgCheck({date:'2027-01-07',gross:7500,eligible:7500,erBase:0},Y,P); return {a,b,c,Y};};")
KEYS = ("gross", "erCash", "T", "fed", "ss", "med", "addl", "def", "pre", "aft", "net", "toChk")
# the three checks as the engine before 1.8.5 (b9e27e7) gave them for RICH in RUN3 (worked by running it). 1.8.6: the
# January check (2027 on a tax_year 2026 model) takes the published 2027 single table (FWG_LIMITS[2027].tables, IRS
# Pub 15-T 2027) in place of RICH's own: T 6,800 x 24 = 163,200 -> (18,549 + 37,475 x 24%) / 24 = 1,147.63 federal
BEFORE = {"a": dict(gross=8000.55, erCash=0, T=7260.51, fed=1567.52, ss=279, med=114.56, addl=53.1, def_=640.04,
                    pre=105, aft=50, net=5191.33, toChk=4891.33),
          "b": dict(gross=11061.97, erCash=1938.52, T=10219.75, fed=2267.74, ss=0, med=158.77, addl=98.55, def_=729.88,
                    pre=105, aft=50, net=7652.03, toChk=7352.03),
          "c": dict(gross=7500, erCash=0, T=6800, fed=1147.63, ss=458.8, med=107.3, addl=0, def_=600, pre=105, aft=50,
                    net=5031.27, toChk=4731.27)}


def _check(model, g, ytd):
    return _run("const P=%s; const y=%s; console.log(JSON.stringify(fwgCheck(%s,y,P)));"
                % (json.dumps(model), ytd, json.dumps(g)))


def _cents(v):
    return round(v * 100)


def test_absent_attributes_give_the_old_numbers_to_the_cent():
    # a regression guard: passes before and after (the old engine's figures, hard-coded above)
    for extra in ({}, {"imp_travel": 0, "imp_travel_day": 7, "fed_cal": None, "fed_cal_from": ""}, {"fed_cal": ""}):
        r = _run(RUN3 + "console.log(JSON.stringify(run(%s)));" % json.dumps(dict(RICH, **extra)))
        for k, want in BEFORE.items():
            got = {x: r[k][x] for x in KEYS}
            assert got == {x: want["def_" if x == "def" else x] for x in KEYS}, (extra, k)
        assert r["Y"] == {"year": 2027, "ss_wages": 7400, "med_wages": 7400, "c415": 600, "ee401": 600}


def test_imp_travel_rides_on_the_7th_into_taxable_and_fica_wages_only():
    # Social Security base used up and Additional Medicare already on: the advice's own case (December)
    ytd = "{year:2026,ss_wages:10000,med_wages:250000,c415:0,ee401:0}"
    g = {"date": "2026-12-07", "gross": 1000, "eligible": 1000, "erBase": 0}
    o, n = _check(P, g, ytd), _check(dict(P, imp_travel=300.00), g, ytd)
    assert o["T"] == 1000 and n["T"] == 1300 and n["mw"] == 1300 and n["imp"] == 300
    assert (o["fed"], o["med"], o["addl"], o["net"]) == (100, 14.5, 9, 876.5)
    assert (n["fed"], n["med"], n["addl"], n["ss"]) == (130, 18.85, 11.7, 0)
    for k in ("gross", "erCash", "def", "pre", "aft"):
        assert n[k] == o[k], k
    # net falls by exactly the added federal + Medicare + Additional Medicare: 30.00 + 4.35 + 2.70
    added = (n["fed"] - o["fed"]) + (n["med"] - o["med"]) + (n["addl"] - o["addl"])
    assert _cents(o["net"] - n["net"]) == _cents(added) == 3705 and n["net"] == 839.45
    # with Social Security room the 6.2% joins it (18.60), still nothing more
    ytd2 = "{year:2026,ss_wages:0,med_wages:0,c415:0,ee401:0}"
    o, n = _check(P, g, ytd2), _check(dict(P, imp_travel=300.00), g, ytd2)
    assert n["ss"] - o["ss"] == pytest.approx(18.60) and n["addl"] == o["addl"] == 0
    assert _cents(o["net"] - n["net"]) == _cents((n["fed"] - o["fed"]) + (n["ss"] - o["ss"]) + (n["med"] - o["med"]))


def test_rich_model_the_7th_rises_by_imp_travel_and_the_22nd_is_unchanged():
    r = _run(RUN3 + "console.log(JSON.stringify({o: run(%s), n: run(%s)}));"
             % (json.dumps(RICH), json.dumps(dict(RICH, imp_travel=300.00))))
    o, n = r["o"], r["n"]
    assert n["a"]["imp"] == 300 and o["a"]["imp"] == 0
    assert _cents(n["a"]["T"] - o["a"]["T"]) == 30000 and _cents(n["a"]["mw"] - o["a"]["mw"]) == 30000
    for k in ("gross", "erCash", "def", "pre", "aft"):
        assert n["a"][k] == o["a"][k], k
    lost = sum(n["a"][k] - o["a"][k] for k in ("fed", "ss", "med", "addl"))
    assert _cents(o["a"]["net"] - n["a"]["net"]) == _cents(lost) > 0
    # the 22nd carries none: every figure as without it
    assert n["b"]["imp"] == 0 and all(n["b"][k] == o["b"][k] for k in KEYS)
    # January's 7th carries it again (on the new year's wages)
    assert n["c"]["imp"] == 300 and _cents(n["c"]["T"] - o["c"]["T"]) == 30000
    assert _cents(n["Y"]["med_wages"] - o["Y"]["med_wages"]) == 30000


def test_imp_travel_day_22_moves_it_to_the_22nd():
    ytd = "{year:2026,ss_wages:10000,med_wages:0,c415:0,ee401:0}"
    m = dict(P, imp_travel=300.00, imp_travel_day=22)
    g7 = {"date": "2026-12-07", "gross": 1000, "eligible": 1000, "erBase": 0}
    g22 = dict(g7, date="2026-12-22")
    assert _check(m, g7, ytd)["T"] == 1000 and _check(m, g7, ytd)["imp"] == 0
    assert _check(m, g22, ytd)["T"] == 1300 and _check(m, g22, ytd)["imp"] == 300
    assert _check(dict(P, imp_travel=300.00), g22, ytd)["T"] == 1000  # default day 7: not the 22nd
    # pday (the caller's) names the payday a weekend moved: May 22 2027 is a Saturday, paid Friday May 21; Feb 7 2027 a
    # Sunday, paid Friday Feb 5 (with no pday the day of the month decides: before the 15th is the 7th)
    assert _check(m, dict(g7, date="2027-05-21", pday=22), ytd)["imp"] == 300
    assert _check(m, dict(g7, date="2026-12-14", pday=22), ytd)["imp"] == 300
    assert _check(dict(P, imp_travel=300.00), dict(g7, date="2027-02-05"), ytd)["imp"] == 300
    assert _check(dict(P, imp_travel=-5), g7, ytd)["imp"] == 0  # never negative


def test_fed_cal_scales_the_regular_withholding_and_is_clamped():
    ytd = "{year:2026,ss_wages:10000,med_wages:0,c415:0,ee401:0}"
    g = {"date": "2026-12-22", "gross": 1000, "eligible": 1000, "erBase": 0}
    base = _check(P, g, ytd)
    assert base["fed"] == 100 and base["cal"] is None
    for cal, fed, used in ((1.05, 105, 1.05), (1.5, 115, 1.15), (0.5, 85, 0.85), ("1.000", 100, 1), (1, 100, 1)):
        r = _check(dict(P, fed_cal=cal, fed_cal_from="2026-12-07"), g, ytd)
        assert (r["fed"], r["cal"]) == (fed, used), cal
        assert _cents(base["net"] - r["net"]) == _cents(fed - 100)  # only the federal moves
    for junk in (0, "x", None, -1):
        r = _check(dict(P, fed_cal=junk), g, ytd)
        assert r["fed"] == 100 and r["cal"] is None, junk
    # supplemental pay stays at the flat rate: (1000 - 200) at 10% = 80.00 x 1.10 = 88.00, plus 200 x 22% = 44.00
    r = _check(dict(P, fed_cal=1.10), dict(g, supp=200), ytd)
    assert r["fed"] == 132 and _check(P, dict(g, supp=200), ytd)["fed"] == 124


def test_the_tooltip_says_imputed_travel_and_the_calibration_only_when_used():
    m = dict(P, imp_travel=1234.5, fed_cal=1, fed_cal_from="2026-12-07", last_stub="2026-12-07")
    r = _run("const P=%s; const y={year:2026,ss_wages:0,med_wages:0,c415:0,ee401:0};"
             "const a=fwgCheck({date:'2026-12-07',gross:1000,eligible:1000,erBase:0,pday:7},y,P);"
             "const b=fwgCheck({date:'2026-12-22',gross:1000,eligible:1000,erBase:0,pday:22},y,P);"
             "const q={...P}; delete q.fed_cal; delete q.imp_travel;"
             "const c=fwgCheck({date:'2026-12-07',gross:1000,eligible:1000,erBase:0},y,q);"
             "const d={...P, fed_cal_from:'<b>'};"
             "console.log(JSON.stringify([fwgNotes(a,P), fwgNotes(b,P), fwgNotes(c,q), fwgNotes(a,d)]));"
             % json.dumps(m))
    cal = "Federal withholding calibrated x1.000 from the 2026-12-07 advice"
    assert r[0] == ["Imputed travel $1,234.50 (last month's, taxed, not paid)", cal]
    assert r[1] == [cal] and r[2] == []
    assert r[3][1] == cal  # a fed_cal_from that is not a date: the last stub's date


def test_source_passes_the_payday_and_draws_the_notes():
    assert "erBase: 0, pday: 7 }" in SRC and "meal: +PM.meal_nt || 0, pday: 22 }" in SRC
    assert "...fwgNotes(r, PM)," in SRC
    assert "+ (pre ? P.imputed || 0 : 0) + imp)" in SRC  # P.imputed kept as is (only with pre-tax benefits)


TIP_JS = """async (h) => { const c = document.createElement('flight-watcher-schedule-card');
  c.setConfig({}); document.body.appendChild(c);
  c.hass = {states: h, user: {is_owner: true}, callService: async () => {}};
  await new Promise((ok) => setTimeout(ok, 50));
  const r = c.shadowRoot, out = {};
  r.querySelectorAll('.tchk .ti').forEach((x) => { const k = x.querySelector('.k'), v = x.querySelector('[title]');
    if (k && v) out[k.textContent] = {tip: v.title, txt: v.textContent}; });
  c.remove(); return out; }"""


def _model(**extra):
    tbl = [[0, 0, 0.10], [20000, 2000, 0.22]]
    return {"state": "2026-11-20", "last_updated": "a", "attributes": dict({
        "last_stub": "2026-11-20", "tax_year": 2026, "w4": "single", "supp_rate": 0.22, "tables": {"single": tbl},
        "medical": 100.0, "dental": 5.0, "imputed": 5.0, "aftertax": 50.0, "allot": 300.0, "meal_nt": 0,
        "ss_base": 184500, "addl_med_at": 200000, "cap_415c": 72000, "cap_402g": 24500, "k401_pct": 0.08,
        "er_pct": 0.15, "c415_start": 0, "ytd": {"year": 2026, "ss_wages": 184500.0, "med_wages": 150000.0,
                                                 "c415": 30000.0, "ee401": 10000.0},
        "paid": {"2026-11-06": 3000.25, "2026-11-20": 4000.25}}, **extra)}


def _admin(updated="a", **extra):
    s = _read()
    s["sensor.flight_watcher_state"]["attributes"]["role"] = "admin"
    s["sensor.flight_watcher_pay_model"] = dict(_model(**extra), last_updated=updated)
    return s


def test_admin_card_tooltips_show_imputed_travel_on_the_7th_and_the_calibration():
    st = _admin
    got = _render([("plain", TIP_JS, st()),
                   ("imp", TIP_JS, st(imp_travel=300.00, fed_cal=1.0, fed_cal_from="2026-11-20"))])
    p, i = got["plain"], got["imp"]
    assert set(p) >= {"Dec 7", "Dec 22"} and set(i) >= {"Dec 7", "Dec 22"}
    assert "Imputed travel" not in p["Dec 7"]["tip"] and "calibrated" not in p["Dec 7"]["tip"]
    assert "Imputed travel $300.00 (last month's, taxed, not paid)" in i["Dec 7"]["tip"]
    assert "Federal withholding calibrated x1.000 from the 2026-11-20 advice" in i["Dec 7"]["tip"]
    assert "Imputed travel" not in i["Dec 22"]["tip"] and "calibrated x1.000" in i["Dec 22"]["tip"]
    # the 7th's net falls (Social Security base used up: 300.00 x (22% + 1.45%) = 70.35); the gross stays
    money = lambda t: float(t.replace("$", "").replace(",", ""))  # noqa: E731
    assert money(p["Dec 7"]["txt"]) - money(i["Dec 7"]["txt"]) in (70, 71)
    gross = [ln for ln in p["Dec 7"]["tip"].split("\n") if ln.startswith("Gross ")]
    assert gross and gross[0] in i["Dec 7"]["tip"]


# 1.8.5 (p review): the same open card given a new hass three times (the pay model alone changes each time)
TIPS3_JS = """async (s) => { const c = document.createElement('flight-watcher-schedule-card');
  c.setConfig({}); document.body.appendChild(c);
  const tips = () => { const out = {};
    c.shadowRoot.querySelectorAll('.tchk .ti').forEach((x) => { const k = x.querySelector('.k'),
      v = x.querySelector('[title]'); if (k && v) out[k.textContent] = v.title; }); return out; };
  const out = [];
  for (const st of s) { c.hass = {states: st, user: {is_owner: true}, callService: async () => {}};
    await new Promise((ok) => setTimeout(ok, 50)); out.push(tips()); }
  c.remove(); return out; }"""


def test_a_new_pay_model_redraws_an_open_admin_card():
    # 1.8.5 (p-1): the routine republishes the model after each advice; an open admin card shows its imp_travel and
    # fed_cal at once (the pay model's last_updated is in the admin part of the redraw signature), and drops them when
    # the next model has none. Before: the card kept the first model's numbers until another entity changed.
    imp = dict(imp_travel=300.00, fed_cal=1.0, fed_cal_from="2026-11-20")
    got = _render([("seq", TIPS3_JS, [_admin("a"), _admin("b", **imp), _admin("c")])])["seq"]
    assert all({"Dec 7", "Dec 22"} <= set(t) for t in got)
    assert "Imputed travel" not in got[0]["Dec 7"] and "calibrated" not in got[0]["Dec 7"]
    assert "Imputed travel $300.00 (last month's, taxed, not paid)" in got[1]["Dec 7"]
    assert "Federal withholding calibrated x1.000 from the 2026-11-20 advice" in got[1]["Dec 22"]
    assert "Imputed travel" not in got[2]["Dec 7"] and "calibrated" not in got[2]["Dec 22"]


def test_imp_travel_day_from_the_15th_on_names_the_22nd():
    # 1.8.5 (p-2): imp_travel_day follows the rule a check's own payday uses (before the 15th is the 7th), so 20 or
    # 21 (the date a 22nd is paid after a weekend move) means the 22nd. Before: only exactly 22 did (20: the 7th)
    ytd = "{year:2026,ss_wages:10000,med_wages:0,c415:0,ee401:0}"
    g7 = {"date": "2026-12-07", "gross": 1000, "eligible": 1000, "erBase": 0, "pday": 7}
    g22 = dict(g7, date="2026-12-22", pday=22)
    for day, on7, on22 in ((22, 0, 300), ("22", 0, 300), (21, 0, 300), (20, 0, 300), ("21", 0, 300), (15, 0, 300),
                           (14, 300, 0), (7, 300, 0), (5, 300, 0), ("7", 300, 0), ("x", 300, 0), (None, 300, 0)):
        m = dict(P, imp_travel=300.00, imp_travel_day=day)
        assert (_check(m, g7, ytd)["imp"], _check(m, g22, ytd)["imp"]) == (on7, on22), day


def test_imp_travel_counts_in_the_social_security_wages_year_to_date():
    # 1.8.5 (p-t1): imputed travel fills the Social Security wage base like any wage: 8,800 to date, a 7th of 1,000
    # plus 300.00 meets the 10,000 base (1,200 at 6.2% = 74.40), so the 22nd after it owes none
    m = dict(P, imp_travel=300.00)
    r = _run("const P=%s; const Y={year:2026,ss_wages:8800,med_wages:8800,c415:0,ee401:0};"
             "const a=fwgCheck({date:'2026-12-07',gross:1000,eligible:1000,erBase:0,pday:7},Y,P);"
             "const y7={...Y};"
             "const b=fwgCheck({date:'2026-12-22',gross:1000,eligible:1000,erBase:0,pday:22},Y,P);"
             "console.log(JSON.stringify({a,b,y7,Y}));" % json.dumps(m))
    assert r["a"]["imp"] == 300 and r["a"]["ss"] == 74.4
    assert r["y7"]["ss_wages"] == 10000 and r["y7"]["med_wages"] == 10100
    assert r["b"]["imp"] == 0 and r["b"]["ss"] == 0 and r["b"]["net"] == 885.5
    assert r["Y"]["ss_wages"] == 10000 and r["Y"]["med_wages"] == 11100


def test_the_tooltip_names_fed_cal_from_and_the_factor_the_engine_used():
    # 1.8.5 (p-t2, p-t3): fed_cal_from and last_stub differ when the newest advice is an off-cycle check (the routine
    # keeps the calibration's own advice), and the line prints the clamped factor applied, never the raw attribute
    m = dict(P, fed_cal=1.5, fed_cal_from="2026-11-06", last_stub="2026-11-20")
    r = _run("const P=%s; const y={year:2026,ss_wages:10000,med_wages:0,c415:0,ee401:0};"
             "const a=fwgCheck({date:'2026-12-22',gross:1000,eligible:1000,erBase:0,pday:22},y,P);"
             "console.log(JSON.stringify({a, n: fwgNotes(a,P)}));" % json.dumps(m))
    assert r["a"]["cal"] == 1.15 and r["a"]["fed"] == 115
    assert r["n"] == ["Federal withholding calibrated x1.150 from the 2026-11-06 advice"]
