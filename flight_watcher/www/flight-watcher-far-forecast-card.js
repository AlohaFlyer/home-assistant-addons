// Flight Watcher FAR 117 forecast card (1.8.11, Ryan, Dec 26 2026: "This forecast needs to be incorporated into the FW
// page ... forecast into February to help us do the February NAVBLUE bidding", plus "30 in 7 rest"). Built by Hark.
// 1.8.12: renamed from far117 (cards.CARD_RE takes letters only, so 1.8.11 never deployed it) and reads the Watcher's
// own entity sensor.flight_watcher_far_forecast (topics <prefix>/far_forecast/state and /attributes, retained; Hark
// publishes the data daily for every pilot), so a second pilot's copy and his portal show his own forecast.
// One row per day
// with the rolling 14 CFR 117 values at the end of that day HST:
//   ft28 / ft28_room     117.23(b)(1) flight time in the last 672 h, limit 100:00
//   fdp7 / fdp7_room     117.23(c)(1) FDP in the last 168 h, limit 60:00
//   fdp28 / fdp28_room   117.23(c)(2) FDP in the last 672 h, limit 190:00
//   rest168_max, rest30_ok  117.25(b) 30 consecutive hours free from duty in any 168 h
//   syd_fit              true/false: would the pilot's typical trip (attributes.fit_label, e.g. "SYD 4-day") starting
//                        that day stay legal on every limit without touching another trip
// Layout (Tribal Council, Dec 26 2026): summary strip of the selected day with bars (not dials) naming the tightest
// limit, then a calendar heatmap colored by flight-time room (green > 42 h, amber 21 to 42 h = one SYD turn, red < 21 h),
// a duty badge and a SYD-fit chip on each open day; tap a day for its four numbers. Information only.
// Usage: type: custom:flight-watcher-far-forecast-card   (optional: entity: sensor.hark_far117_forecast)
const F117_ENTITY = "sensor.flight_watcher_far_forecast";  // a second pilot's copy reads his own (cards.pilot_copy)
const F117_LIM = { ft28: 6000, fdp7: 3600, fdp28: 11400, rest: 1800 };

function f117Min(s) {
  if (s === null || s === undefined) return null;
  const m = String(s).match(/^(-?\d+):(\d{2})$/);
  return m ? parseInt(m[1], 10) * 60 + parseInt(m[2], 10) * (m[1].startsWith("-") ? -1 : 1) : null;
}
function f117Hm(m) {
  if (m === null || m === undefined || isNaN(m)) return "?";
  const neg = m < 0; m = Math.abs(Math.round(m));
  return (neg ? "-" : "") + Math.floor(m / 60) + ":" + String(m % 60).padStart(2, "0");
}
function f117Esc(s) {
  return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
// heat level from flight-time room in minutes
function f117Level(room) {
  if (room === null) return "na";
  if (room < 21 * 60) return "red";
  if (room <= 42 * 60) return "amber";
  return "green";
}
function f117TodayHst() {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: "Pacific/Honolulu", year: "numeric", month: "2-digit", day: "2-digit" })
      .format(new Date());
  } catch (e) { return new Date().toISOString().slice(0, 10); }
}
const F117_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const F117_MONTH = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
  "November", "December"];

