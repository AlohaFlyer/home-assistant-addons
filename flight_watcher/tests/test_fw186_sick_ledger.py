"""1.8.6 (Ryan, Dec 15, 2026): sick leave on the schedule card and the 2027 federal tables.

Out sick for a trip on his line, a Bid Run pilot is Paid and Credited the trip's credit (PWA 12.B.6.a, 12.C.4.b) and
his sick bank is debited it; once the bank is out, vacation pays the rest on the Chief Pilot's approval. FLICA keeps
the trip's credit in its month credit (Other prices it), so pay is the same: the card shows each SICK block's original
trip and credit (from the stored versions) and where its pay comes from (the pay model's leave), never adding it to a
total twice. A check in 2027 uses the IRS Pub 15-T (2027) Percentage Method tables. Synthetic data only (made-up trips,
hours and money)."""
import json
import shutil
import subprocess

import pytest

from test_paychecks_card import SRC, _run
from test_release_a_schedule_card import _read, _render


def _sick_src():
    lines = [ln for ln in SRC.split("\n") if ln.startswith(("const hrs = ", "const FWG_ISO = ", "const fwgDay = ",
                                                              "const fwgMins = "))]
    a = SRC.index("const FWS_ACC = ")
    b = SRC.index("return { rows, debits, log, left: unk ? null : bank, vleft: unk ? null : vbank };", a)  # 1.8.8: vleft
    b = SRC.index("\n};\n", b) + 4
    f = SRC.index("function fwSplit(")
    return "\n".join(lines) + "\n" + SRC[f:SRC.index("\n}\n", f) + 3] + "\n" + SRC[a:b]


