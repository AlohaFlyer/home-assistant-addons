"""SQLite store: watcher state, finds history, rule matches, per-rule live flags.

Replaces state.json (v0.1.x). Every write is one transaction, so a crash mid-write
leaves the previous state intact. The old state.json is imported once and renamed.
"""
import json
import os
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS finds (
  key TEXT PRIMARY KEY, pairing TEXT, month TEXT, row TEXT NOT NULL,
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, gone_at TEXT);
CREATE INDEX IF NOT EXISTS finds_seen ON finds(first_seen);
CREATE TABLE IF NOT EXISTS matches (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, rule_id TEXT NOT NULL, find_key TEXT,
  dry_run INTEGER, would_submit INTEGER, reason TEXT, row TEXT);
CREATE INDEX IF NOT EXISTS matches_at ON matches(at);
CREATE TABLE IF NOT EXISTS submissions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, rule_id TEXT, find_key TEXT,
  kind TEXT, result TEXT, page TEXT);
CREATE TABLE IF NOT EXISTS rule_live (rule_id TEXT PRIMARY KEY, live INTEGER NOT NULL, changed_at TEXT);
CREATE TABLE IF NOT EXISTS pickers (
  emp TEXT PRIMARY KEY, name TEXT, pos TEXT, n INTEGER NOT NULL DEFAULT 0, total_s INTEGER NOT NULL DEFAULT 0, last_at TEXT);
