"""1.8.7 (Ryan, Dec 16, 2026): the sick bank left after each sick trip, on that trip's line.

"When you mark something down as paid with sick bank, can you also do the math and show how much is remaining after
that trip and mark it on that line in an easy to understand way." The 1.8.6 ledger (fwSickLedger) already debits the
blocks in date order; fwSickLeft turns a block's row into the line's words. Synthetic data only."""
import json
import shutil
import subprocess

import pytest

from test_paychecks_card import SRC
from test_release_a_schedule_card import _render
from test_fw186_sick_ledger import SICK_JS, LV, _sick_src, _sick_states


def _left_src():
    a = SRC.index("const fwSickLeft = ")
    return _sick_src() + "\n" + SRC[a:SRC.index("\n};\n", a) + 4] + """
const hm = (h) => { const mm = Math.round(h * 60); return `${Math.floor(mm / 60)}:${String(mm % 60).padStart(2, "0")}`; };
const dh = (v) => `${(Math.round(v * 100) / 100).toFixed(2)} h`, pdl = (x) => x;
"""


def _js(js):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    out = subprocess.run(["node", "-e", _left_src() + js], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


# a bank of 40.00 h on the Mar 6 advice, four sick trips in March 2027 (debited on the Apr 22 true-up); February's
# 7.50 h accrual (no sick call) posts Apr 7, before the debit
LEAVE = {"as_of": "2027-03-06", "sick": 40.0, "acc_sick": 0, "vac_ok": ""}
BLOCKS = [("a", 15.0), ("b", 15.0), ("c", 12.5), ("d", 10.0)]


def _rows(leave):
    js = ("const lv=%s, B=%s; const ms=[{key:'2027-02',sick:false,blocks:[]},{key:'2027-03',sick:true,"
          "blocks:B.map(([id,h])=>({id,h}))}];"
          "const L=fwSickLedger(lv,ms,true), W=fwSickLedger(lv,ms,false);"
          "console.log(JSON.stringify(B.map(([id])=>fwSickLeft(L.rows[id],W.rows[id],hm,dh,pdl,'the approval'))))")
    return _js(js % (json.dumps(leave), json.dumps(BLOCKS)))


def test_each_line_shows_the_bank_left_after_that_trip_in_date_order():
    r = _rows(LEAVE)
    # 47.50 (40.00 + 7.50) -> 32.50 -> 17.50 -> 5.00 -> empty, 5:00 short (no vacation approval on file)
    assert [x["txt"] for x in r] == ["32:30 left", "17:30 left", "5:00 left", "bank empty, 5:00 short"]
    assert [x["cls"] for x in r] == ["", "", "", " out"]
    assert "47.50 h before, 32.50 h left (32:30), on the 2027-04-22 advice" in r[0]["tip"] and "PWA 12.B.1" in r[0]["tip"]
    # the accrual is counted, and the tooltip says what is left if it never posts
    assert "if none posts: 25.00 h left." in r[0]["tip"] and "PWA 12.A.1" in r[0]["tip"]
    assert "5:00 of this trip's credit is past the bank with no vacation approval on file." in r[3]["tip"]


def test_with_vacation_approved_the_line_says_what_vacation_pays():
    r = _rows(dict(LEAVE, vac_ok="2027-03-01"))
    assert r[3]["txt"] == "bank empty, 5:00 from vacation" and r[3]["cls"] == " vac2"
    assert "5:00 of this trip's credit is paid from vacation (the approval)." in r[3]["tip"]
    # a trip that takes the bank to exactly 0 says empty, nothing from vacation
    r2 = _js("console.log(JSON.stringify(fwSickLeft({sick:5,vac:0,none:0,before:5,after:0,debit:'2027-04-22',unk:false},"
             "null,hm,dh,pdl,'')))")
    assert r2["txt"] == "bank empty" and r2["cls"] == " vac2"


def test_nothing_shows_where_the_bank_cannot_be_known_or_nothing_comes_off():
    r = _js("console.log(JSON.stringify([fwSickLeft(null,null,hm,dh,pdl,''),"
            "fwSickLeft({sick:0,vac:0,none:0,before:9,after:9,debit:'2027-04-22',unk:true},null,hm,dh,pdl,''),"
            "fwSickLeft({sick:0,vac:0,none:0,before:9,after:9,debit:'2027-04-22',unk:false},null,hm,dh,pdl,'')]))")
    assert r == [None, None, None]


LEFT_JS = """async (h) => { const c = document.createElement('flight-watcher-schedule-card');
  c.setConfig({}); document.body.appendChild(c);
  c.hass = {states: h, user: {is_owner: true}, callService: async () => {}};
  await new Promise((ok) => setTimeout(ok, 50));
  const out = [...c.shadowRoot.querySelectorAll('tr[data-d] .skl')].map((x) => ({d: x.closest('tr').dataset.d,
    txt: x.textContent, cls: x.className, tip: x.title, after: !!(x.previousElementSibling
      && x.previousElementSibling.classList.contains('sk'))}));
  c.remove(); return out; }"""


def test_the_card_puts_the_bank_left_on_the_sick_line_for_the_admin_only():
    got = _render([("ledger", LEFT_JS, _sick_states(leave=LV)), ("noapp", LEFT_JS, _sick_states(leave=dict(LV, vac_ok=""))),
                   ("none", LEFT_JS, _sick_states()), ("pilot", LEFT_JS, _sick_states(role="pilot")),
                   ("tags", SICK_JS, _sick_states(leave=LV))])
    # 1.8.6's fixture: bank 9.50 on Dec 22 pays 9:30 of the 12:00 trip, vacation 2:30
    assert [(x["d"], x["txt"], x["after"]) for x in got["ledger"]] == [("2026-11-03", "· bank empty, 2:30 from vacation, 0:30 vac left", True)]
    assert "vac2" in got["ledger"][0]["cls"] and "9.50 h before, 0.00 h left" in got["ledger"][0]["tip"]
    assert got["noapp"][0]["txt"] == "· bank empty, 2:30 short" and " out" in got["noapp"][0]["cls"]
    assert got["none"] == [] and got["pilot"] == []  # no bank on file; a pilot never sees the admin's bank
    assert got["tags"]["tags"][0]["tag"] == "sick+vac"  # the 1.8.6 tag itself is unchanged


def test_source_keeps_the_figure_beside_the_tag_and_display_only():
    a = SRC.index("const skLo = ")
    seg = SRC[a:SRC.index("const skTag = ", a) + 400]
    assert "fwSickLeft(skr, skw, hm, dh, pdl, vacBy)" in seg and "${skLeft}" in seg and "sum." not in seg
    assert chr(0x2014) not in SRC[SRC.index("const fwSickLeft = "):SRC.index("const fwpMd5 = ")]


# ---------------------------------------------------------------- 1.8.8: the vacation counts down the same way
def test_vacation_counts_down_on_each_line_it_pays():
    # bank 47.50 by the debit; March's trips 15 + 15 + 12.5 + 10 + 9 = 61.50 h: 14:00 past the bank, from 10.00 h
    # Vacation + 6.00 h Banked Vacation = 16.00 h
    js = ("const lv=%s; const B=[['a',15],['b',15],['c',12.5],['d',10],['e',9]];"
          "const ms=[{key:'2027-02',sick:false,blocks:[]},{key:'2027-03',sick:true,blocks:B.map(([id,h])=>({id,h}))}];"
          "const L=fwSickLedger(lv,ms,true), W=fwSickLedger(lv,ms,false);"
          "console.log(JSON.stringify({o:B.map(([id])=>fwSickLeft(L.rows[id],W.rows[id],hm,dh,pdl,'the approval')),"
          "vleft:L.vleft}))")
    r = _js(js % json.dumps(dict(LEAVE, vac_ok="2027-03-01", vac=10.0, banked_vac=6.0)))
    assert [x["txt"] for x in r["o"]] == ["32:30 left", "17:30 left", "5:00 left",
                                          "bank empty, 5:00 from vacation, 11:00 vac left",
                                          "bank empty, 9:00 from vacation, 2:00 vac left"]
    assert r["vleft"] == 2.0 and r["o"][3]["cls"] == " vac2"
    assert "Vacation after this trip: 16.00 h before, 11.00 h left" in r["o"][3]["tip"]
    assert "VAC days you take and next year's vacation are not counted" in r["o"][3]["tip"]
    # more than is left: the line says how much vacation is short, in red
    r2 = _js(js % json.dumps(dict(LEAVE, vac_ok="2027-03-01", vac=3.0, banked_vac=0)))
    assert r2["o"][3]["txt"] == "bank empty, 5:00 from vacation, vacation 2:00 short" and r2["o"][3]["cls"] == " out"
    assert r2["o"][4]["txt"] == "bank empty, 9:00 from vacation, vacation 9:00 short"  # this trip's own part
    # neither vacation line on file: the 1.8.7 words, no vacation count
    r3 = _js(js % json.dumps(dict(LEAVE, vac_ok="2027-03-01")))
    assert r3["o"][4]["txt"] == "bank empty, 9:00 from vacation" and r3["vleft"] is None