def _js(js):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    out = subprocess.run(["node", "-e", _sick_src() + js], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_paydays_move_off_the_weekend_to_the_friday_before():
    r = _js("console.log(JSON.stringify([fwsPay(2026,10,22), fwsPay(2027,0,22), fwsPay(2027,1,7), fwsPay(2026,11,7),"
            " fwsPay(2026,12,7)]))")
    assert r == ["2026-11-20", "2027-01-22", "2027-02-05", "2026-12-07", "2027-01-07"]


def _v(ver, items, trips):
    return {"ver": ver, "items": [dict(trip=t, start=s, end=e) for t, s, e in items],
            "trips": {k: {"credit": c} for k, c in trips.items()}}


VERS = [
    _v("3.001", [("X1001", "2027-03-03", "2027-03-05"), ("X1002", "2027-03-10", "2027-03-11"),
                 ("X1003", "2027-03-20", "2027-03-21")],
       {"X1001|2027-03-03": "15:00", "X1002|2027-03-10": "12:30", "X1003|2027-03-20": "10:00"}),
    # X1002's days go empty, then SICK: the empty days keep it; X1003 gives way to VAC first: that clears it
    _v("3.002", [("X1001", "2027-03-03", "2027-03-05"), ("VAC", "2027-03-20", "2027-03-21")],
       {"X1001|2027-03-03": "15:00"}),
    _v("3.003", [("SICK", "2027-03-03", "2027-03-04"), ("SICK", "2027-03-10", "2027-03-11"),
                 ("SICK", "2027-03-20", "2027-03-21")], {}),
]
MON = {"items": VERS[-1]["items"]}


def test_sick_blocks_find_the_trip_each_replaced_and_its_credit():
    r = _js("const V=%s, M=%s; console.log(JSON.stringify(fwSickBlocks(M, V, (d) => d >= '2027-03-01')))"
            % (json.dumps(VERS), json.dumps(MON)))
    assert [(b["start"], b["end"], b["h"]) for b in r] == [
        ("2027-03-03", "2027-03-04", 15.0), ("2027-03-10", "2027-03-11", 12.5), ("2027-03-20", "2027-03-21", None)]
    assert [[(o["trip"], o["start"], o["h"], o["ver"]) for o in b["orig"]] for b in r] == [
        [("X1001", "2027-03-03", 15.0, "3.002")], [("X1002", "2027-03-10", 12.5, "3.001")], []]
    # a day outside the bid period is no part of a block; a month with no SICK has none
    r2 = _js("const V=%s, M=%s; console.log(JSON.stringify([fwSickBlocks(M, V, (d) => d !== '2027-03-03')[0].days,"
             " fwSickBlocks({items: []}, V, () => true)]))" % (json.dumps(VERS), json.dumps(MON)))
    assert r2 == [["2027-03-04"], []]


def test_a_trip_split_across_two_sick_blocks_counts_once():
    v = [_v("4.001", [("X2001", "2027-04-05", "2027-04-08")], {"X2001|2027-04-05": "20:00"}),
         _v("4.002", [("SICK", "2027-04-05", "2027-04-06"), ("SICK", "2027-04-07", "2027-04-08")], {})]
    r = _js("const V=%s; console.log(JSON.stringify(fwSickBlocks({items: V[1].items}, V, () => true)))" % json.dumps(v))
    # the second block is the rest of the same trip: 0 h (cont), so the ledger never debits the trip twice
    assert [(b["h"], b["cont"]) for b in r] == [(20.0, False), (0, True)] and r[1]["orig"] == []


def test_a_trip_across_the_bid_period_edge_counts_its_part_in_each_month():
    # X3001 Jan 29 - Jan 31, 20:00 credit, three duties of 5:00 block, one a day (HST departures 10:00): January's bid
    # period (to Jan 30) holds two, February's one. No duty credit on file: by block share (an estimate), 6:40 in
    # February and the rest (13:20) in the bid period of its first day, so the two months add up to the trip
    du = [{"dep": 600 + 1440 * i, "blk": 300} for i in range(3)]
    v = [{"ver": "1.001", "items": [{"trip": "X3001", "start": "2027-01-29", "end": "2027-01-31"}],
          "trips": {"X3001|2027-01-29": {"credit": "20:00", "blk": "15:00", "duties": du}}},
         {"ver": "1.002", "items": [{"trip": "SICK", "start": "2027-01-29", "end": "2027-01-31"}], "trips": {}}]
    js = ("const V=%s, M={items: V[1].items}; const jan={from:'2027-01-01',to:'2027-01-30'}, feb={from:'2027-01-31',to:'2027-02-28'};"
          "const n=fwSickBlocks(M, V, (d) => d <= '2027-01-30', jan), d=fwSickBlocks(M, V, (d) => d >= '2027-01-31', feb);"
          "const V2=JSON.parse(JSON.stringify(V)); delete V2[0].trips['X3001|2027-01-29'].duties;"
          "const n2=fwSickBlocks(M, V2, (d) => d <= '2027-01-30', jan), d2=fwSickBlocks(M, V2, (d) => d >= '2027-01-31', feb);"
          "const L=fwSickLedger({as_of:'2027-01-07', sick:30}, [{key:'2027-01', sick:true, blocks:[{id:'n', h:n[0].h}]},"
          " {key:'2027-02', sick:true, blocks:[{id:'d', h:d[0].h}]}]);"
          "console.log(JSON.stringify([n[0].h, d[0].h, n[0].orig[0].part, d[0].orig[0].est, n2[0].h, d2[0].h, d2[0].orig[0].part,"
          " L.debits['2027-01'].sick + L.debits['2027-02'].sick]))") % json.dumps(v)
    r = _js(js)
    assert [round(x, 4) if isinstance(x, float) else x for x in r] == [
        round(800 / 60, 4), round(400 / 60, 4), "split", True, 20.0, 0, "other", 20]
    # the home month's page item can end at its last row (Jan 29 here); its duties still split it. A month whose own
    # record lacks the duties takes them from the shared map (du: every month's versions), so the parts still add up
    js2 = ("const V=%s, M={items: V[1].items}; const jan={from:'2027-01-01',to:'2027-01-30'}, feb={from:'2027-01-31',to:'2027-02-28'};"
           "const S=JSON.parse(JSON.stringify(V)); S[0].items[0].end='2027-01-29';"
           "const N=JSON.parse(JSON.stringify(V)); const du={'X3001|2027-01-29': N[0].trips['X3001|2027-01-29'].duties}; delete N[0].trips['X3001|2027-01-29'].duties;"
           "console.log(JSON.stringify([fwSickBlocks(M, S, (d) => d <= '2027-01-30', jan)[0].h,"
           " fwSickBlocks(M, N, (d) => d <= '2027-01-30', jan, du)[0].h, fwSickBlocks(M, N, (d) => d >= '2027-01-31', feb, du)[0].h]))") % json.dumps(v)
    assert [round(x, 4) for x in _js(js2)] == [round(800 / 60, 4), round(800 / 60, 4), round(400 / 60, 4)]


def test_a_trip_the_next_months_page_never_lists_gives_that_month_its_part():
    # 1.8.6 review rounds 3-4: X3001 Jan 29 - Feb 1 (20:00, four 5:00 duties, one a day). February's page starts Jan 31,
    # where the trip is already under way: FLICA lists a pairing on its first day only, so February's versions never
    # hold it. January takes its part (10:00); fwSickChain puts the trip on February's SICK days through Feb 1 (its other
    # 10:00), or gives it back to January when February has none
    du = [{"dep": 600 + 1440 * i, "blk": 300, "tcrd": "5:00"} for i in range(4)]
    jan = [{"ver": "1.001", "items": [{"trip": "X3001", "start": "2027-01-29", "end": "2027-01-31"}],
            "trips": {"X3001|2027-01-29": {"credit": "20:00", "blk": "20:00", "duties": du}}},
           {"ver": "1.002", "items": [{"trip": "SICK", "start": "2027-01-29", "end": "2027-01-31"}], "trips": {}}]
    it = lambda t, a, b: {"trip": t, "start": a, "end": b}  # noqa: E731

    def fv(*vs):
        return [{"ver": f"2.{n + 1:03d}", "items": [it(*x) for x in items], "trips": trips} for n, (items, trips) in enumerate(vs)]
    cases = [
        # Y3002 next to it: one block over both, merged
        fv(([("Y3002", "2027-02-02", "2027-02-04")], {"Y3002|2027-02-02": {"credit": "12:00"}}), ([("SICK", "2027-01-31", "2027-02-04")], {})),
        fv(([], {}), ([("SICK", "2027-01-31", "2027-02-01")], {})),                       # alone
        fv(([], {}), ([], {})),                                                           # no SICK there: back to January
        # Z3003 was on Jan 31 - Feb 2 before the trade that brought X3001: the trip replaces it (never both)
        fv(([("Z3003", "2027-01-31", "2027-02-02")], {"Z3003|2027-01-31": {"credit": "12:00"}}), ([], {}),
           ([("SICK", "2027-01-31", "2027-02-01")], {})),
        # the sick call runs on into a reserve: those days are unknown, January keeps only its own part
        fv(([("RES", "2027-02-02", "2027-02-04")], {}), ([("SICK", "2027-01-31", "2027-02-04")], {})),
        fv(([("SICK", "2027-01-31", "2027-02-01")], {})),                                 # SICK from February's first version
        fv(([], {}), ([("SICK", "2027-01-31", "2027-01-31"), ("SICK", "2027-02-01", "2027-02-01")], {})),  # two blocks
        # round 5: a turn starting on its last day (back to back: FLICA starts it on the day the trip comes home) stays,
        # and so does a reserve there that turned SICK (unknown); before its last day the trip was on the day
        fv(([("R4002", "2027-02-01", "2027-02-01")], {"R4002|2027-02-01": {"credit": "6:00"}}), ([("SICK", "2027-01-31", "2027-02-01")], {})),
        fv(([("RES", "2027-02-01", "2027-02-01")], {}), ([("SICK", "2027-01-31", "2027-02-01")], {})),
        fv(([("RES", "2027-01-31", "2027-02-01")], {}), ([("SICK", "2027-01-31", "2027-02-01")], {})),  # a reserve from before
    ]
    js = ("const J=%s, C=%s, du0={'X3001|2027-01-29': J[0].trips['X3001|2027-01-29'].duties};"
          "const jb={from:'2027-01-01',to:'2027-01-30'}, fb={from:'2027-01-31',to:'2027-02-28'};"
          "const run=(FV, JV, du) => { const by=fwSickChain(['2027-02', '2027-01'], (k, pre) => k === '2027-01'"
          " ? fwSickBlocks({items: JV[1].items}, JV, (d) => d <= jb.to, jb, du, pre)"
          " : fwSickBlocks({items: FV[FV.length - 1].items}, FV, (d) => d >= fb.from, fb, du, pre), (k) => k === '2027-02' ? '2027-01' : '2026-12');"
          " const L=fwSickLedger({as_of:'2027-01-07', sick:50}, ['2027-01', '2027-02'].map((k) => ({key: k, sick: true, blocks: by[k].map((b, i) => ({id: k + i, h: b.h}))})));"
          " return [by['2027-01'].map((b) => b.h), by['2027-02'].map((b) => [b.h, b.orig.map((x) => [x.trip, x.h, x.part]), b.cont, b.lost]),"
          " L.debits['2027-01'].unk ? null : L.debits['2027-01'].sick]; };"
          "const J2=JSON.parse(JSON.stringify(J)); delete J2[0].trips['X3001|2027-01-29'].duties;"
          "console.log(JSON.stringify([...C.map((F) => run(F, J, du0)), run(C[1], J2, {})]))") % (json.dumps(jan), json.dumps(cases))
    r = _js(js)
    t = ["X3001", 10.0, "tail"]
    assert r[0] == [[10.0], [[22.0, [t, ["Y3002", 12.0, ""]], False, []]], 10.0]
    assert r[1] == [[10.0], [[10.0, [t], False, []]], 10.0]
    assert r[2] == [[20.0], [], 20.0]
    assert r[3] == [[10.0], [[10.0, [t], False, []]], 10.0]
    assert r[4] == [[10.0], [[None, [t], False, ["2027-02-02", "2027-02-03", "2027-02-04"]]], 10.0]
    assert r[5] == [[10.0], [[10.0, [t], False, []]], 10.0]
    assert r[6] == [[10.0], [[10.0, [t], False, []], [0, [], True, []]], 10.0]
    assert r[7] == [[10.0], [[16.0, [t, ["R4002", 6.0, ""]], False, []]], 10.0]
    assert r[8] == [[10.0], [[None, [t], False, ["2027-02-01"]]], 10.0]
    assert r[9] == [[10.0], [[10.0, [t], False, []]], 10.0]
    # no duty times on file: January takes it all (an estimate), February's SICK day over it is known at 0:00
    assert r[10] == [[20.0], [[0, [["X3001", 0, "tail"]], False, []]], 20.0]


def test_a_back_to_back_trip_on_the_edge_trips_last_day_counts_beside_it():
    # 1.8.6 review round 6: X3001 Jan 29 - 31 (15:00, three 5:00 duties), so its only day in February's bid period
    # (from Jan 31) is its last. R4002 (6:00) starts that day, back to back, and both turned SICK: February holds the
    # trip's 5:00 and R4002's 6:00, January its 10:00. A reserve starting there instead leaves February unknown
    du = [{"dep": 600 + 1440 * i, "blk": 300, "tcrd": "5:00"} for i in range(3)]
    jan = [{"ver": "1.001", "items": [{"trip": "X3001", "start": "2027-01-29", "end": "2027-01-31"}],
            "trips": {"X3001|2027-01-29": {"credit": "15:00", "blk": "15:00", "duties": du}}},
           {"ver": "1.002", "items": [{"trip": "SICK", "start": "2027-01-29", "end": "2027-01-31"}], "trips": {}}]
    feb = lambda t, tr: [{"ver": "2.001", "items": [{"trip": t, "start": "2027-01-31", "end": "2027-01-31"}], "trips": tr},  # noqa: E731
                         {"ver": "2.002", "items": [{"trip": "SICK", "start": "2027-01-31", "end": "2027-01-31"}], "trips": {}}]
    js = ("const J=%s, C=%s, du={'X3001|2027-01-29': J[0].trips['X3001|2027-01-29'].duties};"
          "const jb={from:'2027-01-01',to:'2027-01-30'}, fb={from:'2027-01-31',to:'2027-02-28'};"
          "console.log(JSON.stringify(C.map((F) => { const by=fwSickChain(['2027-01', '2027-02'], (k, pre) => k === '2027-01'"
          " ? fwSickBlocks({items: J[1].items}, J, (d) => d <= jb.to, jb, du, pre) : fwSickBlocks({items: F[1].items}, F, (d) => d >= fb.from, fb, du, pre),"
          " (k) => k === '2027-02' ? '2027-01' : '2026-12');"
          " return [by['2027-01'].map((b) => b.h), by['2027-02'].map((b) => [b.h, b.orig.map((x) => [x.trip, x.h, x.part]), b.lost])]; })))") % (
        json.dumps(jan), json.dumps([feb("R4002", {"R4002|2027-01-31": {"credit": "6:00"}}), feb("RES", {})]))
    r = _js(js)
    assert r[0] == [[10.0], [[11.0, [["R4002", 6.0, ""], ["X3001", 5.0, "tail"]], []]]]
    assert r[1] == [[10.0], [[None, [["X3001", 5.0, "tail"]], ["2027-01-31"]]]]


def test_the_schedule_month_is_the_newest_version_and_a_code_before_sick_clears_the_trip():
    # the stored versions lag the live month (a new trip's times still being read): a day still a trip in the last
    # stored version but SICK on the live month takes that trip; SICK, then RES, then SICK again is unknown
    lag = [_v("5.001", [("X1001", "2027-05-03", "2027-05-04"), ("X2002", "2027-05-05", "2027-05-06")],
              {"X1001|2027-05-03": "14:00", "X2002|2027-05-05": "11:00"}),
           _v("5.002", [("SICK", "2027-05-03", "2027-05-04"), ("X2002", "2027-05-05", "2027-05-06")], {"X2002|2027-05-05": "11:00"})]
    live = {"items": [{"trip": "SICK", "start": "2027-05-03", "end": "2027-05-06"}, {"trip": "X3003", "start": "2027-05-20", "end": "2027-05-21"}]}
    again = [_v("5.001", [("X1001", "2027-05-03", "2027-05-04")], {"X1001|2027-05-03": "14:00"}),
             _v("5.002", [("SICK", "2027-05-03", "2027-05-04")], {}), _v("5.003", [("RES", "2027-05-03", "2027-05-04")], {}),
             _v("5.004", [("SICK", "2027-05-03", "2027-05-04")], {})]
    r = _js("const A=%s, L=%s, B=%s; console.log(JSON.stringify([fwSickBlocks(L, A, () => true)[0].h,"
            " fwSickBlocks({items: B[3].items}, B, () => true)[0].h]))" % (json.dumps(lag), json.dumps(live), json.dumps(again)))
    assert r == [25.0, None]


def test_sick_in_the_middle_of_a_trip_still_on_the_schedule_is_unknown():
    v = [_v("4.001", [("X4004", "2027-04-12", "2027-04-15")], {"X4004|2027-04-12": "20:00"}),
         _v("4.002", [("X4004", "2027-04-12", "2027-04-13"), ("SICK", "2027-04-14", "2027-04-15")], {"X4004|2027-04-12": "9:00"})]
    r = _js("const V=%s; console.log(JSON.stringify(fwSickBlocks({items: V[1].items}, V, () => true)))" % json.dumps(v))
    assert r[0]["h"] is None and r[0]["orig"][0]["part"] == "flown" and r[0]["orig"][0]["full"] == 20.0


def test_a_sick_day_whose_trip_was_never_on_file_makes_its_block_unknown():
    # SICK from the first version on (Apr 22-23) merges with a known trip's SICK days (Apr 20-21): the block is
    # unknown, never the known part alone; a day nothing was ever on (Apr 24) adds nothing to a known block
    v = [_v("4.001", [("X5005", "2027-04-20", "2027-04-21"), ("SICK", "2027-04-22", "2027-04-23")], {"X5005|2027-04-20": "12:00"}),
         _v("4.002", [("SICK", "2027-04-20", "2027-04-23")], {})]
    w = [_v("4.001", [("X5005", "2027-04-20", "2027-04-21")], {"X5005|2027-04-20": "12:00"}),
         _v("4.002", [("SICK", "2027-04-20", "2027-04-24")], {})]
    c = [_v("4.001", [("X5005", "2027-04-20", "2027-04-21")], {"X5005|2027-04-20": "12:00"}),
         _v("4.002", [("RES", "2027-04-20", "2027-04-21")], {}), _v("4.003", [("SICK", "2027-04-20", "2027-04-21")], {})]
    r = _js("const A=%s, B=%s, C=%s; const f=(V) => fwSickBlocks({items: V[V.length - 1].items}, V, () => true)[0].h;"
            " console.log(JSON.stringify([f(A), f(B), f(C)]))" % (json.dumps(v), json.dumps(w), json.dumps(c)))
    assert r == [None, 12.0, None]
    # the rest of a trip counted before plus a day that turned SICK from a code: unknown, never the rest alone (cont)
    x = [_v("4.001", [("X5005", "2027-04-05", "2027-04-08"), ("RES", "2027-04-09", "2027-04-09")], {"X5005|2027-04-05": "20:00"}),
         _v("4.002", [("SICK", "2027-04-05", "2027-04-06"), ("SICK", "2027-04-07", "2027-04-09")], {})]
    r = _js("const V=%s; console.log(JSON.stringify(fwSickBlocks({items: V[1].items}, V, () => true).map((b) => [b.h, b.cont, b.rest, b.lost])))"
            % json.dumps(x))
    assert r == [[20.0, False, False, []], [None, False, True, ["2027-04-09"]]]


def test_an_unknown_credit_makes_that_debit_and_every_later_one_unknown():
    m = [{"key": "2027-02", "sick": True, "blocks": [{"id": "x", "h": 3.0}, {"id": "y", "h": None}, {"id": "z", "h": 2.0}]},
         {"key": "2027-03", "sick": True, "blocks": [{"id": "a", "h": 6.0}]}]
    r = _ledger(dict(LEAVE, as_of="2027-02-05"), m)
    assert r["rows"]["x"]["sick"] == 3.0 and not r["rows"]["x"]["unk"]
    assert r["rows"]["y"]["unk"] and r["rows"]["z"]["unk"] and r["rows"]["a"]["unk"]
    assert r["debits"]["2027-02"]["unk"] and r["debits"]["2027-03"]["unk"] and r["left"] is None
    assert [(e["kind"], e["key"], e["unk"]) for e in r["log"]] == [
        ("debit", "2027-02", True), ("acc", "2027-02", True), ("debit", "2027-03", True), ("acc", "2027-03", True)]


def _pub_months(n_after):
    """Synthetic: X1001 awarded Mar 8-9 (14:00), traded for X2002 (11:30) in .004, SICK in .010, then n_after more
    versions (another trip's times)."""
    from store import Store  # noqa: F401  (the caller's db)
    vs = []
    for i in range(1, 11 + n_after):
        trip = "X1001" if i < 4 else "X2002" if i < 10 else "SICK"
        it = [{"trip": trip, "start": "2027-03-08", "end": "2027-03-09"}, {"trip": "X3003", "start": "2027-03-25", "end": "2027-03-26"}]
        vs.append({"ver": f"3.{i:03d}", "n": i, "items": it, "fp": str(i),
                   "trips": {"X1001|2027-03-08": {"credit": "14:00"}, "X2002|2027-03-08": {"credit": "11:30"},
                             "X3003|2027-03-25": {"credit": f"10:{i % 60:02d}"}}})
    return vs


def test_published_keeps_the_versions_each_sick_day_needs(tmp_path):
    import versions as VER
    from store import Store
    db = Store(str(tmp_path / "v.db"))
    vs = _pub_months(30)
    db.put("sched_versions:2027-03", vs)
    pub = VER.published(db, {"2027-03": {}})["2027-03"]["versions"]
    got = [v["ver"] for v in pub]
    # the award, the version before the days turned SICK (.009) and the one they did (.010), and the latest 24
    assert got[:3] == ["3.001", "3.009", "3.010"] and got[3:] == [f"3.{i:03d}" for i in range(17, 41)]
    assert VER.sick_pins(vs) == {8, 9, 39}  # and X3003's days' last version (the latest)
    # the card's walk on the published list finds the trip actually replaced, as on every version
    js = ("const P=%s, F=%s, M={items: F[F.length - 1].items}; const one=(V) => fwSickBlocks(M, V, () => true)[0];"
          "console.log(JSON.stringify([one(P).h, one(P).orig[0].trip, one(F).h, one([P[0]].concat(P.slice(3))).orig[0].trip]))")
    r = _js(js % (json.dumps(pub), json.dumps(vs)))
    assert [round(r[0], 2), r[1], round(r[2], 2), r[3]] == [11.5, "X2002", 11.5, "X1001"]
    # no SICK: still the award and the latest 24
    plain = [dict(v, items=[{"trip": "X1001", "start": "2027-03-08", "end": "2027-03-09"}]) for v in vs]
    db.put("sched_versions:2027-03", plain)
    assert len(VER.published(db, {"2027-03": {}})["2027-03"]["versions"]) == VER.MAX_PUBLISHED


LEAVE = {"as_of": "2027-03-07", "sick": 4.0, "acc_sick": 0, "vac_ok": "2027-03-01"}
MONTHS = [{"key": "2027-02", "sick": False, "blocks": []},
          {"key": "2027-03", "sick": True, "blocks": [{"id": "a", "h": 6.0}, {"id": "b", "h": 12.5}]}]


def _ledger(leave, months=MONTHS, pend=True):
    return _js("console.log(JSON.stringify(fwSickLedger(%s, %s, %s)))"
               % (json.dumps(leave), json.dumps(months), "true" if pend else "false"))


def test_the_bank_pays_first_then_approved_vacation():
    r = _ledger(LEAVE)
    # February: debited Mar 22 (nothing), its 7.50 accrual posts Apr 7; March is debited Apr 22: bank 4 + 7.5 = 11.5
    d = r["debits"]["2027-03"]
    assert d["date"] == "2027-04-22" and d["before"] == 11.5 and d["acc"] == [{"key": "2027-02", "h": 7.5, "date": "2027-04-07", "unk": False}]
    assert r["rows"]["a"] == {"sick": 6.0, "vac": 0, "none": 0, "before": 11.5, "after": 5.5, "debit": "2027-04-22", "unk": False,
                                **({"vbefore": None, "vafter": None} if "vafter" in r["rows"]["a"] else {})}  # 1.8.8
    assert r["rows"]["b"] == {"sick": 5.5, "vac": 7.0, "none": 0, "before": 5.5, "after": 0, "debit": "2027-04-22", "unk": False,
                                **{k: r["rows"]["b"][k] for k in ("vbefore", "vafter") if k in r["rows"]["b"]}}  # 1.8.8
    assert (d["sick"], d["vac"], d["none"], d["after"]) == (11.5, 7.0, 0, 0)
    # March had a sick call: its accrual is acc_sick (0 by default, PWA 12.A.1.b), posting May 7
    assert r["left"] == 0


def test_the_worst_case_counts_no_accrual_and_no_approval_leaves_it_uncovered():
    w = _ledger(LEAVE, pend=False)["debits"]["2027-03"]
    assert (w["before"], w["sick"], w["vac"]) == (4.0, 4.0, 14.5)
    n = _ledger(dict(LEAVE, vac_ok=""))["debits"]["2027-03"]
    assert (n["sick"], n["vac"], n["none"]) == (11.5, 0, 7.0)
    # an accrual or debit on or before the advice date is already in its figure
    s = _ledger(dict(LEAVE, as_of="2027-04-07"))["debits"]["2027-03"]
    assert s["before"] == 4.0 and s["acc"] == []
    # a month with a sick call earns acc_sick, one without 7.50 (PWA 12.A.1.a)
    m = [dict(MONTHS[0], sick=True), MONTHS[1]]
    assert _ledger(dict(LEAVE, acc_sick=5.65), m)["debits"]["2027-03"]["before"] == 9.65
    assert _ledger({"as_of": "", "sick": 1}) is None and _ledger({"as_of": "2027-03-07", "sick": "x"}) is None


def test_2027_checks_use_the_published_2027_tables_and_2026_keeps_the_model():
    # Pub 15-T (2027) annual MFJ with the Step 2 box: over 68,625 -> 5,987 + 22%. Semimonthly 5,000.00 = 120,000 a
    # year: (5,987 + 51,375 x 22%) / 24 = 720.40. The same wage in 2026 keeps the pay model's own (made-up 10%) table
    P = {"tables": {"married_checkbox": [[0, 0, 0.10]], "single": [[0, 0, 0.10]]}, "w4": "married_checkbox",
         "ss_base": 184500, "addl_med_at": 200000, "cap_402g": 24500, "cap_415c": 72000, "tax_year": 2026}
    js = ("const P=%s; const y=()=>({year:2026,ss_wages:0,med_wages:0,c415:0,ee401:0});"
          "console.log(JSON.stringify([fwgCheck({date:'2026-12-22',gross:5000,eligible:5000,erBase:0},y(),P).fed,"
          "fwgCheck({date:'2027-01-22',gross:5000,eligible:5000,erBase:0},y(),P).fed,"
          "fwgCheck({date:'2027-01-22',gross:5000,eligible:5000,erBase:0},y(),{...P,w4:'single'}).fed,"
          "fwgCheck({date:'2027-01-22',gross:5000,eligible:5000,erBase:0},y(),{...P,tax_year:2027}).fed]))")
    r = _run(js % json.dumps(P))
    # single standard (line 1g 8,600 folded in): 120,000 is over 68,625 -> (5,987 + 51,375 x 22%) / 24 as well
    assert r == [500.0, 720.4, 720.4, 500.0]
    for t in ("married", "married_checkbox", "single", "single_checkbox"):
        assert '%s: [[0, 0, 0], [' % t in SRC[SRC.index("const FWG_TAB_2027"):SRC.index("const FWG_LIMITS")]


# ------------------------------------------------------------------------------------------------ the card
SICK_JS = """async (h) => { const c = document.createElement('flight-watcher-schedule-card');
  c.setConfig({}); document.body.appendChild(c);
  c.hass = {states: h, user: {is_owner: true}, callService: async () => {}};
  await new Promise((ok) => setTimeout(ok, 50));
  const r = c.shadowRoot, out = {chk: {}, thrs: {}, tags: []};
  r.querySelectorAll('.tchk .ti').forEach((x) => { const k = x.querySelector('.k'), v = x.querySelector('[title]');
    if (k && v) out.chk[k.textContent] = v.title; });
  r.querySelectorAll('.thrs .ti').forEach((x) => { const k = x.querySelector('.k'), v = x.querySelector('[title]');
    if (k) out.thrs[k.textContent] = {txt: x.textContent, tip: v ? v.title : ''}; });
  r.querySelectorAll('tr[data-d] .tag.sk').forEach((t) => { const tr = t.closest('tr');
    out.tags.push({d: tr.dataset.d, tag: t.textContent, cls: t.className, tip: t.title,
                   pay: (tr.querySelector('.tot1') || {}).textContent, net: tr.querySelector('.tot1').nextElementSibling.textContent}); });
  const vr = r.querySelector('tr[data-d="2026-11-10"]');
  out.vac = vr ? {pay: vr.querySelector('.tot1').textContent, net: vr.querySelector('.tot1').nextElementSibling.textContent,
                  tip: (vr.querySelector('.tot1 .pay') || {}).title} : null;
  const tp = [...r.querySelectorAll('.tpay .ti')].find((x) => x.textContent.includes('Pay-Gross'));
  out.gross = tp ? tp.textContent : '';
  out.text = r.textContent; c.remove(); return out; }"""


def _sick_states(role="admin", leave=None):
    s = _read()
    days = [[f"2026-11-{d:02d}", "", ""] for d in range(1, 31)]
    days[2], days[3], days[9] = ["2026-11-03", "SICK", ""], ["2026-11-04", "SICK", ""], ["2026-11-10", "VAC", ""]
    items = [{"trip": "SICK", "start": "2026-11-03", "end": "2026-11-04", "lay": ""},
             {"trip": "VAC", "start": "2026-11-10", "end": "2026-11-10", "lay": ""}]
    s["sensor.flight_watcher_schedule"]["attributes"]["months"]["2026-11"] = {
        "items": items, "days": days, "totals": {"credit": "16:00"}, "updated": "Nov 9, 2026"}
    old = {"ver": "11.001", "award": True, "items": [{"trip": "H9101", "start": "2026-11-03", "end": "2026-11-04"}],
           "days": [], "totals": {"credit": "12:00"}, "trips": {"H9101|2026-11-03": {"credit": "12:00"}}}
    new = {"ver": "11.002", "items": items, "days": days, "totals": {"credit": "16:00"}, "trips": {}}
    s["sensor.flight_watcher_schedule_versions"]["attributes"]["months"] = {"2026-11": {"count": 2, "versions": [old, new]}}
    s["sensor.flight_watcher_state"]["attributes"]["role"] = role
    if role == "admin":
        a = {"last_stub": "2026-11-06", "tax_year": 2026, "w4": "single", "tables": {"single": [[0, 0, 0.10]]},
             "ss_base": 184500, "addl_med_at": 200000, "cap_415c": 72000, "cap_402g": 24500, "allot": 300.0,
             "ytd": {"year": 2026, "ss_wages": 100000.0, "med_wages": 100000.0, "c415": 0, "ee401": 0}, "paid": {}}
        if leave:
            a["leave"] = leave
        s["sensor.flight_watcher_pay_model"] = {"state": "2026-11-06", "last_updated": "a", "attributes": a}
    return s


LV = {"as_of": "2026-11-06", "sick": 2.0, "banked_vac": 1.0, "vac": 2.0, "acc_sick": 0, "vac_ok": "2026-11-05"}


def test_the_card_shows_each_sick_blocks_trip_and_where_its_pay_comes_from():
    got = _render([("ledger", SICK_JS, _sick_states(leave=LV)), ("none", SICK_JS, _sick_states()),
                   ("noapp", SICK_JS, _sick_states(leave=dict(LV, vac_ok=""))),
                   ("pilot", SICK_JS, _sick_states(role="pilot"))])
    g = got["ledger"]
    # October's 7.50 accrual posts Dec 7 (the advice is Nov 6): bank 9.50 on Dec 22 pays 9:30, vacation 2:30
    assert [(t["d"], t["tag"]) for t in g["tags"]] == [("2026-11-03", "sick+vac")] and "vac2" in g["tags"][0]["cls"]
    tip = g["tags"][0]["tip"]
    assert "replaces H9101 Nov 3 (12:00, version 11.001)" in tip and "PWA 12.B.6.a" in tip and "12.C.4.b" in tip
    assert "sick bank 9:30 (9.50 h to 0.00 h), vacation 2:30 (the Chief Pilot's approval of Nov 5, 2026)" in tip
    assert "on the Dec 22, 2026 advice" in tip and "If no accrual posts before then: sick bank 2:00, vacation 10:00." in tip
    sk = g["thrs"]["Sick"]
    assert "12:00" in sk["txt"] and "bank 9:30 + vac 2:30" in sk["txt"]
    assert "Sick bank on the Nov 6, 2026 advice 2.00 h; +7.50 h October accrual expected Dec 7, 2026 (PWA 12.A.1.a)." in sk["tip"]
    assert "FLICA's Other credit 12:00 matches" in sk["tip"] and "Feb 22, 2027 (PWA 6.D.1)" in sk["tip"]
    assert ("The bank is out: December's sick (the Jan 22, 2027 advice) is paid from vacation (the Chief Pilot's approval"
            " of Nov 5, 2026), until a month's accrual (PWA 12.A.1) refills it.") in sk["tip"]
    assert ("November sick 12:00 at the original trips' credit is paid on this true-up (PWA 12.B.6.a): sick bank 9:30"
            " (9.50 h to 0.00 h), vacation 2:30") in g["chk"]["Dec 22"]
    assert "sick" not in g["chk"]["Dec 7"].lower()
    # display only: Pay-Gross is the same with or without the ledger (Other already prices the 12:00)
    n = got["none"]
    assert g["gross"] and g["gross"] == n["gross"] and g["thrs"]["Other"]["txt"] == n["thrs"]["Other"]["txt"]
    assert g["tags"][0]["pay"] == n["tags"][0]["pay"] and g["tags"][0]["pay"].startswith("$")
    # Ryan, Dec 15: a day paid without flying keeps its Pay-Gross and Pay-Net in the row (a sick block's first day the
    # trip's credit pay, a VAC day its 4:00), on every card; the totals are unchanged (they already held them)
    money = lambda v: float(v.replace("$", "").replace(",", ""))  # noqa: E731
    for c in got.values():
        assert c["tags"][0]["net"].startswith("$") and 0 < money(c["tags"][0]["net"]) < money(c["tags"][0]["pay"])
        assert c["vac"]["pay"].startswith("$") and 0 < money(c["vac"]["net"]) < money(c["vac"]["pay"])
        assert abs(money(c["vac"]["pay"]) * 3 - money(c["tags"][0]["pay"])) <= 2  # 4:00 vs the trip's 12:00
        assert "Vacation 4:00 x" in c["vac"]["tip"] and "PWA 6.J.1.c" in c["vac"]["tip"]
    assert n["tags"][0]["tag"] == "sick" and "orig. credit" in n["thrs"]["Sick"]["txt"]
    assert "Sick bank not on file (pay model leave)" in n["thrs"]["Sick"]["tip"] and "sick" not in n["chk"]["Dec 22"].lower()
    # no vacation approval: the rest is shown as not covered
    a = got["noapp"]
    assert a["tags"][0]["tag"] == "bank out" and " out" in a["tags"][0]["cls"]
    assert "2:30 past the bank with no vacation approval on file" in a["chk"]["Dec 22"]
    # a pilot's card: the trip and its credit, no bank (the pay model is the admin's)
    p = got["pilot"]
    assert p["tags"][0]["tag"] == "sick" and "orig. credit" in p["thrs"]["Sick"]["txt"]
    assert "Sick bank" not in p["text"] and "Sick bank not on file" not in p["thrs"]["Sick"]["tip"]


def test_source_marks_the_ledger_display_only():
    assert "Inside Other: never counted twice in Credit, Pay-Gross or the checks." in SRC
    a = SRC.index("const skTot = (() => {")
    assert "sum.gross" not in SRC[a:SRC.index("})();", a)]
    assert "...(skTip[di] || []).map(" in SRC
    assert chr(0x2014) not in SRC[SRC.index("const FWS_ACC = "):SRC.index("const fwpMd5 = ")]


def _sick_ok_tip(got):
    return got["acc"]["tags"][0]["tip"]


def test_the_card_never_shows_a_bank_split_it_cannot_know():
    # 1.8.6 review: the replaced trip's version not on file (the versions file not loaded yet, or pruned): the block's
    # credit is unknown, so no "Paid from", no bank figures and no "Next"; the tag stays "sick"
    unk = _sick_states(leave=LV)
    unk["sensor.flight_watcher_schedule_versions"]["attributes"]["months"]["2026-11"]["versions"] = []
    # no FLICA month credit: Other is not counted, and neither tooltip says the sick is inside it
    nofc = _sick_states(leave=LV)
    nofc["sensor.flight_watcher_schedule"]["attributes"]["months"]["2026-11"]["totals"] = {}
    # a bank left over and an accrual posting before the next true-up: "Next" counts it
    acc = _sick_states(leave=dict(LV, sick=20.0, acc_sick=5.65))
    # a day SICK from the month's first version on, merged with a known trip's days: the row names that day
    lost = _sick_states(leave=LV)
    vv = lost["sensor.flight_watcher_schedule_versions"]["attributes"]["months"]["2026-11"]["versions"]
    vv[0]["items"].append({"trip": "SICK", "start": "2026-11-05", "end": "2026-11-05"})
    mo = lost["sensor.flight_watcher_schedule"]["attributes"]["months"]["2026-11"]
    mo["items"][0]["end"] = "2026-11-05"; mo["days"][4] = ["2026-11-05", "SICK", ""]
    vv[1]["items"] = mo["items"]
    payp = _sick_states(leave=LV)
    pm = payp["sensor.flight_watcher_schedule"]["attributes"]["months"]["2026-11"]
    pm["items"].append({"trip": "PAYP", "start": "2026-11-20", "end": "2026-11-20", "lay": ""})
    pm["days"][19] = ["2026-11-20", "PAYP", ""]; pm["totals"] = {"credit": "90:00"}
    def with_payp(st, credit):
        m = st["sensor.flight_watcher_schedule"]["attributes"]["months"]["2026-11"]
        m["items"].append({"trip": "PAYP", "start": "2026-11-20", "end": "2026-11-20", "lay": ""})
        m["days"][19] = ["2026-11-20", "PAYP", ""]; m["totals"] = {"credit": credit}
        return st
    def vac_month(st, credit, payp=False):  # VAC Nov 10-30 (84:00, Pay-Gross over the 75:00 MMG)
        m = st["sensor.flight_watcher_schedule"]["attributes"]["months"]["2026-11"]
        m["items"] = [x for x in m["items"] if x["trip"] != "VAC"] + [{"trip": "VAC", "start": "2026-11-10", "end": "2026-11-30", "lay": ""}]
        for d in range(10, 31):
            m["days"][d - 1] = [f"2026-11-{d:02d}", "VAC", ""]
        if payp:
            m["items"].append({"trip": "PAYP", "start": "2026-11-01", "end": "2026-11-01", "lay": ""}); m["days"][0] = ["2026-11-01", "PAYP", ""]
        m["totals"] = {"credit": credit}
        return st
    paid = vac_month(_sick_states(leave=LV), "84:00")
    paid["sensor.flight_watcher_pay_model"]["attributes"].update(last_stub="2026-12-22", paid={"2026-12-07": 5000.0, "2026-12-22": 6000.0})
    got = _render([("unk", SICK_JS, unk), ("nofc", SICK_JS, nofc), ("acc", SICK_JS, acc), ("lost", SICK_JS, lost), ("payp", SICK_JS, payp),
                   ("noroom", SICK_JS, vac_month(_sick_states(leave=LV), "84:00")),
                   ("part", SICK_JS, vac_month(_sick_states(leave=LV), "90:00", payp=True)),
                   ("paid", SICK_JS, paid),
                   ("pilotp", SICK_JS, with_payp(_sick_states(role="pilot"), "90:00"))])
    lt = got["lost"]["tags"][0]["tip"]
    assert "replaces H9101 Nov 3 (12:00, version 11.001) and Nov 5 (what it replaced is not on file)." in lt
    assert "Not every day's trip is on file, so the block's credit is not shown." in lt and "?" in got["lost"]["thrs"]["Sick"]["txt"]
    nf = got["nofc"]
    # (under the 75:00 MMG either way: the estimate is not short of it)
    assert ("Other is not counted this bid period, so this sick credit is not in Credit or Pay-Gross; the true-up estimate is"
            " not short of the known sick credit (FLICA's month credit the card does not price holds it, or the 75:00 MMG"
            " pays more).") in nf["tags"][0]["tip"]
    assert "Inside Other" not in nf["thrs"]["Sick"]["tip"] and "totals count it once" not in nf["tags"][0]["tip"]
    assert "\u0001" not in nf["text"] and "SKO" not in got["unk"]["tags"][0]["tip"]
    assert "FLICA's month credit holds it; the totals count it once (Other)." in _sick_ok_tip(got)
    assert "leaves out" not in nf["chk"]["Dec 22"] and "75:00 MMG" in nf["chk"]["Dec 22"]
    # Other not counted (a PAYP whose credit is unknown) but FLICA's month credit on file: the true-up prices the sick
    # credit from it (FLICA credit the card does not price), so the check never says it is left out
    pp = got["payp"]
    assert "leaves out" not in pp["chk"]["Dec 22"] and "FLICA credit the card does not price" in pp["chk"]["Dec 22"]
    assert "November sick 12:00 at the original trips' credit is paid on this true-up" in pp["chk"]["Dec 22"]
    assert "the true-up estimate is not short of the known sick credit" in pp["tags"][0]["tip"]
    # rounds 5-6: only what the estimate really leaves out, above the 75:00 MMG (VAC Nov 10-30, 84:00). FLICA's month
    # credit with no room above what the card counts: all 12:00; a PAYP of unknown credit and 90:00: 6:00 of it; a
    # pilot's card (no per-check model: the true-up is Pay-Gross less the advance): not in it
    nr = got["noroom"]
    assert "November sick 12:00 at the original trips' credit is paid on this true-up" in nr["chk"]["Dec 22"]
    assert "; this estimate leaves out 12:00 of it" in nr["chk"]["Dec 22"] and "MMG" not in nr["chk"]["Dec 22"]
    assert ("the true-up estimate leaves out 12:00 of the known sick credit (FLICA's month credit the card does not price is"
            " short of it).") in nr["tags"][0]["tip"]
    pt = got["part"]
    assert "; this estimate leaves out 6:00 of it" in pt["chk"]["Dec 22"]
    assert "the true-up estimate leaves out 6:00 of the known sick credit" in pt["tags"][0]["tip"]
    # round 7: a true-up already on a pay stub has no estimate to be short; the shortfall is priced at mPay's own rate
    pd = got["paid"]
    assert "its true-up (Dec 22, 2026) is on a pay stub already." in pd["tags"][0]["tip"] and "leaves out" not in pd["text"]
    assert "skR = noYear ? NaN : rateFor(lyr, `${key}-15`)" in SRC and "R = rateFor(lyr, `${k}-15`)" in SRC
    pl = got["pilotp"]
    assert "this sick credit is not in Credit, Pay-Gross or the true-up estimate." in pl["tags"][0]["tip"] and "prices it" not in pl["text"]
    assert "not in this estimate" not in got["acc"]["chk"]["Dec 22"]
    a = got["acc"]["thrs"]["Sick"]["tip"]
    assert ("Next: December's sick (the Jan 22, 2027 advice) has 21:09 in the bank (with November's 5.65 h accrual),"
            " then vacation (the Chief Pilot's approval of Nov 5, 2026).") in a
    u = got["unk"]
    assert [(t["d"], t["tag"]) for t in u["tags"]] == [("2026-11-03", "sick")] and "vac2" not in u["tags"][0]["cls"]
    tip = u["tags"][0]["tip"]
    assert "Paid from: not shown" in tip and "sick bank" not in tip and "Paid from: ," not in tip
    sk = u["thrs"]["Sick"]
    assert "orig. credit" in sk["txt"] and "?" in sk["txt"] and "0:00" not in sk["txt"] and "Next:" not in sk["tip"]
    assert "Where it is paid from is not shown" in sk["tip"]
    assert "the sick bank and vacation split is not shown" in u["chk"]["Dec 22"]


def test_the_check_tax_note_follows_the_engines_own_rule():
    # 1.8.6 review: fwgCheck uses the pay model's own tables for every year when it has no tax_year, and a later
    # year's limits (with its Pub 15-T tables when on file) when it has one; the check tooltip says the same
    a = SRC.index("const tyM = ")
    b = SRC.index("are loaded`;", a) + len("are loaded`;")
    js = ("const out = []; for (const PM of %s) { %s out.push([taxN(2026), taxN(2027), taxN(2028)]); }"
          " console.log(JSON.stringify(out))") % (json.dumps([{"last_stub": "2026-12-22"},
                                                             {"last_stub": "2026-12-22", "tax_year": 2026},
                                                             {"last_stub": "2027-01-07", "tax_year": 2027}]), SRC[a:b])
    r = _run(js)
    assert r[0] == ["", "; the pay model's own tax tables and limits (it has no tax year)",
                    "; the pay model's own tax tables and limits (it has no tax year)"]
    assert r[1][0] == "" and r[1][1] == "; 2027 federal tables (IRS Pub 15-T 2027) and limits"
    assert r[1][2] == "; 2026 tax tables and limits until 2028's are loaded"
    assert r[2][1] == ""


def test_sick_pins_keep_a_clearing_code_and_each_turn_to_sick():
    import versions as VER
    it = lambda t, a, b: {"trip": t, "start": a, "end": b}  # noqa: E731
    vs = [{"items": [it("X1001", "2027-05-03", "2027-05-04")]},           # 0: the trip
          {"items": []},                                                  # 1: empty (keeps it)
          {"items": [it("RES", "2027-05-03", "2027-05-04")]},             # 2: a code clears it
          {"items": []},
          {"items": [it("SICK", "2027-05-03", "2027-05-04")]},            # 4: SICK after the code
          {"items": [it("SICK", "2027-05-03", "2027-05-04")]},            # 5: still SICK (no pin)
          {"items": [it("X2002", "2027-05-03", "2027-05-03")]},           # 6: a new trip on one day
          {"items": [it("SICK", "2027-05-03", "2027-05-03")]},            # 7: SICK again
          {"items": [it("SICK", "2027-05-09", "2027-05-09")]}]            # 8: SICK on a day nothing was on
    assert VER.sick_pins(vs) == {2, 4, 6, 7}


def test_sick_pins_keep_what_a_day_not_sick_yet_needs(tmp_path):
    # 1.8.6 review round 4: the live month can show SICK before a version stores it (the card walks it as the newest
    # version). X1001 May 3-4, then RES, then those days empty for 38 versions while another trip's credit changes: the
    # RES version stays published, so the card finds the day unknown as on every version
    import versions as VER
    from store import Store
    it = lambda t, a, b: {"trip": t, "start": a, "end": b}  # noqa: E731
    vs = [{"ver": "5.001", "items": [it("X1001", "2027-05-03", "2027-05-04"), it("X9009", "2027-05-20", "2027-05-21")],
           "trips": {"X1001|2027-05-03": {"credit": "14:00"}, "X9009|2027-05-20": {"credit": "10:00"}}},
          {"ver": "5.002", "items": [it("RES", "2027-05-03", "2027-05-04"), it("X9009", "2027-05-20", "2027-05-21")],
           "trips": {"X9009|2027-05-20": {"credit": "10:01"}}}]
    vs += [{"ver": f"5.{i:03d}", "items": [it("X9009", "2027-05-20", "2027-05-21")],
            "trips": {"X9009|2027-05-20": {"credit": f"10:{i % 60:02d}"}}} for i in range(3, 41)]
    for n, v in enumerate(vs):
        v.update(n=n + 1, fp=str(n))
    assert VER.sick_pins(vs) == {1, 39}
    db = Store(str(tmp_path / "v.db"))
    db.put("sched_versions:2027-05", vs)
    pub = VER.published(db, {"2027-05": {}})["2027-05"]["versions"]
    assert [v["ver"] for v in pub][:3] == ["5.001", "5.002", "5.017"]
    live = {"items": [it("SICK", "2027-05-03", "2027-05-04"), it("X9009", "2027-05-20", "2027-05-21"), it("X7007", "2027-05-25", "2027-05-26")]}
    r = _js("const P=%s, F=%s, L=%s; const one=(V) => { const b=fwSickBlocks(L, V, () => true)[0]; return [b.h, b.lost]; };"
            " console.log(JSON.stringify([one(P), one(F)]))" % (json.dumps(pub), json.dumps(vs), json.dumps(live)))
    assert r[0] == r[1] == [None, ["2027-05-03", "2027-05-04"]]