CREATE TABLE IF NOT EXISTS picker_log (
  key TEXT PRIMARY KEY, emp TEXT NOT NULL, at TEXT NOT NULL, secs INTEGER, approx INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS picker_log_emp ON picker_log(emp, at);
CREATE TABLE IF NOT EXISTS crew_dir (
  emp TEXT PRIMARY KEY, name TEXT NOT NULL, pos TEXT, seen_at TEXT);
CREATE TABLE IF NOT EXISTS crew_idx (
  key TEXT PRIMARY KEY, pairing TEXT NOT NULL, date TEXT NOT NULL, end_date TEXT, route TEXT, crew TEXT,
  checked_at TEXT, status TEXT, reason TEXT, tries INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS crew_idx_date ON crew_idx(date);
CREATE TABLE IF NOT EXISTS crew_emp (
  emp TEXT NOT NULL, key TEXT NOT NULL, pos TEXT, name TEXT, PRIMARY KEY(emp, key));
CREATE INDEX IF NOT EXISTS crew_emp_key ON crew_emp(key);
"""
HST = timezone(timedelta(hours=-10))
LOG_KEEP_DAYS = 731  # 0.9.4: 24 months (Ryan); 0.5.6: per-pickup log for month / year counts outlives the 90-day finds history
EMP_RE = re.compile(r"\((\d{3,7})\)\s*$")


def dwell(first, last, gone, alert=None):
    """(seconds, plus_minus) the trip sat in open time. 0.7.6 (Ryan: vet Pickup Speed): it entered the pot
    at FLICA's alert time when that is earlier than the Watcher's first sighting; it was picked up some
    time after the last check that still listed it and by the check that found it gone, so the estimate
    is the middle of that window and plus_minus is half the window. None when gone is unknown."""
    if not gone:
        return None, None
    try:
        f, g = datetime.fromisoformat(first), datetime.fromisoformat(gone)
        l = datetime.fromisoformat(last) if last else f
        entry = min(f, datetime.fromisoformat(alert)) if alert else f
    except (TypeError, ValueError):
        return None, None
    lo, hi = max(l, entry), max(g, entry)
    mid = lo + (hi - lo) / 2
    return max(0, int((mid - entry).total_seconds())), int((hi - lo).total_seconds() / 2)


REQ_CAP_SLACK_S = 600  # a request this long before the trip entered the pot was for an earlier time in the pot


def req_cap_secs(first, alert, cap_at):
    """1.7.10 (Ryan, Nov 15): the most seconds a trip can have been in open time when the pilot whose Watcher this
    is asked for it at cap_at (his request's minute, ISO) and FLICA denied him because the picker had it: the picker
    asked before him, so from the entry (dwell()'s: the first sighting or FLICA's alert, the earlier) to the end of
    that minute (+59 s: the list prints minutes). None when there is no cap, a time does not read, or the request was
    filed more than REQ_CAP_SLACK_S before the entry (another time in the pot)."""
    if not cap_at:
        return None
    try:
        f = datetime.fromisoformat(first)
        entry = min(f, datetime.fromisoformat(alert)) if alert else f
        end = datetime.fromisoformat(cap_at) + timedelta(seconds=59)
        left = (end - entry).total_seconds()
    except (TypeError, ValueError):
        return None
    return None if left < -REQ_CAP_SLACK_S else max(0, int(left))


def speed(first, last, gone, alert=None, cap_at=None):
    """(seconds, plus_minus, capped): dwell()'s estimate, or the request cap when it is lower (req_cap_secs: an upper
    bound, 'at most', so plus_minus 0 and capped True)."""
    secs, pm = dwell(first, last, gone, alert)
    cap = req_cap_secs(first, alert, cap_at) if secs is not None else None
    if cap is not None and cap < secs:
        return cap, 0, True
    return secs, pm, False


def caps_of(pk, pks=None):
    """1.7.10 review: the request caps of a pickup, {employee number: the request's minute (ISO)}: one for each
    picker FLICA named in a denial of the own request (pk['req_caps']; the first build's single req_cap_at /
    req_cap_emp is read too). With pks (pickers_of) only the caps of those pickers: a cap is its own picker's, never
    the pickup's."""
    out = {}
    if (pk or {}).get("req_cap_at") and pk.get("req_cap_emp"):
        out[str(pk["req_cap_emp"])] = pk["req_cap_at"]
    if isinstance((pk or {}).get("req_caps"), dict):
        out.update({str(e): a for e, a in pk["req_caps"].items() if isinstance(a, str) and a})
    if pks is not None:
        want = {e for _p, _n, e in pks}
        out = {e: a for e, a in out.items() if e in want}
    return out


def lay_of(row):
    """'LAX' from a find row: its layover, else its turn station (PPG), else ''."""
    lay = (row or {}).get("layover") or ""
    if lay.strip().lower() in ("", "-", "-none-", "none"):
        lay = (row or {}).get("turn") or ""
    return lay.strip().upper()


def picker_of(by):
    """('FO', 'Lane Jr, Chris', '10007') from 'FO Lane Jr, Chris (10007)'; None without a number. One name only: a
    pickup's 'by' with two ('FO A (n1); RO B (n2)') goes through by_parts (1.7.7: picker_of on the whole text gave the
    first name and the last number)."""
    m = EMP_RE.search(by or "")
    if not m:
        return None
    head = by[:m.start()].strip()
    pos, _, name = head.partition(" ")
    return pos.upper(), name.strip(), m.group(1)


def by_parts(by):
    """[(pos, name, emp)] of a pickup's 'by' ('FO Doe, Jane (10001); RO Roe, Rick (10002)'), one per name in order;
    emp '' for a name without a number."""
    out = []
    for part in str(by or "").split("; "):
        part = part.strip()
        if not part:
            continue
        who = picker_of(part)
        if who:
            out.append(who)
        else:
            pos, _, name = part.partition(" ")
            out.append((pos.upper(), name.strip(), ""))
    return out


PICKERS_V = 1  # 1.7.7: the pickers table and picker_log rebuilt once from the stored pickups (Store.rebuild_pickers)
# a pickup's in-flight fields; inflt_skip (1.7.7 review): a verdict from before 1.7.7 that was for another pilot, dropped
# (1.7.8, Ryan Nov 15 "Re-check them": looked up again once for the picker, recheck_inflt_skip); inflt_no (1.7.8): the
# verdicts of the other open-seat pickers of a both-seats pickup, by employee number ({emp: {inflt, trip, tries, leg}})
# inflt_named (1.7.9, Ryan Nov 15): when the open-seat picker is not known, the own verdict of each pilot the pickup
# names, by employee number (the same shape as inflt_no); inflt_named_q marks the ones queue_inflt_named queued (listed
# first until each is looked up) and is not a verdict, so a reset keeps it
INFLT_KEYS = ("inflt", "inflt_trip", "inflt_tries", "inflt_leg", "inflt_emp", "inflt_skip", "inflt_no", "inflt_named")
DOW = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
INFLT_MAX_TRIES = 3  # pickups_without_inflt's max_tries: a pickup with this many in-flight tries is never looked up again


def pickers_of(pk, row=None):
    """1.7.7 (Ryan, Nov 14): the open-seat picker(s) of a pickup, [(pos, name, emp)] with an employee number, in its
    'by' order. The stored list (pk['pickers'], the employee numbers the pickup check named: pot.pickup_pickers over the
    roster in the pot and the one after) when it has one, else derived from the find row's open_seats and the seat
    before each name (pot.pickup_pickers without rosters): an ambiguous one gives none, never the wrong pilot."""
    parts = by_parts((pk or {}).get("by"))
    if isinstance((pk or {}).get("pickers"), list):
        want = {str(e) for e in pk["pickers"]}
        return [p for p in parts if p[2] and p[2] in want]
    from pot import pickup_pickers
    seats = [x for x in str((row or {}).get("open_seats") or "").split(",") if x.strip()]
    return [parts[i] for i in pickup_pickers([(p, n) for p, n, _e in parts], seats) if parts[i][2]]


def inflt_first(pk, row=None):
    """1.7.8: the picker the pickup's own in-flight verdict (inflt) is for: the one it was made for (inflt_emp), else
    the first open-seat picker; '' when none. Every other open-seat picker has his own verdict in inflt_no."""
    if (pk or {}).get("inflt_emp"):
        return str(pk["inflt_emp"])
    return next((e for _p, _n, e in pickers_of(pk, row) if e), "")


def named_of(pk, row=None):
    """1.7.9 (Ryan, Nov 15): the pilots a pickup names when its open-seat picker is NOT known (pickers_of gives none
    and no verdict was made for one): [(pos, name, emp)] of its 'by', each employee number once, in order; [] when a
    picker is known. They are looked up in flight each for himself (inflt_named); none of them is made the picker."""
    if (pk or {}).get("inflt_emp") or pickers_of(pk, row):
        return []
    out, seen = [], set()
    for p in by_parts((pk or {}).get("by")):
        if p[2] and p[2] not in seen:
            seen.add(p[2])
            out.append(p)
    return out


def _slot_set(slot, inflt, trip, tries, leg):
    """One pilot's own verdict slot ({inflt, trip, tries, leg}: inflt_no, inflt_named) after a lookup: a failed try
    under INFLT_MAX_TRIES only counts."""
    if tries is not None:
        slot["tries"] = tries
    if not (inflt is None and tries is not None and tries < INFLT_MAX_TRIES):
        slot.update(inflt=inflt, trip=trip)
        if isinstance(leg, dict):
            slot["leg"] = leg
        else:
            slot.pop("leg", None)


def _slot_open(slot, max_tries=INFLT_MAX_TRIES):
    """True while a verdict slot still wants a lookup (no verdict and tries left)."""
    slot = slot if isinstance(slot, dict) else {}
    return "inflt" not in slot and int(slot.get("tries") or 0) < max_tries


def inflt_of(pk, row, emp):
    """1.7.8: the in-flight verdict (True, False or None) of one picker of a pickup."""
    emp = str(emp or "")
    if emp and emp == inflt_first(pk, row):
        return (pk or {}).get("inflt")
    slot = ((pk or {}).get("inflt_no") or {}).get(emp) or {}
    return slot.get("inflt")


def log_key(key, emp):
    """picker_log's key for one picker of one pickup (1.7.7: a pickup with both seats open has two pickers)."""
    return f"{key}|{emp}"


def log_find_key(lk, emp):
    """The find key of a picker_log row (log_key's inverse; a row keyed before 1.7.7 is the find key itself)."""
    return lk[:-len(emp) - 1] if emp and lk.endswith(f"|{emp}") else lk


def fmt_dur(sec):
    """'2m 17s', '42s', '1h 05m' for the finds table."""
    sec = int(round(sec))
    if sec >= 3600:
        return f"{sec // 3600}h {(sec % 3600) // 60:02d}m"
    if sec >= 60:
        return f"{sec // 60}m {sec % 60:02d}s"
    return f"{sec}s"


# ---- 1.7.16 (Ryan, Nov 17): "show median time to pickup by layover city and by day of week/time of day, so I know
# when to run Hunt". From the pickups the FO / RO pickers card counts (picker_log), each pickup once (review F2: a
# both-seats trip is one pot entry and one dwell, not two pickups), at its scored speed (one capped at Ryan's request
# time counts at its cap and is flagged), grouped by layover (speed_city: the first station of lay_of, the layover
# station, else the turn station), by the HST weekday and by the HST time of day the trip entered the pot (kept on
# its picker_log row, review F4). Aggregates only: no name, no employee number, no pairing.
SPEED_MIN_N = 5  # a group of fewer pickups is too few to trust: grey on the card, never the tip
SPEED_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
SPEED_BANDS = ("00-06", "06-12", "12-18", "18-24")  # HST, by the hour the trip entered the pot
SPEED_ATTR_MAX = 2500  # bytes of sensor.<prefix>_pickers' speed attribute (compact JSON); the cities give way first


def median_s(xs):
    """The median of whole seconds: the middle one, or with an even count the mean of the two middle ones rounded to
    the nearest second (a half up); None for none."""
    s = sorted(xs)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2] + 1) // 2


def hst_slot(iso):
    """(weekday, band) in HST of a stored time ('Tue', '18-24'): the store keeps UTC ISO (any offset reads; none is
    UTC). Hawaii keeps no daylight time, so a fixed -10 h is right all year. None when the time does not read."""
    try:
        t = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    loc = (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(HST)
    return SPEED_DAYS[loc.weekday()], SPEED_BANDS[loc.hour // 6]


def speed_entry(first, alert, at, secs):
    """When a logged pickup's trip entered the pot (UTC ISO): dwell()'s entry (the first sighting or FLICA's alert, the
    earlier) from its find when that is not after the pickup was logged (at; none: always); else the pickup's time
    less its speed. Review F4: the entry is kept on the picker_log row when the pickup is scored or rescored, so this
    fallback is only for a row logged before 1.7.16 whose find was no longer on file, or back in the pot, at the
    first start of 1.7.16. It is late by half the gone window for a plain estimate (the middle of the window) and by
    more for a capped speed (the cap is under the middle). '' when nothing reads."""
    try:
        if first:
            f = datetime.fromisoformat(first)
            entry = min(f, datetime.fromisoformat(alert)) if alert else f
            if not at or entry <= datetime.fromisoformat(at):
                return entry.astimezone(timezone.utc).isoformat()
        if at and secs is not None:
            return (datetime.fromisoformat(at) - timedelta(seconds=int(secs))).astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError):
        pass
    return ""


def speed_city(lay):
    """Review F3: the one station a pickup's layover counts under, the same for every source: the first station of a
    layover or turn cell ('PPG/PPT' of a pot-seen multi-stop turn is PPG, as the Watcher files an email-caught copy of
    it; 'SYD/MEL' is SYD; split as rules.py splits a layover), '' for none."""
    for x in re.split(r"[\s,/]+", (lay or "").strip().upper()):
        if x and x not in ("-", "-NONE-", "NONE"):
            return x
    return ""


def tip_dur(sec):
    """'45 s', '4 min', '1 h 05 min' for the When to hunt tip (to the nearest minute from 1 min up)."""
    sec = int(sec)
    if sec < 60:
        return f"{sec} s"
    m = (sec + 30) // 60
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min"


def _speed_groups(rows, label, order, min_n):
    """[[label, n, median_s, fastest_s, capped_n, fastest_capped (0/1)]]: the groups with 5 or more pickups by median
    (a tie: more pickups first, then order), then the too few the same way."""
    groups = {}
    for r in rows:
        k = label(r)
        if k:
            groups.setdefault(k, []).append(r)
    out = []
    for k, rs in groups.items():
        secs = [s for s, _c, *_ in rs]
        fast = min(secs)
        out.append([k, len(rs), median_s(secs), fast, sum(1 for _s, c, *_ in rs if c),
                    int(any(c for s, c, *_ in rs if s == fast))])
    return sorted(out, key=lambda g: (g[1] < min_n, g[2], -g[1], order(g[0])))


def speed_summary(rows, min_n=SPEED_MIN_N):
    """rows [(secs, capped, lay, entry ISO)], one a pickup -> {n, min_n, city, dow, band, tip}: the median time to
    pickup, the count and the fastest by layover (speed_city), by HST weekday and by HST band the trip entered the pot
    (_speed_groups). Review F1: the tip names the fastest HST slot (a day and a time of day together) of 5 or more
    pickups, when it is no slower than the fastest day and the fastest time of day of 5 or more; else it gives that
    day and that time of day as two separate facts (never the slot where they cross, which can be slow or nearly
    empty); from one table when only it has a group of 5; '' when neither has."""
    rows = [(int(s), bool(c), speed_city(lay), hst_slot(e) if e else None)
            for s, c, lay, e in rows if s is not None]
    city = _speed_groups(rows, lambda r: r[2], lambda k: k, min_n)
    dow = _speed_groups(rows, lambda r: r[3] and r[3][0], SPEED_DAYS.index, min_n)
    band = _speed_groups(rows, lambda r: r[3] and r[3][1], SPEED_BANDS.index, min_n)
    cells = _speed_groups(rows, lambda r: r[3] and f"{r[3][0]} {r[3][1]}",
                          lambda k: (SPEED_DAYS.index(k[:3]), SPEED_BANDS.index(k[4:])), min_n)
    day = dow[0] if dow and dow[0][1] >= min_n else None
    bnd = band[0] if band and band[0][1] >= min_n else None
    slot = cells[0] if cells and cells[0][1] >= min_n else None

    def med(g):
        return f"median {'at most ' if g[4] else ''}{tip_dur(g[2])}"
    tip = ""
    if slot and day and bnd and slot[2] <= min(day[2], bnd[2]):
        tip = f"Trips go fastest when they enter the pot {slot[0]} HST: {med(slot)} (n {slot[1]})."
    elif day and bnd:
        tip = (f"Fastest day: {day[0]} ({med(day)}, n {day[1]}). Fastest time of day: {bnd[0]} HST ({med(bnd)}, "
               f"n {bnd[1]}).{'' if slot else f' No day and time pair has {min_n} pickups yet.'}")
    elif day:
        tip = f"Trips go fastest when they enter the pot on {day[0]}: {med(day)} (n {day[1]})."
    elif bnd:
        tip = f"Trips go fastest when they enter the pot at {bnd[0]} HST: {med(bnd)} (n {bnd[1]})."
    return {"n": len(rows), "min_n": min_n, "city": city, "dow": dow, "band": band, "tip": tip}


def speed_payload(summary, max_bytes=SPEED_ATTR_MAX):
    """summary (speed_summary) with 'more': at or under max_bytes of compact JSON, the cities with the fewest pickups
    left out first (more = how many); the weekdays (7), the bands (4) and the tip are never cut."""
    out = dict(summary, city=list(summary.get("city") or []), more=0)
    while out["city"] and len(json.dumps(out, separators=(",", ":"))) > max_bytes:
        i = min(range(len(out["city"])), key=lambda j: (out["city"][j][1], -j))  # the fewest, the slowest of those
        out["city"].pop(i)
        out["more"] += 1
    return out


KEEP_DAYS = 731  # 0.9.4 (Ryan): finds, matches and submissions kept 24 months


def is_prem(row):
    """Premium pairing: FLICA marks the Prem column with an X (mobile cell x1)."""
    return any(str(row.get(k) or "").strip().upper() == "X" for k in ("x1", "prem"))


FIND_SMART = ("comm", "comm_why", "value", "month_rule", "b672", "b672_ok")  # FW-0042, 1.7.1 (watcher.SMART_FIELDS)
# 1.7.1 (FW-0042 part 2): the month_rule parts of the monthly credit cap, which is gone (Ryan, Nov 9: Hark's error).
# Only a find still in the pot is screened again (record_pot), so one stored before 1.7.1 that has left it keeps them
GONE_RULE_PARTS = ("Over cap", "Cap ?")


def find_month_rule(rule):
    """A stored find's month_rule without the retired credit cap's parts; '' when nothing else is left (the 672 h
    block check never ran on that find, so it does not read OK either)."""
    return ", ".join(p for p in str(rule or "").split(", ") if p and p not in GONE_RULE_PARTS)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path, legacy_json=None, default_state=None):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        try:  # 0.3.7: who picked up the open seat once a find leaves the pot (JSON)
            self.db.execute("ALTER TABLE finds ADD COLUMN pickup TEXT")
        except sqlite3.OperationalError:
            pass
        try:  # 0.7.6 (Ryan): the layover (or turn station) of each scored pickup, for Common Layover
            self.db.execute("ALTER TABLE picker_log ADD COLUMN lay TEXT")
        except sqlite3.OperationalError:
            pass
        try:  # 1.7.10 (Ryan, Nov 15): 1 when this picker's seconds are the request cap (an upper bound, "at most")
            self.db.execute("ALTER TABLE picker_log ADD COLUMN cap INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        try:  # 0.7.6 (Ryan): when FLICA's alert email for the find was sent (the true pot-entry time)
            self.db.execute("ALTER TABLE finds ADD COLUMN alert_at TEXT")
        except sqlite3.OperationalError:
            pass
        try:  # 1.7.16 review F4: when the pickup's trip entered the pot (UTC ISO), kept from its scoring on
            self.db.execute("ALTER TABLE picker_log ADD COLUMN entry TEXT")
        except sqlite3.OperationalError:
            pass
        self.default_state = default_state or {}
        # 1.7.16: the When to hunt aggregates (speed_stats), kept until picker_log changes (_speed_dirty)
        self._speed, self._speed_gen = None, 0
        self._backfill_picker_log()
        self._fill_speed_entry()  # 1.7.16 review F4: once, the pot entry of every row logged before 1.7.16
        if legacy_json and os.path.exists(legacy_json) and self.get("state") is None:
            try:
                self.put("state", json.load(open(legacy_json)))
                os.replace(legacy_json, legacy_json + ".imported")
            except Exception:
                pass

    # ---- kv
    def get(self, k, default=None):
        with self.lock:
            r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def put(self, k, v):
        with self.lock:
            self.db.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                            (k, json.dumps(v)))

    def load_state(self):
        s = self.get("state")
        return s if isinstance(s, dict) else json.loads(json.dumps(self.default_state))

    def save_state(self, s):
        self.put("state", s)

    def scrub(self):
        """1.7.4: rewrite the database files so a value no row holds any more is gone from them too: a checkpoint, a
        VACUUM (the free pages and the free space inside pages still hold old row bytes) and a TRUNCATE checkpoint
        (the WAL emptied). True when the last checkpoint completed. sqlite3.Error when it could not run."""
        with self.lock:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.db.execute("VACUUM")
            busy = self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        return not (busy and busy[0])

    # ---- finds
    def record_pot(self, month, pot, new_keys, keep=()):
        """Upsert every row seen; stamp gone_at on rows no longer in this month's pot. 1.8.2 (POT-8): a row in a bid
        month's pot ('YYYY-MM') is filed under that month (a find 1.8.0 or an email filed under another month's key).
        1.8.5 (g6): keep, the keys of another folder filed under the same key (the close-in folders of two bid periods
        on a bid period's last day), are never stamped gone by this read."""
        t = now_iso()
        own = 1 if re.fullmatch(r"\d{4}-\d{2}", str(month)) else 0  # the close-in folder keeps move_finds' rule
        with self.lock:
            self.db.execute("BEGIN")
            for k, row in pot.items():
                if k in new_keys:
                    self.db.execute(
                        "INSERT INTO finds(key,pairing,month,row,first_seen,last_seen) VALUES(?,?,?,?,?,?) "
                        "ON CONFLICT(key) DO UPDATE SET first_seen=excluded.first_seen, "
                        "last_seen=excluded.last_seen, gone_at=NULL, row=excluded.row, "
                        "month=CASE WHEN ? THEN excluded.month ELSE month END",
                        (k, row.get("pairing"), month, json.dumps(row), t, t, own))
                else:  # keep the stored row current (CA, details, fit) while it is still in the pot
                    self.db.execute("UPDATE finds SET last_seen=?, gone_at=NULL, row=?, "
                                    "month=CASE WHEN ? THEN ? ELSE month END WHERE key=?",
                                    (t, json.dumps(row), own, month, k))
            keys = list(pot.keys()) + [k for k in keep or () if k not in pot]
            q = ",".join("?" * len(keys)) or "''"
            self.db.execute(f"UPDATE finds SET gone_at=? WHERE month=? AND gone_at IS NULL "
                            f"AND key NOT IN ({q})", (t, month, *keys))
            self.db.execute("COMMIT")

    def move_finds(self, keys, month):
        """FW-0034: finds that moved to another folder (a trip FLICA moves from the regular pot to the close-in one)
        belong to that folder's month key from now on, so the regular pot's next read does not stamp them gone; their
        first_seen (pickup speed) is kept."""
        keys = sorted(keys or ())
        if not keys:
            return
        with self.lock:
            q = ",".join("?" * len(keys))
            self.db.execute(f"UPDATE finds SET month=?, gone_at=NULL WHERE key IN ({q})", (month, *keys))

    def relabel_finds(self, old, new):
        """1.8.2: the finds of a pot page key 1.8.0 used ('mobile', 'mobile_<bcid>', a month name) belong to the bid
        month key ('YYYY-MM') the same page is read under now, so its next read stamps the gone ones."""
        if not old or not new or old == new:
            return
        with self.lock:
            self.db.execute("UPDATE finds SET month=? WHERE month=?", (new, old))

    def recent_finds(self, n=50):
        with self.lock:
            rows = self.db.execute("SELECT key,row,month,first_seen,gone_at,pickup,last_seen,alert_at FROM finds "
                                   "ORDER BY first_seen DESC LIMIT ?", (n,)).fetchall()
        return self._find_rows(rows)

    def finds_between(self, start_iso, end_iso):
        """0.9.4 (Ryan): every find first seen in [start, end), newest first, for the month picker."""
        with self.lock:
            rows = self.db.execute("SELECT key,row,month,first_seen,gone_at,pickup,last_seen,alert_at FROM finds "
                                   "WHERE first_seen>=? AND first_seen<? ORDER BY first_seen DESC", (start_iso, end_iso)).fetchall()
        return self._find_rows(rows)

    def _find_rows(self, rows):
        out = []
        stats = self.picker_stats()
        for key, row, month, first, gone, pickup, last, alert in rows:
            r = json.loads(row)
            pk = json.loads(pickup) if pickup else {}
            pks = pickers_of(pk, r)  # 1.7.7: only the open-seat picker(s) link on the card
            who = pks[0] if pks else None
            st = stats.get(who[2]) if who else None
            # 1.7.10 review: the cap is the shown picker's own (a two-seat pickup's other picker keeps the estimate)
            secs, pm, capped = speed(first, last, gone, alert, caps_of(pk, pks).get(who[2]) if who else None)
            out.append({"pairing": r.get("pairing"), "dates": r.get("dates"), "days": r.get("days"),
                        "dwell_s": secs, "dwell_pm_s": pm, "alert_at": alert or "",
                        # 1.7.10: the speed is an upper bound ("at most"): capped at the own request's time
                        "dwell_cap": capped,
                        "picker_emp": who[2] if who else "", "picker_n": st["n"] if st else 0,
                        "picker_avg_s": int(st["total_s"] / st["n"]) if st and st["n"] else None,
                        "layover": r.get("layover"), "report": r.get("report"), "credit": r.get("credit"),
                        "turn": r.get("turn"), "captain": pk.get("ca") or r.get("captain") or "",
                        "prem": is_prem(r), "picked_by": pk.get("by", ""), "source": r.get("source", "pot"), "pickup_status": pk.get("status", ""), "pickup_known": bool(pk.get("known")),
                        "inflt": pk.get("inflt"), "inflt_trip": pk.get("inflt_trip", ""), "picker_approx": bool(pk.get("approx")),
                        # 1.7.7: the pickers' employee numbers (the card links these only), the seats open in the
                        # pot, and the in-flight leg ({flt, frm, to, dep_l, date, dh, src}, None when not on file)
                        "pickers": [e for _p, _n, e in pks], "open_seats": r.get("open_seats") or "",
                        "inflt_leg": pk.get("inflt_leg") if isinstance(pk.get("inflt_leg"), dict) else None,
                        "inflt_emp": pk.get("inflt_emp", ""),
                        # 1.7.7 review: a verdict from before 1.7.7 for another pilot, dropped and not checked again
                        "inflt_skip": bool(pk.get("inflt_skip")),
                        # 1.7.8: the other open-seat pickers' own verdicts ({emp: True | False | None})
                        "inflt_no": {str(e): (v or {}).get("inflt") for e, v in (pk.get("inflt_no") or {}).items()
                                     if isinstance(v, dict)},
                        # 1.7.9 (Ryan, Nov 15): the picker is not known: the own verdict of each pilot the pickup
                        # names ({emp: {inflt: True | False | None, trip, leg}}; None = not looked up yet or not
                        # readable); {} when a picker is known. The card marks these "picker not known", no link
                        "inflt_named": {e: {"inflt": sl.get("inflt"), "trip": sl.get("trip") or "",
                                            "leg": sl.get("leg") if isinstance(sl.get("leg"), dict) else None}
                                        for e, sl in ((e, (pk.get("inflt_named") or {}).get(e) or {})
                                                      for _p, _n, e in (named_of(pk, r) if pk.get("status") == "filled" else []))},
                        "month": month, "seen": first, "gone": gone,
                        # FW-0042: the smart push fields as the row last had them in the pot ('' before 1.4.13 or
                        # without smart.json)
                        **{k: r.get(k, "") for k in FIND_SMART},
                        "month_rule": find_month_rule(r.get("month_rule"))})  # 1.7.1: no 'Over cap' from before it
        return out

    # ---- pickers (0.4.18, Ryan): how fast each FO/RO grabs a trip = seconds the find sat in open time
    def _backfill_picker_log(self):
        """0.5.6: one row per scored pickup (emp, when it left the pot) so month and year counts survive
        the 90-day finds history. Idempotent; fills the log from already scored finds on every start."""
        if self.get("pickers_rebuild_v") != PICKERS_V:
            return  # 1.7.7: the log is still keyed the old way (one row per find): rebuild_pickers rewrites it first
        with self.lock:
            rows = self.db.execute("SELECT key,gone_at,pickup,row FROM finds WHERE pickup IS NOT NULL AND gone_at IS NOT NULL").fetchall()
            for k, gone, pk, row in rows:
                pk = json.loads(pk)
                if pk.get("scored") is None:
                    continue
                r = json.loads(row) if row else {}
                lay = lay_of(r)
                for _pos, _name, emp in pickers_of(pk, r):  # 1.7.7: each open-seat picker once
                    lk = log_key(k, emp)
                    self.db.execute("INSERT OR IGNORE INTO picker_log(key,emp,at,secs,approx,lay) VALUES(?,?,?,?,?,?)",
                                    (lk, emp, gone, pk.get("scored"), int(bool(pk.get("approx"))), lay))
                    self.db.execute("UPDATE picker_log SET lay=? WHERE key=? AND (lay IS NULL OR lay='')", (lay, lk))
        self._speed_dirty()

    def rebuild_pickers(self):
        """1.7.7, once (pickers_rebuild_v): the pickers table and picker_log from the stored pickups, each open-seat
        picker (pickers_of) counted once per pickup. Before, a pickup whose 'by' named two pilots ('FO A (n1); RO B
        (n2)') was scored to the last number under a merged name ('A (n1); RO B', emp n2), in the FO / RO pickers table
        and in the in-flight check. Each scored pickup keeps its seconds; its pickers are stored on it (pickers); the
        log's rows of the finds on file are written again (key|emp), older ones whose find is gone stay; a scored
        pickup whose trip is back in the pot (gone_at cleared, its score kept) keeps its row at the time it was logged
        (review R3). The pickers table is rebuilt from the log, each name from that pilot's newest pickup (else the crew
        directory, else the old row's name when it is not a merged one). Review R2, no new FLICA load: an in-flight
        verdict made for the last number of a two-name 'by' who is not a picker is dropped and kept final (inflt None,
        inflt_skip, tries at INFLT_MAX_TRIES: never looked up again; the card says why); one made for a picker stays
        his (inflt_emp), and the other picker of a both-seats pickup is not looked up (one lookup a pickup, as before).
        Returns {pickups, pickers, inflt_dropped}."""
        with self.lock:
            self.db.execute("BEGIN")
            try:
                finds = self.db.execute("SELECT key,gone_at,pickup,row FROM finds WHERE pickup IS NOT NULL").fetchall()
                fkeys = {k for k, *_ in finds}
                logged = {}  # find key -> when its pickup was logged (a find back in the pot has no gone_at)
                entries = {}  # 1.7.16 review F4: find key -> the pot entry its logged pickup keeps
                for lk, at, ent in self.db.execute("SELECT key,at,entry FROM picker_log").fetchall():
                    fk = lk if lk in fkeys else lk.rsplit("|", 1)[0]
                    if fk in fkeys:
                        if at and (fk not in logged or at > logged[fk]):
                            logged[fk] = at
                        if ent:
                            entries.setdefault(fk, ent)
                        self.db.execute("DELETE FROM picker_log WHERE key=?", (lk,))
                names, scored, reset = {}, 0, 0
                for k, gone, pk, row in finds:
                    pk, r = json.loads(pk), json.loads(row) if row else {}
                    if not isinstance(pk, dict):
                        continue
                    pks = pickers_of(pk, r)
                    if pk.get("status") == "filled":
                        pk["pickers"] = [e for _p, _n, e in pks]
                    old = picker_of(pk.get("by", ""))  # the number the in-flight check used before 1.7.7
                    emps = [e for _p, _n, e in pks]
                    if "inflt" in pk and old and not pk.get("inflt_emp"):
                        if old[2] in emps:
                            pk["inflt_emp"] = old[2]  # the verdict was this picker's (of two: the other is not checked)
                        elif ";" in (pk.get("by") or ""):  # the last number of two names, who was not the picker
                            pk["inflt"], pk["inflt_trip"], pk["inflt_emp"], pk["inflt_skip"] = None, "", "", True
                            pk.pop("inflt_leg", None)
                            pk["inflt_tries"] = max(int(pk.get("inflt_tries") or 0), INFLT_MAX_TRIES)
                            reset += 1
                    self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pk), k))
                    at = gone or logged.get(k)  # review R3: a trip back in the pot keeps its pickup's log time
                    if pk.get("scored") is None or not at:
                        continue
                    scored += 1
                    for pos, name, emp in pks:
                        self.db.execute("INSERT OR IGNORE INTO picker_log(key,emp,at,secs,approx,lay,entry) "
                                        "VALUES(?,?,?,?,?,?,?)", (log_key(k, emp), emp, at, pk.get("scored"),
                                                                  int(bool(pk.get("approx"))), lay_of(r), entries.get(k)))
                        if emp not in names or at >= names[emp][0]:
                            names[emp] = (at, name, pos)
                old_rows = {e: (nm, ps) for e, nm, ps in self.db.execute("SELECT emp,name,pos FROM pickers").fetchall()}
                crew = dict(self.db.execute("SELECT emp,name FROM crew_dir").fetchall())
                self.db.execute("DELETE FROM pickers")
                for emp, n, tot, last in self.db.execute("SELECT emp,COUNT(*),COALESCE(SUM(secs),0),MAX(at) FROM picker_log "
                                                         "GROUP BY emp").fetchall():
                    nm, ps = (names[emp][1], names[emp][2]) if emp in names else old_rows.get(emp, ("", ""))
                    if emp not in names and (not nm or ";" in nm or "(" in nm):
                        nm = crew.get(emp) or ""
                    self.db.execute("INSERT INTO pickers(emp,name,pos,n,total_s,last_at) VALUES(?,?,?,?,?,?)",
                                    (emp, nm, ps, n, tot, last))
                count = self.db.execute("SELECT COUNT(*) FROM pickers").fetchone()[0]
            except Exception:
                self.db.execute("ROLLBACK")
                raise
            self.db.execute("COMMIT")
        self.put("pickers_rebuild_v", PICKERS_V)
        self._fill_speed_entry()
        self._speed_dirty()
        return {"pickups": scored, "pickers": count, "inflt_dropped": reset}

    # ---- 1.7.16 (Ryan, Nov 17): When to hunt, the median time to pickup by layover, HST weekday and HST band
    def _speed_dirty(self):
        """picker_log changed (a pickup scored or rescored, the log rebuilt or trimmed): speed_stats recomputes once."""
        self._speed_gen += 1

    def _fill_speed_entry(self):
        """1.7.16 review F4: the pot entry of each picker_log row that has none (logged before 1.7.16, or by the
        backfill or the rebuild): from its find while that is on file (speed_entry: the find's entry when it is not
        after the pickup was logged), else the pickup's time less its speed. Kept on the row from then on, so a find
        that is later back in the pot, cleared or deleted never moves it."""
        with self.lock:
            rows = self.db.execute("SELECT key,emp,at,secs FROM picker_log WHERE entry IS NULL OR entry=''").fetchall()
            if not rows:
                return 0
            finds = {k: (f, a) for k, f, a in self.db.execute("SELECT key,first_seen,alert_at FROM finds").fetchall()}
            n = 0
            for lk, emp, at, secs in rows:
                first, alert = finds.get(log_find_key(lk, emp), (None, None))
                e = speed_entry(first, alert, at, secs)
                if e:
                    self.db.execute("UPDATE picker_log SET entry=? WHERE key=?", (e, lk))
                    n += 1
        if n:
            self._speed_dirty()
        return n

    def _speed_rows(self):
        """[(secs, capped, lay, entry ISO)], one a pickup, from picker_log only (the pickups the pickers card counts).
        Review F2: a both-seats trip has a row for each picker but is one pot entry and one dwell, so it counts once:
        at its fastest picker's speed (the two are the same unless one has a request cap, and then it is that cap,
        flagged). The entry is the one kept on the row (F4; none: the pickup's time less its speed)."""
        with self.lock:
            logs = self.db.execute("SELECT key,emp,at,secs,cap,lay,entry FROM picker_log "
                                   "WHERE secs IS NOT NULL").fetchall()
        per = {}
        for lk, emp, at, secs, cap, lay, entry in logs:
            per.setdefault(log_find_key(lk, emp), []).append(
                (int(secs), bool(cap), lay or "", entry or speed_entry(None, None, at, secs)))
        out = []
        for rs in per.values():
            secs, plain = min((s, not c) for s, c, _l, _e in rs)  # the fastest; of two the same, the capped one
            out.append((secs, not plain, next((lay for _s, _c, lay, _e in rs if lay), ""),
                        next((e for _s, _c, _l, e in rs if e), "")))
        return out

    def speed_stats(self):
        """sensor.<prefix>_pickers' speed attribute (speed_payload of speed_summary): computed from picker_log when a
        pickup changed since the last call, else the same object again (the sensor is published every check)."""
        gen = self._speed_gen
        if self._speed is not None and self._speed[0] == gen:
            return self._speed[1]
        out = speed_payload(speed_summary(self._speed_rows()))
        self._speed = (gen, out)
        return out

    def picker_stats(self, now=None):
        """{emp: {name, pos, n, total_s, last_at, inflt_n, month_n, year_n, lays, last_lay}}; month and
        year are the current HST month and year, counted from picker_log. 0.7.6: lays = [[station, count]]
        most picked first (ties: most recent first); last_lay = the most recent pickup's layover."""
        now = now or datetime.now(HST)
        ym, y = now.strftime("%Y-%m"), now.strftime("%Y")
        with self.lock:
            rows = self.db.execute("SELECT emp,name,pos,n,total_s,last_at FROM pickers").fetchall()
            pks = self.db.execute("SELECT pickup, row FROM finds WHERE pickup IS NOT NULL").fetchall()
            logs = self.db.execute("SELECT emp,at,lay FROM picker_log ORDER BY at").fetchall()
            mins = dict(self.db.execute("SELECT emp,MIN(secs) FROM picker_log WHERE secs IS NOT NULL GROUP BY emp").fetchall())
            # 1.7.10: capped pickups per picker, and whether his fastest one is a capped one ("at most")
            caps = dict(self.db.execute("SELECT emp,COUNT(*) FROM picker_log WHERE cap=1 GROUP BY emp").fetchall())
            min_cap = {e for (e,) in self.db.execute(
                "SELECT l.emp FROM picker_log l WHERE l.cap=1 AND l.secs=(SELECT MIN(secs) FROM picker_log m "
                "WHERE m.emp=l.emp AND m.secs IS NOT NULL)")}
        out = {e: {"name": nm, "pos": ps, "n": n, "total_s": t, "last_at": la, "inflt_n": 0, "month_n": 0, "year_n": 0,
                   "lays": [], "last_lay": "", "min_s": mins.get(e),  # 0.8.2 (Ryan): fastest pickup
                   "cap_n": caps.get(e, 0), "min_cap": e in min_cap}
               for e, nm, ps, n, t, la in rows}
        counts, latest = {}, {}
        for emp, at, lay in logs:
            if emp in out and lay:
                counts.setdefault(emp, {}).setdefault(lay, 0)
                counts[emp][lay] += 1
                latest.setdefault(emp, {})[lay] = at
                out[emp]["last_lay"] = lay
        for emp, c in counts.items():
            out[emp]["lays"] = [[l, n] for l, n in sorted(c.items(), key=lambda kv: (kv[1], latest[emp][kv[0]]), reverse=True)]
        for pk, row in pks:  # 0.5.2: in-flight pickups per picker, counted from the finds
            pk = json.loads(pk)
            if pk.get("inflt") is not True:
                continue
            # 1.7.7: the picker the verdict was for (inflt_emp), else the pickup's one open-seat picker
            pks1 = pickers_of(pk, json.loads(row) if row else {})
            emp = pk.get("inflt_emp") or (pks1[0][2] if len(pks1) == 1 else "")
            if emp in out:
                out[emp]["inflt_n"] += 1
        for pk, _row in pks:  # 1.7.8: the other pickers' own verdicts
            pk = json.loads(pk)
            for e, v in (pk.get("inflt_no") or {}).items():
                if isinstance(v, dict) and v.get("inflt") is True and e in out:
                    out[e]["inflt_n"] += 1
        for emp, at, _ in logs:
            if emp not in out:
                continue
            try:
                loc = datetime.fromisoformat(at).astimezone(HST)
            except ValueError:
                continue
            if loc.strftime("%Y") == y:
                out[emp]["year_n"] += 1
                if loc.strftime("%Y-%m") == ym:
                    out[emp]["month_n"] += 1
        return out

    def score_pickup(self, key):
        """Add this find's time in open time to its picker, once. Only when the seat was known (the
        name is certain), the find was seen in the pot (not email-caught: its dwell is unknown) and the
        picker has an employee number. Returns the seconds scored, or None."""
        with self.lock:
            r = self.db.execute("SELECT row,first_seen,gone_at,pickup,last_seen,alert_at FROM finds WHERE key=?", (key,)).fetchone()
            if not r:
                return None
            row, first, gone, pickup, last, alert = json.loads(r[0]), r[1], r[2], json.loads(r[3]) if r[3] else {}, r[4], r[5]
            if pickup.get("scored") or pickup.get("status") != "filled" or not gone:
                return None
            # 0.5.6 (Ryan: always complete the data): an email-caught find has no pot dwell, but the FLICA alert
            # is sent when the trip enters the pot, so alert time -> pickup check is a fair (upper-bound) dwell;
            # scored as approximate when exactly one FO/RO name was found.
            approx = row.get("source") == "email" or not pickup.get("known")
            # 1.7.7: each open-seat picker (pickers_of), once; an approximate one only with exactly one picker
            pks = pickers_of(pickup, row)
            if not pks or (approx and len(pks) != 1):
                return None
            plain, _ = dwell(first, last, gone, alert)  # 0.7.6: alert time in, middle of the gone window out
            # 1.7.10: capped at the own request's time for each picker FLICA named in a denial (caps_of); the
            # pickup's own speed (scored) is its first picker's, the one the finds card shows
            caps = caps_of(pickup, pks)
            secs, capped = plain, False
            ent = speed_entry(first, alert, gone, plain)  # 1.7.16 review F4: the pot entry, kept on the row
            self.db.execute("BEGIN")
            for i, (pos, name, emp) in enumerate(pks):
                s1, _pm, mine = speed(first, last, gone, alert, caps.get(emp))
                capped = capped or mine
                if i == 0:
                    secs = s1
                self.db.execute("INSERT INTO pickers(emp,name,pos,n,total_s,last_at) VALUES(?,?,?,1,?,?) "
                                "ON CONFLICT(emp) DO UPDATE SET name=excluded.name, pos=excluded.pos, "
                                "n=n+1, total_s=total_s+excluded.total_s, last_at=excluded.last_at",
                                (emp, name, pos, s1, gone))
                self.db.execute("INSERT OR IGNORE INTO picker_log(key,emp,at,secs,approx,lay,cap,entry) "
                                "VALUES(?,?,?,?,?,?,?,?)", (log_key(key, emp), emp, gone, s1, int(approx), lay_of(row),
                                                            int(mine), ent or None))
            pickup["scored"] = secs
            if capped:
                pickup["capped"] = True
            else:
                pickup.pop("capped", None)
            pickup["pickers"] = [e for _p, _n, e in pks]
            if approx:
                pickup["approx"] = True
            self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pickup), key))
            self.db.execute("COMMIT")
            self._speed_dirty()
            return secs

    # ---- crew directory (0.8.2, Ryan: look anybody up by name)
    def remember_crew(self, text):
        """Every 'POS emp Name' on a pairing page's crew line goes into crew_dir (newest position wins), without
        the CKP tag (FW-0017)."""
        from pot import CREW_RE, clean_name
        m = re.search(r"crew\s*:\s*(.*)$", text or "", re.I | re.S)
        if not m:
            return 0
        n, t = 0, datetime.now(timezone.utc).isoformat()
        with self.lock:
            for pos, emp, name in CREW_RE.findall(m.group(1)):
                name = clean_name(name)[0]
                if not emp or name.lower() == "open":
                    continue
                self.db.execute("INSERT INTO crew_dir(emp,name,pos,seen_at) VALUES(?,?,?,?) ON CONFLICT(emp) DO UPDATE SET "
                                "name=excluded.name, pos=excluded.pos, seen_at=excluded.seen_at", (emp, name.title(), pos.upper(), t))
                n += 1
        return n

    def remember_person(self, emp, name, pos=""):
        from pot import clean_name
        name = clean_name(name)[0]
        if not emp or not name:
            return
        with self.lock:
            self.db.execute("INSERT INTO crew_dir(emp,name,pos,seen_at) VALUES(?,?,?,?) ON CONFLICT(emp) DO UPDATE SET "
                            "name=excluded.name, pos=COALESCE(NULLIF(excluded.pos,''), pos)",
                            (str(emp), name, pos or "", datetime.now(timezone.utc).isoformat()))

    def find_crew(self, q):
        """[{emp, name, pos}] whose name contains every word of q (last, first, any order) or whose employee
        number starts with q. Exact employee numbers come first."""
        q = (q or "").strip().lower()
        if not q:
            return []
        with self.lock:
            rows = self.db.execute("SELECT emp,name,pos FROM crew_dir").fetchall()
        words = [w for w in re.split(r"[\s,]+", q) if w]
        out = []
        for emp, name, pos in rows:
            nm = (name or "").lower()
            if q.isdigit():
                if emp.startswith(q):
                    out.append({"emp": emp, "name": name, "pos": pos or ""})
            elif all(w in nm for w in words):
                out.append({"emp": emp, "name": name, "pos": pos or ""})
        out.sort(key=lambda r: (r["emp"] != q, r["name"]))
        return out[:20]

    def crew_count(self):
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM crew_dir").fetchone()[0]

    def set_alert_at(self, key, at):
        """0.7.6: remember FLICA's alert time for a known find (earliest wins); a scored pickup is rescored."""
        with self.lock:
            r = self.db.execute("SELECT alert_at,pickup FROM finds WHERE key=?", (key,)).fetchone()
            if not r or (r[0] and r[0] <= at):
                return False
            self.db.execute("UPDATE finds SET alert_at=? WHERE key=?", (at, key))
        self.rescore_all([key])
        return True

    def rescore_all(self, keys=None):
        """0.7.6 (Ryan: vet Pickup Speed): recompute every scored pickup with dwell() and rebuild the
        pickers totals and picker_log seconds from them. Idempotent."""
        with self.lock:
            rows = self.db.execute("SELECT key,first_seen,last_seen,gone_at,alert_at,pickup,row FROM finds "
                                   "WHERE pickup IS NOT NULL AND gone_at IS NOT NULL").fetchall()
            self.db.execute("BEGIN")
            for k, first, last, gone, alert, pk, row in rows:
                pk = json.loads(pk)
                if pk.get("scored") is None or (keys and k not in keys):
                    continue
                plain, _ = dwell(first, last, gone, alert)
                if plain is None:
                    continue
                # 1.7.10: the request cap, each picker's own (caps_of); scored is the first picker's speed
                pks = pickers_of(pk, json.loads(row) if row else {})
                caps = caps_of(pk, pks)
                each = [(emp,) + speed(first, last, gone, alert, caps.get(emp))[::2] for _p, _n, emp in pks]
                secs, cap0 = (each[0][1], each[0][2]) if each else (plain, False)
                capped = any(c for _e, _s, c in each)
                if secs != pk["scored"] or capped != bool(pk.get("capped")):
                    pk["scored"] = secs
                    if capped:
                        pk["capped"] = True
                    else:
                        pk.pop("capped", None)
                    self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pk), k))
                # a capped picker's row holds his cap, every other picker's the plain estimate; 1.7.16 review F4: and
                # the pot entry this speed is from (it moves with FLICA's alert)
                ent = speed_entry(first, alert, None, None) or None
                self.db.execute("UPDATE picker_log SET secs=?, cap=?, entry=COALESCE(?,entry) WHERE key=?",
                                (secs, int(cap0), ent, k))  # keyed before 1.7.7
                for emp, s1, mine in each:
                    self.db.execute("UPDATE picker_log SET secs=?, cap=?, entry=COALESCE(?,entry) WHERE key=?",
                                    (s1, int(mine), ent, log_key(k, emp)))
            self.db.execute("UPDATE pickers SET total_s=(SELECT COALESCE(SUM(secs),0) FROM picker_log WHERE picker_log.emp=pickers.emp), "
                            "n=(SELECT COUNT(*) FROM picker_log WHERE picker_log.emp=pickers.emp)")
            self.db.execute("COMMIT")
            self._speed_dirty()  # 1.7.16: the When to hunt aggregates are recomputed on the next publish

    def set_req_cap(self, key, at, emp):
        """1.7.10 (Ryan, Nov 15): keep on a find's pickup the time of the own request FLICA denied because this picker
        (emp, one of its open-seat pickers) had picked the trip up: pickup['req_caps'][emp] = the request's minute
        (ISO). Review: one cap for each picker (two denials naming the two pickers of a both-seats pickup do not
        overwrite each other); the earlier of two requests naming one picker stays. The pickup is rescored (the caps
        are kept through every later rescore and re-check). Returns 'capped' (this picker's speed is his cap now),
        'kept' (stored; his estimate is already lower, or the pickup is not scored yet), 'same' (already stored:
        nothing written, nothing rescored) or None (no such pickup, or not this picker)."""
        emp = str(emp)
        with self.lock:
            r = self.db.execute("SELECT row,pickup,first_seen,last_seen,gone_at,alert_at FROM finds WHERE key=?",
                                (key,)).fetchone()
            if not r or not r[1]:
                return None
            row, pk = json.loads(r[0]) if r[0] else {}, json.loads(r[1])
            pks = pickers_of(pk, row)
            if pk.get("status") != "filled" or emp not in {e for _p, _n, e in pks}:
                return None
            if req_cap_secs(r[2], r[5], at) is None:
                return None
            caps = caps_of(pk, pks)
            old = caps.get(emp)
            if old and old <= at:
                return "same"
            caps[emp] = at
            pk["req_caps"] = dict(sorted(caps.items()))
            pk.pop("req_cap_at", None)
            pk.pop("req_cap_emp", None)
            self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pk), key))
            scored = pk.get("scored") is not None
            mine = speed(r[2], r[3], r[4], r[5], at)[2] if r[4] else False
        if scored:
            self.rescore_all([key])
        return "capped" if scored and mine else "kept"

    def pickups_of(self, pairing):
        """[(key, row, pickup)] of the finds of one pairing that have a pickup (1.7.10: the request cap's match)."""
        with self.lock:
            rows = self.db.execute("SELECT key,row,pickup FROM finds WHERE pairing=? AND pickup IS NOT NULL",
                                   (pairing,)).fetchall()
        return [(k, json.loads(r) if r else {}, json.loads(p)) for k, r, p in rows]

    def unscored_pickups(self):
        with self.lock:
            rows = self.db.execute("SELECT key,pickup FROM finds WHERE pickup IS NOT NULL AND gone_at IS NOT NULL").fetchall()
        return [k for k, pk in rows if pk and not json.loads(pk).get("scored")]

    def open_finds(self):
        """1.8.2 (POT-6): [(key, first_seen)] of every find not stamped gone."""
        with self.lock:
            return self.db.execute("SELECT key, first_seen FROM finds WHERE gone_at IS NULL").fetchall()

    def close_finds(self, gone):
        """1.8.2 (POT-6): {key: gone_at} stamped on finds still open (a find stamped meanwhile keeps its stamp)."""
        with self.lock:
            self.db.execute("BEGIN")
            for k, at in gone.items():
                self.db.execute("UPDATE finds SET gone_at=? WHERE key=? AND gone_at IS NULL", (at, k))
            self.db.execute("COMMIT")

    def has_find(self, key):
        with self.lock:
            return self.db.execute("SELECT 1 FROM finds WHERE key=?", (key,)).fetchone() is not None

    def add_find(self, key, month, row, seen, gone=None):
        """A find the pot watch missed (0.4.1: from a FLICA alert email). No-op if already known."""
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO finds(key,pairing,month,row,first_seen,last_seen,gone_at) "
                            "VALUES(?,?,?,?,?,?,?)", (key, row.get("pairing"), month, json.dumps(row),
                                                      seen, seen, gone))

    def email_unchanged(self):
        with self.lock:
            rows = self.db.execute("SELECT key,row,pickup FROM finds WHERE pickup IS NOT NULL").fetchall()
        return [k for k, r, p in rows
                if json.loads(r).get("source") == "email" and json.loads(p).get("status") == "unchanged"]

    def email_finds(self):
        with self.lock:
            rows = self.db.execute("SELECT key,row FROM finds").fetchall()
        return [k for k, r in rows if json.loads(r).get("source") == "email"]

    def patch_row(self, key, fields):
        if not fields:
            return
        with self.lock:
            r = self.db.execute("SELECT row FROM finds WHERE key=?", (key,)).fetchone()
            if r:
                row = dict(json.loads(r[0]), **fields)
                self.db.execute("UPDATE finds SET row=? WHERE key=?", (json.dumps(row), key))

    def clear_pickup(self, key):
        with self.lock:
            self.db.execute("UPDATE finds SET pickup=NULL, row=json_remove(row, '$.crew') WHERE key=?", (key,))

    def find_row(self, key):
        with self.lock:
            r = self.db.execute("SELECT row FROM finds WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else None

    def set_pickup(self, key, pickup):
        with self.lock:
            old = self.db.execute("SELECT pickup FROM finds WHERE key=?", (key,)).fetchone()
            old = json.loads(old[0]) if old and old[0] else {}
            if old.get("scored") is not None and "scored" not in pickup:
                pickup = dict(pickup, scored=old["scored"])  # 0.4.21: a re-check never scores the picker twice
            if "inflt" in old and "inflt" not in pickup:  # 0.5.2: a re-check keeps the in-flight verdict
                pickup = dict(pickup, inflt=old["inflt"], inflt_trip=old.get("inflt_trip", ""), inflt_tries=old.get("inflt_tries", 0))
                # 1.7.7: its leg and picker; review: a dropped verdict's reason (inflt_skip) too
                pickup.update({f: old[f] for f in ("inflt_leg", "inflt_emp", "inflt_skip") if f in old})
            elif "inflt_tries" in old and "inflt_tries" not in pickup:  # 1.7.8: the tries so far of a verdict to come
                pickup = dict(pickup, inflt_tries=old["inflt_tries"])
            for f in ("req_caps", "req_cap_at", "req_cap_emp", "capped"):  # 1.7.10: a re-check keeps the request caps
                if f in old and f not in pickup:
                    pickup = dict(pickup, **{f: old[f]})
            recap = False
            if caps_of(pickup):
                # 1.7.10 review: a cap is its picker's. When a re-check names another picker, the cap of the one
                # who is no longer an open-seat picker goes, and the pickup is rescored without it
                r = self.db.execute("SELECT row FROM finds WHERE key=?", (key,)).fetchone()
                keep = caps_of(pickup, pickers_of(pickup, json.loads(r[0]) if r and r[0] else {}))
                recap = keep != caps_of(pickup)
                pickup = {f: v for f, v in pickup.items() if f not in ("req_caps", "req_cap_at", "req_cap_emp")}
                if keep:
                    pickup["req_caps"] = dict(sorted(keep.items()))
            if "inflt_no" in old and "inflt_no" not in pickup:  # 1.7.8: the other pickers' verdicts too
                pickup = dict(pickup, inflt_no=old["inflt_no"])
            for f in ("inflt_named", "inflt_named_q"):  # 1.7.9: the named pilots' verdicts (picker not known) too
                if f in old and f not in pickup:
                    pickup = dict(pickup, **{f: old[f]})
            if pickup.get("inflt_skip") or pickup.get("inflt_named_q"):
                # 1.7.9 review: a pickup whose picker was not known and now is (a later check names him): its dropped
                # verdict and its tries go, as recheck_inflt_skip does, so the picker gets his own normal lookup; and
                # the "listed first" mark goes once the pickup names nobody to look up as a named pilot. A dropped
                # verdict whose picker was known all along stays final (1.7.7 review R2; the 1.7.8 re-check was its
                # one second look)
                r = self.db.execute("SELECT row FROM finds WHERE key=?", (key,)).fetchone()
                row = json.loads(r[0]) if r and r[0] else {}
                fresh = {f: v for f, v in pickup.items()
                         if f not in ("inflt", "inflt_trip", "inflt_leg", "inflt_emp", "inflt_skip")}
                if pickup.get("inflt_skip") and fresh.get("status") == "filled" and pickers_of(fresh, row) and \
                        not pickers_of({f: v for f, v in old.items() if f != "inflt_emp"}, row):
                    pickup = dict(fresh, inflt_tries=0)
                if pickup.get("inflt_named_q") and not named_of(pickup, row):
                    pickup = {f: v for f, v in pickup.items() if f != "inflt_named_q"}
            self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pickup), key))
        if recap and pickup.get("scored") is not None:
            self.rescore_all([key])

    def pickups_without_inflt(self, n=50, max_tries=INFLT_MAX_TRIES):
        """0.5.2 (Ryan): filled pickups with a known picker (employee number) and no in-flight verdict yet:
        [(key, emp, gone_at, tries)], newest first. A pickup that failed max_tries lookups is skipped. 1.7.7: the
        first open-seat picker (pickers_of), never the last number of a 'by' that names two pilots. 1.7.8 (Ryan, Nov
        15: "Re-check them"): the second picker of a both-seats pickup is listed too, after the first, for his own
        verdict (inflt_no); the check still makes at most its INFLT_PER_CHECK lookups. 1.7.9 (Ryan, Nov 15): a pickup
        whose open-seat picker is not known (named_of) lists each pilot it names, for his own verdict (inflt_named);
        the ones queue_inflt_named queued come first with the re-check's, whatever their age."""
        with self.lock:
            rows = self.db.execute("SELECT key,pickup,gone_at,row FROM finds WHERE pickup IS NOT NULL AND gone_at IS NOT NULL "
                                   "ORDER BY first_seen DESC LIMIT ?", (n,)).fetchall()
            # review: the pickups the once-only re-check reset (inflt_recheck) come first, whatever their age: most
            # verdicts 1.7.7 dropped are older than the newest n pickups, and were reset but never looked up
            again = self.db.execute("SELECT key,pickup,gone_at,row FROM finds WHERE pickup IS NOT NULL AND gone_at IS "
                                    "NOT NULL AND (json_extract(pickup,'$.inflt_recheck')=1 OR "
                                    "json_extract(pickup,'$.inflt_named_q')=1) ORDER BY first_seen").fetchall()
        seen = {k for k, *_ in again}
        rows = again + [r for r in rows if r[0] not in seen]
        out = []
        for k, pk, gone, row in rows:
            pk = json.loads(pk) if pk else {}
            if pk.get("status") != "filled":
                continue
            r = json.loads(row) if row else {}
            emps = [e for _p, _n, e in pickers_of(pk, r) if e]
            first = inflt_first(pk, r)
            if first and "inflt" not in pk and pk.get("inflt_tries", 0) < max_tries:
                out.append((k, first, gone, pk.get("inflt_tries", 0)))
            for e in emps:
                if e == first:
                    continue
                slot = (pk.get("inflt_no") or {}).get(e) or {}
                if _slot_open(slot, max_tries):
                    out.append((k, e, gone, int(slot.get("tries") or 0)))
            for _p, _n, e in named_of(pk, r):  # 1.7.9: picker not known: each pilot named, in the 'by' order
                slot = (pk.get("inflt_named") or {}).get(e) or {}
                if _slot_open(slot, max_tries):
                    out.append((k, e, gone, int(slot.get("tries") or 0)))
        return out

    def queue_inflt_named(self):
        """1.7.9 (Ryan, Nov 15), once: every filled pickup whose open-seat picker is not known and that names a pilot
        with an employee number still to look up is marked (inflt_named_q), so pickups_without_inflt lists it first
        whatever its age (the ones 1.7.7 dropped the verdict of are older than the newest pickups). The pickup's own
        verdict and its dropped state (inflt_skip) stay. No FLICA load here. Returns how many."""
        n = 0
        with self.lock:
            for k, pk, row in self.db.execute("SELECT key,pickup,row FROM finds WHERE pickup IS NOT NULL AND gone_at IS "
                                              "NOT NULL").fetchall():
                pk = json.loads(pk) if pk else {}
                if not isinstance(pk, dict) or pk.get("status") != "filled" or pk.get("inflt_named_q"):
                    continue
                named = named_of(pk, json.loads(row) if row else {})
                if not any(_slot_open((pk.get("inflt_named") or {}).get(e)) for _p, _n, e in named):
                    continue
                pk["inflt_named_q"] = 1
                self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pk), k))
                n += 1
        return n

    def inflt_who(self, key, emp):
        """1.7.9: who a lookup was for, for the in-flight log line, never his employee number: 'picker 2' (picker_no),
        or 'named pilot 2 (picker not known)' by his place among the pilots the pickup names; 'pilot' when neither."""
        n = self.picker_no(key, emp)
        if n:
            return f"picker {n}"
        with self.lock:
            r = self.db.execute("SELECT pickup,row FROM finds WHERE key=?", (key,)).fetchone()
        emps = [e for _p, _n, e in named_of(json.loads(r[0]), json.loads(r[1]) if r[1] else {})] if r and r[0] else []
        return f"named pilot {emps.index(str(emp)) + 1} (picker not known)" if str(emp) in emps else "pilot"

    def picker_no(self, key, emp):
        """Which open-seat picker of a pickup an employee number is (1, 2, ...; 0 when none): the in-flight log line
        names the picker by it, never by his number (review)."""
        with self.lock:
            r = self.db.execute("SELECT pickup,row FROM finds WHERE key=?", (key,)).fetchone()
        if not r or not r[0]:
            return 0
        emps = [e for _p, _n, e in pickers_of(json.loads(r[0]), json.loads(r[1]) if r[1] else {}) if e]
        return emps.index(str(emp)) + 1 if str(emp) in emps else 0

    def recheck_inflt_skip(self):
        """1.7.8 (Ryan, Nov 15: "Re-check them"), once: the in-flight verdicts 1.7.7 dropped as made for another pilot
        (inflt_skip) lose their dropped state and tries, so the check looks each pickup up again for its first
        open-seat picker (no FLICA load here). Returns how many."""
        n = 0
        with self.lock:
            for k, pk, row, gone in self.db.execute("SELECT key,pickup,row,gone_at FROM finds WHERE pickup IS NOT NULL").fetchall():
                pk = json.loads(pk) if pk else {}
                if not isinstance(pk, dict) or not pk.get("inflt_skip"):
                    continue
                fresh = {f: v for f, v in pk.items() if f not in ("inflt", "inflt_trip", "inflt_leg", "inflt_emp", "inflt_skip")}
                # review: only a pickup the check can look up (a filled one with a known first picker) is reset; any
                # other keeps its dropped state, so the card still says why it has no verdict
                if not gone or fresh.get("status") != "filled" or not inflt_first(fresh, json.loads(row) if row else {}):
                    continue
                fresh.update(inflt_tries=0, inflt_recheck=1)  # listed first by pickups_without_inflt until looked up
                self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(fresh), k))
                n += 1
        return n

    def set_inflt(self, key, inflt, trip="", tries=None, emp=None, leg=None):
        """Record the in-flight verdict (True / False / None = unknown after max tries) on the pickup. 1.7.7: emp the
        picker it was looked up for (inflt_emp) and leg the leg he was airborne on (inflt_leg, inflt.page_leg). The
        verdict is the pickup's (one lookup a pickup, review R2). 1.7.9: a lookup for a pilot named on a pickup whose
        picker is not known goes to his own slot (inflt_named); the pickup's own verdict and picker do not change."""
        with self.lock:
            r = self.db.execute("SELECT pickup,row FROM finds WHERE key=?", (key,)).fetchone()
            if not r or not r[0]:
                return
            pk = json.loads(r[0])
            row = json.loads(r[1]) if r[1] else {}
            first = inflt_first(pk, row)
            if emp and first and str(emp) != first:  # 1.7.8: another open-seat picker's own verdict (inflt_no)
                _slot_set(pk.setdefault("inflt_no", {}).setdefault(str(emp), {}), inflt, trip, tries, leg)
                self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pk), key))
                return
            named = [e for _p, _n, e in named_of(pk, row)]
            if emp and str(emp) in named:  # 1.7.9: picker not known: this named pilot's own verdict (inflt_named)
                slots = pk.setdefault("inflt_named", {})
                _slot_set(slots.setdefault(str(emp), {}), inflt, trip, tries, leg)
                if not any(_slot_open(slots.get(e)) for e in named):
                    pk.pop("inflt_named_q", None)  # each looked up: back in the normal order
                self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pk), key))
                return
            if tries is not None:
                pk["inflt_tries"] = tries
                if inflt is None and tries < INFLT_MAX_TRIES:
                    self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pk), key))
                    return
            pk["inflt"], pk["inflt_trip"] = inflt, trip
            pk.pop("inflt_skip", None)
            pk.pop("inflt_recheck", None)  # looked up again: back in the normal order
            if emp:
                pk["inflt_emp"] = emp
            if isinstance(leg, dict):
                pk["inflt_leg"] = leg
            else:
                pk.pop("inflt_leg", None)
            self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pk), key))

    def pickup_history(self):
        """1.7.8 (pilot database; Ryan, Nov 14: each picker's full pickup history, linked by employee number): one row
        per open-seat picker of each scored pickup (picker_log, which 1.7.7 rebuilt), with its trip's traits from the
        find: {key, emp, name, pos, at, secs, approx, lay, pairing, start (ISO), days, turn (no layover station), credit,
        report (check-in, HST), dow (the trip's first day), inflt (his own verdict)}. A find no longer on file gives
        what the log has."""
        from pot import row_date
        with self.lock:
            logs = self.db.execute("SELECT key,emp,at,secs,approx,lay FROM picker_log ORDER BY at").fetchall()
            finds = {k: (row, pk, first) for k, row, pk, first in self.db.execute(
                "SELECT key,row,pickup,first_seen FROM finds WHERE pickup IS NOT NULL").fetchall()}
            pos_of = dict(self.db.execute("SELECT emp,pos FROM pickers").fetchall())
        out = []
        for lk, emp, at, secs, approx, lay in logs:
            fk = lk[:-len(emp) - 1] if lk.endswith("|" + emp) else lk
            row, pk, first = finds.get(fk, (None, None, None))
            r = json.loads(row) if row else {}
            p = json.loads(pk) if pk else {}
            name, pos = next(((nm, ps) for ps, nm, e in by_parts(p.get("by")) if e == emp), ("", pos_of.get(emp) or ""))
            start = None
            try:
                ref = datetime.fromisoformat(first or at).astimezone(HST).date()
                start = row_date(r.get("start") or (r.get("dates") or "").split("-")[0], ref) if r else None
            except (TypeError, ValueError):
                start = None
            layover = str(r.get("layover") or "").strip()
            out.append({"key": fk, "emp": emp, "name": name, "pos": pos, "at": at, "secs": secs, "approx": bool(approx),
                        "lay": (lay or lay_of(r) or "").upper(), "pairing": r.get("pairing") or fk.split("|")[0],
                        "start": start.isoformat() if start else "", "days": r.get("days") or None,
                        "turn": bool(r) and layover.lower() in ("", "-", "-none-", "none"),
                        "credit": r.get("credit") or "", "report": r.get("report") or "",
                        "dow": DOW[start.weekday()] if start else "", "inflt": inflt_of(p, r, emp)})
        return out

    def inflt_without_leg(self):
        """1.7.7: in-flight pickups whose leg is not on file (verdicts from before 1.7.7): [(key, inflt_trip, gone_at)],
        for the backfill from the pairings package (no FLICA load)."""
        with self.lock:
            rows = self.db.execute("SELECT key,pickup,gone_at FROM finds WHERE pickup IS NOT NULL AND gone_at IS NOT NULL").fetchall()
        out = []
        for k, pk, gone in rows:
            pk = json.loads(pk) if pk else {}
            if pk.get("inflt") is True and not isinstance(pk.get("inflt_leg"), dict) and pk.get("inflt_trip"):
                out.append((k, pk["inflt_trip"], gone))
        return out

    def set_inflt_leg(self, key, leg):
        """1.7.7: the leg of an in-flight pickup found later (the pairings package backfill); a verdict only."""
        with self.lock:
            r = self.db.execute("SELECT pickup FROM finds WHERE key=?", (key,)).fetchone()
            pk = json.loads(r[0]) if r and r[0] else None
            if not isinstance(pk, dict) or pk.get("inflt") is not True or not isinstance(leg, dict):
                return False
            pk["inflt_leg"] = leg
            self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pk), key))
            return True

    def reset_inflt(self, only=None):
        """0.5.3: drop every in-flight verdict so it is looked up again (0.5.2 judged forwarding pages).
        only=False (FW-0013) drops just the 'not in flight' verdicts and leaves the rest."""
        with self.lock:
            rows = self.db.execute("SELECT key,pickup FROM finds WHERE pickup IS NOT NULL").fetchall()
            for k, pk in rows:
                pk = json.loads(pk)
                if only is not None and ("inflt" not in pk or pk["inflt"] is not only):
                    continue
                if any(f in pk for f in INFLT_KEYS):
                    for f in INFLT_KEYS:
                        pk.pop(f, None)
                    self.db.execute("UPDATE finds SET pickup=? WHERE key=?", (json.dumps(pk), k))

    def gone_without_pickup(self, n=50):
        with self.lock:
            return [k for (k,) in self.db.execute(
                "SELECT key FROM finds WHERE gone_at IS NOT NULL AND pickup IS NULL "
                "ORDER BY first_seen DESC LIMIT ?", (n,)).fetchall()]

    def pickups_without_ids(self, n=50):
        """0.4.17: finds whose pickup name or CA has no employee number yet (recorded before 0.4.11)."""
        with self.lock:
            rows = self.db.execute("SELECT key,pickup FROM finds WHERE pickup IS NOT NULL "
                                   "ORDER BY first_seen DESC LIMIT ?", (n,)).fetchall()
        out = []
        for k, pk in rows:
            pk = json.loads(pk) if pk else {}
            if pk.get("status") not in ("filled", "open", "unchanged"):
                continue
            by, ca = pk.get("by") or "", pk.get("ca") or ""
            if (by and "(" not in by) or (ca and "(" not in ca):
                out.append(k)
        return out

    # ---- matches
    def add_match(self, m, find_key):
        with self.lock:
            self.db.execute("INSERT INTO matches(at,rule_id,find_key,dry_run,would_submit,reason,row) "
                            "VALUES(?,?,?,?,?,?,?)",
                            (m["at"], m["rule_id"], find_key, int(m["dry_run"]), int(m["would_submit"]),
                             m["reason"], json.dumps(m["row"])))

    def would_submits_since(self, since_iso):
        with self.lock:
            rows = self.db.execute("SELECT rule_id, COUNT(*) FROM matches WHERE would_submit=1 AND at>=? "
                                   "GROUP BY rule_id", (since_iso,)).fetchall()
        return dict(rows)

    def recent_matches(self, n=50):
        with self.lock:
            rows = self.db.execute("SELECT at,rule_id,dry_run,would_submit,reason,row FROM matches "
                                   "ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        return [{"at": a, "rule_id": r, "dry_run": bool(d), "would_submit": bool(w), "reason": why,
                 "pairing": json.loads(row).get("pairing")} for a, r, d, w, why, row in rows]

    # ---- rule live flags
    def live_flags(self):
        with self.lock:
            return {r: bool(v) for r, v in self.db.execute("SELECT rule_id, live FROM rule_live")}

    def set_live(self, rule_id, live):
        with self.lock:
            self.db.execute("INSERT INTO rule_live(rule_id,live,changed_at) VALUES(?,?,?) "
                            "ON CONFLICT(rule_id) DO UPDATE SET live=excluded.live, changed_at=excluded.changed_at",
                            (rule_id, int(live), now_iso()))

    def drop_live(self, rule_id):
        with self.lock:
            self.db.execute("DELETE FROM rule_live WHERE rule_id=?", (rule_id,))

    # ---- crew index (0.10.1, Ryan): crew lines of every A330 trip instance, looked up by employee number
    def crew_put(self, key, pairing, date_, end_date, route, crew, checked_at, status, reason=""):
        """Store one read of a trip instance. status 'ok' (crew is the list), 'empty' (FW-0016: the page names no
        pilot yet, as before the award) or 'fail' (reason); 'empty' and 'fail' keep the last good crew. tries counts
        reads since the last good one."""
        with self.lock:
            self.db.execute("BEGIN")
            old = self.db.execute("SELECT crew, tries FROM crew_idx WHERE key=?", (key,)).fetchone()
            tries = 0 if status == "ok" else ((old[1] if old else 0) + 1)
            cj = json.dumps(crew) if status == "ok" else (old[0] if old else None)
            self.db.execute("INSERT INTO crew_idx(key,pairing,date,end_date,route,crew,checked_at,status,reason,tries) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET pairing=excluded.pairing, "
                            "date=excluded.date, end_date=excluded.end_date, route=excluded.route, crew=excluded.crew, "
                            "checked_at=excluded.checked_at, status=excluded.status, reason=excluded.reason, tries=excluded.tries",
                            (key, pairing, date_, end_date, route, cj, checked_at, status, reason, tries))
            if status == "ok":
                self.db.execute("DELETE FROM crew_emp WHERE key=?", (key,))
                for c in crew or []:
                    if c.get("emp") and c.get("name") != "OPEN":
                        self.db.execute("INSERT OR REPLACE INTO crew_emp(emp,key,pos,name) VALUES(?,?,?,?)",
                                        (c["emp"], key, c.get("pos") or "", c.get("name") or ""))
            self.db.execute("COMMIT")

    def crew_rows(self):
        """{key: {key, pairing, date, end_date, route, crew, checked_at, status, reason, tries}}."""
        with self.lock:
            rows = self.db.execute("SELECT key,pairing,date,end_date,route,crew,checked_at,status,reason,tries FROM crew_idx").fetchall()
        out = {}
        for k, p, d, e, r, c, at, st, why, tr in rows:
            out[k] = {"key": k, "pairing": p, "date": d, "end_date": e, "route": r, "crew": json.loads(c) if c else [],
                      "checked_at": at, "status": st, "reason": why or "", "tries": tr}
        return out

    def crew_by_emp(self, emp):
        """[{key, pairing, date, end_date, route, pos, name, checked_at}] for one employee number (status ok)."""
        with self.lock:
            rows = self.db.execute("SELECT i.key,i.pairing,i.date,i.end_date,i.route,e.pos,e.name,i.checked_at FROM crew_emp e "
                                   "JOIN crew_idx i ON i.key=e.key WHERE e.emp=? AND i.status='ok' ORDER BY i.date",
                                   (str(emp),)).fetchall()
        return [{"key": k, "pairing": p, "date": d, "end_date": e, "route": r, "pos": pos, "name": nm, "checked_at": at}
                for k, p, d, e, r, pos, nm, at in rows]

    def crew_fix(self, has_crew, periods=None, today=""):
        """One-shot repair of what was stored before FW-0016 / FW-0017. Returns (names, empties):
        * names: the CKP tag taken out of every stored name (crew_dir, crew_emp, pickers, the crew lines in
          crew_idx, which get ckp: true instead, and the finds history: a row's captain and pot roster, a pickup's
          ca / by), so 'Doe, Ckp Jane' and 'Doe, Jane' are one person and the finds card shows the clean name;
        * empties: an 'ok' read whose crew line names no pilot becomes 'empty' (not counted as read, read again
          once names appear) only when it is a page read before the award: no read of its bid period (periods
          {key: 'YYYY-MM'}, else the date's month) names a pilot, and the trip has not started (date >= today,
          ISO). An awarded period's open-time trips stay read, and a departed trip is not read again for crew
          that can no longer change. has_crew(crew list) decides what names a pilot."""
        from pot import clean_name
        periods = periods or {}
        names = empties = 0

        def clean_by(s):  # 'FO Doe, Ckp Jane (10001); RO Roe, Rick (10002)': each picker on its own
            parts = [clean_name(p) for p in str(s or "").split("; ")]
            return "; ".join(p for p, _ in parts), any(c for _, c in parts)

        with self.lock:
            self.db.execute("BEGIN")
            try:
                for table, key in (("crew_dir", "emp"), ("crew_emp", "rowid"), ("pickers", "emp")):
                    for k, nm in self.db.execute(f"SELECT {key}, name FROM {table}").fetchall():
                        new, ckp = clean_name(nm)
                        if ckp:
                            self.db.execute(f"UPDATE {table} SET name=? WHERE {key}=?", (new, k))
                            names += 1
                for k, row, pk in self.db.execute("SELECT key, row, pickup FROM finds").fetchall():
                    try:
                        r, p = json.loads(row), json.loads(pk) if pk else None
                    except ValueError:
                        continue
                    n0 = names
                    if r.get("captain"):
                        r["captain"], c = clean_name(r["captain"])
                        names += c
                    for x in r.get("crew") or []:
                        if isinstance(x, list) and len(x) > 1:
                            x[1], c = clean_name(x[1])
                            names += c
                    for f in ("ca", "by"):
                        if isinstance(p, dict) and p.get(f):
                            p[f], c = clean_by(p[f])
                            names += c
                    if names != n0:
                        self.db.execute("UPDATE finds SET row=?, pickup=? WHERE key=?",
                                        (json.dumps(r), json.dumps(p) if p is not None else pk, k))
                rows = []
                for k, d, c, st in self.db.execute("SELECT key, date, crew, status FROM crew_idx").fetchall():
                    try:
                        crew = json.loads(c) if c else []
                    except ValueError:
                        continue
                    changed = False
                    for x in crew:
                        new, ckp = clean_name(x.get("name"))
                        if ckp:
                            x["name"], x["ckp"], changed = new, True, True
                            names += 1
                    if changed:
                        self.db.execute("UPDATE crew_idx SET crew=? WHERE key=?", (json.dumps(crew), k))
                    rows.append((k, periods.get(k) or str(d or "")[:7], str(d or ""), crew, st))
                awarded = {p for _, p, _, crew, _ in rows if has_crew(crew)}
                for k, p, d, crew, st in rows:
                    if st == "ok" and not has_crew(crew) and p not in awarded and d >= (today or ""):
                        self.db.execute("UPDATE crew_idx SET status='empty', reason=? WHERE key=?",
                                        ("no crew names on the page (read before the award)", k))
                        empties += 1
            except Exception:
                self.db.execute("ROLLBACK")
                raise
            self.db.execute("COMMIT")
        return names, empties

    # ---- housekeeping
    def prune(self, days=KEEP_DAYS):
        cut = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with self.lock:
            self.db.execute("DELETE FROM matches WHERE at<?", (cut,))
            self.db.execute("DELETE FROM finds WHERE gone_at IS NOT NULL AND gone_at<?", (cut,))
            self.db.execute("DELETE FROM submissions WHERE at<?", (cut,))
            self.db.execute("DELETE FROM picker_log WHERE at<?", ((datetime.now(timezone.utc) - timedelta(days=LOG_KEEP_DAYS)).isoformat(),))
        self._speed_dirty()