class FlightWatcherFar117Card extends HTMLElement {
  setConfig(c) { this.c = c || {}; this._sel = null; this._sig = null; }
  set hass(h) {
    this._hass = h;
    const st = h && h.states ? h.states[this.c.entity || F117_ENTITY] : null;
    const sig = st ? st.last_updated + "|" + this._sel : "none|" + this._sel;
    if (sig === this._sig) return;
    this._sig = sig;
    this._render(st);
  }
  _render(st) {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const root = this.shadowRoot;
    const days = st && st.attributes && Array.isArray(st.attributes.days) ? st.attributes.days : [];
    if (!days.length) {
      root.innerHTML = `${this._css()}<ha-card><div class="pad"><div class="title">FAR 117 forecast</div>
        <div class="muted">No forecast yet (${f117Esc(this.c.entity || F117_ENTITY)} is ${st ? "empty" : "not found"}).
        Hark refreshes it every morning.</div></div></ha-card>`;
      return;
    }
    const byDate = {};
    days.forEach((d) => { byDate[d.date] = d; });
    const today = f117TodayHst();
    let sel = this._sel && byDate[this._sel] ? this._sel : (byDate[today] ? today : days[0].date);
    const a = st.attributes;
    this._fit = a.fit_label || "";
    const gen = a.generated ? String(a.generated).replace("T", " ").slice(0, 16) + " HST" : "";
    root.innerHTML = `${this._css()}<ha-card><div class="pad">
      <div class="head"><div class="title">FAR 117 forecast</div>
        <div class="muted small">${a.sick_through ? "Sick/VAC through " + f117Esc(this._fmtDate(a.sick_through, true)) + " \u00b7 " : ""}${f117Esc(gen)}</div></div>
      ${this._summary(byDate[sel])}
      ${this._legend()}
      ${this._calendar(days, byDate, sel, today)}
      ${a.note ? `<div class="muted small note">${f117Esc(a.note)} A chip tests one ${f117Esc(this._fit || "typical trip")} starting that day.</div>` : ""}
    </div></ha-card>`;
    root.querySelectorAll("[data-date]").forEach((el) => {
      const go = () => { this._sel = el.getAttribute("data-date"); this._sig = null; this._render(st); };
      el.addEventListener("click", go);
      el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
  }
  _fmtDate(iso, short) {
    const [y, m, d] = iso.split("-").map((x) => parseInt(x, 10));
    const dow = new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-US", { weekday: "short", timeZone: "UTC" });
    return short ? `${F117_MON[m - 1]} ${d}` : `${dow} ${F117_MON[m - 1]} ${d}, ${y}`;
  }
  _bar(label, used, room, lim, rule) {
    const u = f117Min(used), r = f117Min(room);
    const pct = u === null ? 0 : Math.max(0, Math.min(100, (u / lim) * 100));
    const lvl = r === null ? "na" : r <= 0 ? "red" : pct > 85 ? "red" : pct > 70 ? "amber" : "green";
    return `<div class="tile"><div class="tl"><span>${label}</span><span class="muted small">${rule}</span></div>
      <div class="big ${lvl}t">${f117Hm(r)} <span class="small muted">left</span></div>
      <div class="bar"><div class="fill ${lvl}" style="width:${pct.toFixed(1)}%"></div></div>
      <div class="muted small">${f117Hm(u)} of ${f117Hm(lim)}</div></div>`;
  }
  _summary(d) {
    if (!d) return "";
    const rest = f117Min(d.rest168_max);
    const rooms = [["flight time 100 h in 672 h", f117Min(d.ft28_room) / F117_LIM.ft28],
      ["FDP 60 h in 168 h", f117Min(d.fdp7_room) / F117_LIM.fdp7],
      ["FDP 190 h in 672 h", f117Min(d.fdp28_room) / F117_LIM.fdp28]];
    rooms.sort((x, y) => x[1] - y[1]);
    const fl = f117Esc(this._fit || "Typical trip");
    const fit = d.syd_fit === true ? `<span class="chip ok">${fl} fits</span>`
      : d.syd_fit === false ? `<span class="chip no">${fl}: no room</span>` : "";
    return `<div class="sel"><div class="selhead"><b>${f117Esc(this._fmtDate(d.date))}</b>
        ${d.duty ? `<span class="badge">${f117Esc(d.duty)}</span>` : d.code ? `<span class="badge">${f117Esc(d.code)}</span>` : ""} ${fit}</div>
      <div class="muted small">Tightest: ${rooms[0][0]} \u00b7 end of day HST</div></div>
      <div class="tiles">
        ${this._bar("Flight time", d.ft28, d.ft28_room, F117_LIM.ft28, "100/672 h")}
        ${this._bar("FDP 7d", d.fdp7, d.fdp7_room, F117_LIM.fdp7, "60/168 h")}
        ${this._bar("FDP 28d", d.fdp28, d.fdp28_room, F117_LIM.fdp28, "190/672 h")}
        <div class="tile"><div class="tl"><span>Rest</span><span class="muted small">30 in 168 h</span></div>
          <div class="big ${d.rest30_ok ? "green" : "red"}t">${d.rest30_ok ? "\u2713 Met" : "\u2717 Short"}</div>
          <div class="muted small">Longest free ${f117Hm(rest)}</div></div>
      </div>`;
  }
  _legend() {
    return `<div class="legend small"><span><i class="sw green"></i>&gt; 42 h room</span>
      <span><i class="sw amber"></i>21 to 42 h</span><span><i class="sw red"></i>&lt; 21 h</span>
      <span class="chip ok mini">\u2713</span> ${f117Esc(this._fit || "typical trip")} fits <span class="chip no mini">\u2717</span> no room</div>`;
  }
  _calendar(days, byDate, sel, today) {
    // one block per month, weeks Monday to Sunday like FLICA
    const months = [];
    days.forEach((d) => { const k = d.date.slice(0, 7); if (!months.includes(k)) months.push(k); });
    const hdr = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((x) => `<div class="dow">${x}</div>`).join("");
    return months.map((k) => {
      const [y, m] = k.split("-").map((x) => parseInt(x, 10));
      const first = new Date(Date.UTC(y, m - 1, 1));
      const nd = new Date(Date.UTC(y, m, 0)).getUTCDate();
      const lead = (first.getUTCDay() + 6) % 7;
      let cells = "";
      for (let i = 0; i < lead; i++) cells += `<div class="cell blank"></div>`;
      // skip whole weeks before the first forecast day (sick/VAC days have no row)
      let startDay = 1;
      const firstRow = days.find((d) => d.date.startsWith(k));
      if (firstRow) {
        const fd = parseInt(firstRow.date.slice(8), 10);
        const weeksBefore = Math.floor((lead + fd - 1) / 7);
        if (weeksBefore > 0) { cells = ""; startDay = weeksBefore * 7 - lead + 1; }
      }
      for (let dd = startDay; dd <= nd; dd++) {
        const iso = `${k}-${String(dd).padStart(2, "0")}`;
        const d = byDate[iso];
        if (!d) { cells += `<div class="cell out"><div class="dn">${dd}</div></div>`; continue; }
        const room = f117Min(d.ft28_room);
        const lvl = f117Level(room);
        const warn = !d.rest30_ok || f117Min(d.fdp7_room) < 0 || f117Min(d.fdp28_room) < 0 || room < 0;
        const chip = d.syd_fit === true ? `<span class="chip ok mini">\u2713</span>`
          : d.syd_fit === false ? `<span class="chip no mini">\u2717</span>` : "";
        cells += `<div class="cell ${lvl}${iso === sel ? " sel" : ""}${iso === today ? " today" : ""}" data-date="${iso}"
            tabindex="0" role="button" aria-label="${f117Esc(this._fmtDate(iso))}: ${f117Hm(room)} flight time room">
          <div class="dn">${dd}${warn ? " \u26a0" : ""}</div>
          ${d.duty ? `<div class="duty">${f117Esc(String(d.duty).split(",")[0])}</div>`
            : d.trip ? `<div class="duty lay">${f117Esc(d.dest || "trip")}</div>`
            : d.code ? `<div class="duty lay">${f117Esc(d.code)}</div>` : `<div class="duty">${chip}</div>`}
          <div class="room">${f117Hm(room)}</div></div>`;
      }
      return `<div class="mon">${F117_MONTH[m - 1]} ${y}</div><div class="grid">${hdr}${cells}</div>`;
    }).join("");
  }
  _css() {
    return `<style>
      .pad{padding:12px 14px 14px}
      .head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:4px 12px;margin-bottom:8px}
      .title{font-size:1.15em;font-weight:600}
      .muted{color:var(--secondary-text-color)}
      .small{font-size:.82em}
      .sel{margin:2px 0 8px}
      .selhead{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
      .badge{background:var(--primary-color);color:var(--text-primary-color,#fff);border-radius:6px;padding:1px 6px;font-size:.82em;font-weight:600}
      .chip{border-radius:10px;padding:1px 8px;font-size:.8em;font-weight:600;white-space:nowrap}
      .chip.ok{background:rgba(67,160,71,.25);color:#43a047}
      .chip.no{background:rgba(229,57,53,.25);color:#e53935}
      .chip.mini{padding:0 5px;font-size:.72em}
      .tiles{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-bottom:10px}
      @media(min-width:700px){.tiles{grid-template-columns:repeat(4,minmax(0,1fr))}}
      .tile{border:1px solid var(--divider-color);border-radius:10px;padding:8px}
      .tl{display:flex;justify-content:space-between;gap:4px;font-weight:600;font-size:.88em}
      .big{font-size:1.35em;font-weight:700;margin:2px 0}
      .greent{color:#2e7d32}.ambert{color:#b26a00}.redt{color:#c62828}.nat{color:var(--secondary-text-color)}
      .bar{height:6px;border-radius:3px;background:var(--divider-color);overflow:hidden;margin:2px 0 3px}
      .fill{height:100%}
      .fill.green,.sw.green{background:#43a047}.fill.amber,.sw.amber{background:#f9a825}.fill.red,.sw.red{background:#e53935}
      .legend{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:center;margin:4px 0 6px;color:var(--secondary-text-color)}
      .sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:middle}
      .mon{font-weight:600;margin:10px 0 4px}
      .grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:3px}
      .dow{text-align:center;font-size:.72em;color:var(--secondary-text-color)}
      .cell{border-radius:7px;min-height:52px;padding:3px 2px;text-align:center;cursor:pointer;border:2px solid transparent;
        display:flex;flex-direction:column;justify-content:space-between;color:var(--primary-text-color)}
      .cell.blank{cursor:default}
      .cell.out{cursor:default;opacity:.35}
      .cell.green{background:rgba(67,160,71,.20)}.cell.amber{background:rgba(249,168,37,.28)}.cell.red{background:rgba(229,57,53,.26)}
      .cell.sel{border-color:var(--primary-color)}
      .cell.today .dn{text-decoration:underline}
      .dn{font-size:.78em;font-weight:600}
      .duty{font-size:.68em;font-weight:700;min-height:1.1em;overflow:hidden;white-space:nowrap}
      .duty.lay{font-weight:500;color:var(--secondary-text-color)}
      .room{font-size:.74em;font-variant-numeric:tabular-nums}
      .note{margin-top:8px}
    </style>`;
  }
  getCardSize() { return 12; }
  getGridOptions() { return { columns: "full" }; }
}
customElements.define("flight-watcher-far-forecast-card", FlightWatcherFar117Card);
window.customCards = window.customCards || [];
window.customCards.push({ type: "flight-watcher-far-forecast-card", name: "Flight Watcher FAR 117 forecast",
  description: "Rolling FAR 117 flight time, FDP and 30 in 7 rest by day, with a typical-trip fit for bidding" });
