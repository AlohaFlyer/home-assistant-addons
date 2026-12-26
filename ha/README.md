# ha/: Pako HI Home Assistant snapshots (Flight Watcher)

Copies of the Flight Watcher pieces that live in Home Assistant on Pako HI rather than in the app, kept here for
review and history (FW-0036). Nothing in this folder is loaded by Home Assistant or by the app, and the app store
ignores it (no `config.yaml`).

## Pending on Pako (1.8.12): FAR 117 forecast card

Ryan, Dec 26, 2026 (FAR 117 forecast into February for the NAVBLUE bid). Once Flight Watcher 1.8.12 is live, add one card
`{"grid_options": {"columns": "full"}, "type": "custom:flight-watcher-far-forecast-card"}` to view `details` (or a new view
`far117`, title "FAR 117", wherever Ryan picks). It reads `sensor.flight_watcher_far_forecast` (data from Hark, retained MQTT). James's portal gets it on its Schedule tab. Undo:
remove that one card.

## Applied on Pako 2026-11-18 about 08:04 HST (1.7.12): the Details view's data age stamp

Ryan, Nov 17 (approved for 1.7.12): "Replace the two clocks ("updated" and "Last check") with one "data age" stamp. Turn
it amber past 1x the normal interval and red past 2x." `dashboard_flight_watcher.json`, view `details`, Health section:
the tile named "Last check" (`sensor.flight_watcher_last_check`, half width) became `{"grid_options": {"columns": 6},
"mode": "age", "type": "custom:flight-watcher-clock-card"}` in its place (after "FLICA session", before "App version";
keys sorted, as HA stores a card the connector writes): the clock card's "Data age 12 min" stamp alone (a 56 px tile,
one grid row), amber with "stale" past 1x the Watcher's longest check cycle (normal, or hunt while hunting), red with
"very stale" past 2x (the review's meaning of "1x", shipped under Ryan's "Ship it all", his to undo: `flight_watcher/CHANGELOG.md` 1.7.12), "Data age
unknown" with no colour when the last check time is not known, red "Watcher offline" when the app is down. The clock
card's age mode exists only from Flight Watcher 1.7.12, so the live dashboard was changed only at release time, a step
of the go-live with Ryan's yes ("Ship it all"): once Flight Watcher 1.7.18 (which carries 1.7.12 to 1.7.17) was live
(the Watcher started 04:06 HST), Claude applied this edit through the HA connector at about 08:04 HST, in one JSON
patch with the 1.7.14, 1.7.15 and 1.7.17 dashboard edits below, with test guards and optimistic locking (config_hash
`616b0423d2d1e229` before, `93c43f54442a5748` after). Before the patch Pako's dashboard read
`be03a0a48b9df66962e49a86c285921858768f5f97d27fda88288c26a0595435` (the 1.7.11 snapshot, git 2307cce); after it, by
sha256 of the redacted text as in Refresh below, `e322dc0eed2289d10236323e95afec78b4990867c7715eaa22ac936d9caac411`,
the snapshot's sha256 (every edit applied, nothing left to apply on Pako). The snapshot with this edit alone (git
33a4e70) is `7a3b3903c6d9bba5d59d0f059642772852df3ad1fd56a6cecc574c64173da530`; Pako never read it (the four edits
went on together).
Undo: put the tile back (`{"entity": "sensor.flight_watcher_last_check", "grid_options": {"columns": 6}, "name": "Last
check", "type": "tile"}`, git history).

## Applied on Pako 2026-11-18 about 08:04 HST (1.7.14): near misses card

Ryan, Nov 17: "In the open time pot, for each trip hidden by a VAC or blocked day, show what I'd have to drop or swap to
fly it, plus the pay difference." Flight Watcher 1.7.14 adds `sensor.flight_watcher_near_misses` (topic
`flight_watcher/near/state`) and the card `custom:flight-watcher-near-card` (the app deploys it with the others).
`dashboard_flight_watcher.json`, view `watcher`, section "Open time pot / Tradeboard Pickups": right after the pot table
markdown card and before the "Swap ideas" heading, `{"grid_options": {"columns": "full"}, "type":
"custom:flight-watcher-near-card"}` (keys sorted, as HA stores a card the connector writes). The list is folded by
default with its count. The sensor and the card exist only once 1.7.14 is live, so Claude applied this dashboard edit
through the HA connector after the release went live, with Ryan's yes for the go-live (a [DESTRUCTIVE] dashboard
change), in the one 08:04 HST patch (the 1.7.12 section above); Pako's dashboard then read
`e322dc0eed2289d10236323e95afec78b4990867c7715eaa22ac936d9caac411`, the snapshot's sha256. Checked on live data:
`sensor.flight_watcher_near_misses` is 3, and the card rendered in Chromium at 390 px, light and dark, with 3 near
misses and no page errors. The snapshot with the 1.7.12 tile and this card alone (git 54b929e) is
`e95ce9d3b662aad0357c138f355d834928a9abad86a869bc6570283fe9fc19c2`. Undo: remove that one card. No automation changes:
the near misses never push (information only), so the guard's count is unchanged.

## Applied on Pako 2026-11-18 about 08:04 HST (1.7.15): automatic swap ideas on the Swap ideas table

Ryan, Nov 17: "Fill Swap ideas without a manual tap: rank my trips against open pot trips by pay per day. Keep
legality and VAC/blocked rules." Flight Watcher 1.7.15 puts the automatic ideas (`auto: true`) in their own attribute,
`auto_ideas`, on `sensor.flight_watcher_swap_ideas`, with each idea's pay, days and pay per day (`pay`, `pay_days`,
`ppd`, `for_pay`, `for_days`, `for_ppd`, `ppd_gain`) and `auto_count`, `auto_shown`, `auto_more`, `auto_max`, `priced`
on the sensor. `ideas` keeps the marked trips' ideas only, in their 1.7.11 order, so every reader of it (the old Swap
ideas card, the schedule card's swap tags) shows what 1.7.11 showed: until this edit was applied the dashboard
listed no automatic idea at all, never one mixed in with the marked ones. In a month too busy for the sensor's 12 KB
(from 1.7.18) the last marked ideas give up their pay figures before any is left out, so the list keeps the ideas
1.7.11 kept (the six new counts, under 100 bytes, can cost one at most); the table shows "-" for their Pay and Per
day. `dashboard_flight_watcher.json`, view
`watcher`: the Swap ideas markdown card (under its heading) lists `ideas` then `auto_ideas` ("*auto*" beside the trip
given up), adds the Pay and Per day columns and the "N more automatic ideas not shown (the best K by pay per day
are)" line (K the number listed), says "No better-paying swap in the open pot right now" (or how to set a pay rate)
when there is no idea, and its Key explains auto and pay per day. No push changes: the "Flight Watcher swap idea"
automation is triggered by `flight_watcher/event/swap` alone, which never carries an automatic idea. This edit was a
step of the 1.7.15 go-live, not a later one: once the update (1.7.18, which carries 1.7.15) was verified (release step
3), Claude applied it through the HA connector (a dashboard edit, the card's `content` only) in the one 08:04 HST
patch (the 1.7.12 section above); Pako's dashboard then read
`e322dc0eed2289d10236323e95afec78b4990867c7715eaa22ac936d9caac411`, the snapshot's sha256. Live after it:
`sensor.flight_watcher_swap_ideas` is 0 ideas (auto 0, priced). The snapshot with the 1.7.12, 1.7.14 and 1.7.15 edits
alone (git 8b4ed0a) is `6678f813ccdc4a6e2e1ab8837ccddffbd3de6f0c1de874a5cd8a1c48ea9a5cc5`. Undo: the old `content`
from git history.

## Applied on Pako 2026-11-18 about 08:18 HST (1.7.17): Commutable chip in the pot table

Ryan, Nov 17: "Tag pot trips whose report and release times line up with my commutes from KOA and LAS." Flight Watcher
1.7.17 puts `cm` on each row (attribute `pairings`) of `sensor.flight_watcher_pot_count` and
`sensor.flight_watcher_tradeboard_pickups`: the airports the commute check passed both ways from smart.json's
timetables, in its order (`["KOA", "LAS"]`; PWA 26.QQ.2, the customs release PWA 2.19.b). A row with no commutable
airport has no `cm` key. The pot card (the portal's, and the admin's copy) draws the chip itself. The HA Watcher view's
pot table is the `pot_table` macro in `/config/custom_templates/flight_watcher.jinja` on Pako (not in git; the pot
markdown card joins both sensors' `pairings` and calls it), so this took two edits on Pako, both a step of the 1.7.17
go-live with Ryan's yes for them (the macro file and a dashboard edit): the Key line went on with the 1.7.12, 1.7.14
and 1.7.15 edits above in their one 08:04 HST dashboard patch, the macro about 08:18 HST, and the custom templates
were reloaded at 08:19 HST.

1. **The macro** (`flight_watcher.jinja`). Claude added `comm_chip`, exactly this text, at the top level of the file,
   just above `{%- macro pot_table(`. It prints a leading space and bold words ("**Commutable KOA LAS**", not colour
   alone), or nothing; only codes of exactly three capital letters (Home Assistant's `match` test), so nothing in `cm`
   can inject markup:

```jinja
{%- macro comm_chip(p) -%}
{#- 1.7.17: the pot / Tradeboard row's commute tag cm (the airports the Watcher's commute check passed both ways from
    smart.json's timetables, PWA 26.QQ.2), as words: 'Commutable KOA LAS'; nothing without one. Three-letter codes
    only (a text 'KOA/LAS' is read too). -#}
{%- set cm = p.get('cm') if p is mapping else none -%}
{%- set raw = (cm.split('/') if cm is string else (cm if cm is iterable else [])) if cm else [] -%}
{%- set aps = raw | select('string') | select('match', '^[A-Z]{3}$') | unique | list -%}
{%- if aps %} **Commutable {{ aps | join(' ') }}**{% endif -%}
{%- endmacro -%}
```

   The call goes in `pot_table`'s row loop (the `{% for ... in ps %}` over the rows; `p` here is that loop's row
   variable, whatever `pot_table` calls it) as the last thing in the cell that prints the row's Fits / FAR text, before
   that cell's closing `|` and on the same line as that text, so the markdown table row is not split. No import is
   needed (the same file):

```jinja
{{ comm_chip(p) }}
```

   How it was placed on Pako: in `pot_table` the Fits and FAR cells are printed by one loop over `extra.cols`, so the
   call went at the end of that loop's cell expression, gated to the FAR column, right before the cell's closing ` |`
   and on the same line: `{% if k == 'far' %}{{ comm_chip(p) }}{% endif %}`. It prints once per row, in the FAR cell,
   and a row without `cm` is unchanged. The file's sha256 was `03a72865923dd5b2...` before and `8759ee187964c830...`
   after.

2. **The Key** (`dashboard_flight_watcher.json`, view `watcher`, the pot markdown card's `<details>` Key, the snapshot
   has it): in the 08:04 HST patch, this line went in after `- **CBA rest**: legal, but under the 11 h company minimum`:

```markdown
- **Commutable KOA**: you can commute from that airport both ways: 2 scheduled nonstops arriving HNL before report (PWA 26.QQ.2) and 1 nonstop home leaving at least your home gap after release (home_gap_min in your smart.json, 60 min unless set), same day (release 30 min after block-in when clearing customs, PWA 2.19.b), from your smart.json timetables. No chip = not commutable, or not known
```

3. **Reload and check.** Claude reloaded the templates at 08:19 HST (the action
   `homeassistant.reload_custom_templates`; in the UI, Developer Tools > YAML > "Custom Jinja2 templates"). To check
   it, render this in Developer Tools > Template:

```jinja
{%- from 'flight_watcher.jinja' import comm_chip -%}
[{{ comm_chip({'cm': ['KOA', 'LAS']}) }}][{{ comm_chip({'cm': ['KOA']}) }}][{{ comm_chip({'cm': []}) }}][{{ comm_chip({}) }}][{{ comm_chip({'cm': ['<b>x</b>', 'LAS', 'las', 7, none, 'LAS']}) }}][{{ comm_chip({'cm': 'KOA/LAS'}) }}][{{ comm_chip(none) }}]
```

   It must give `[ **Commutable KOA LAS**][ **Commutable KOA**][][][ **Commutable LAS**][ **Commutable KOA LAS**][]`.
   On 2026-11-18, after the 08:19 HST reload, it rendered exactly that. On live data 2 of the 3 pot rows show the bold
   "**Commutable ...**" chip in the FAR cell, next to its Fits / FAR text; a row without `cm` shows nothing new. Pako's
   dashboard reads `e322dc0eed2289d10236323e95afec78b4990867c7715eaa22ac936d9caac411` (by sha256 of the redacted text
   as in Refresh below), the snapshot's sha256: every edit is applied and nothing is left to apply on Pako. The
   snapshot without this Key line (git 66a3099) is the 1.7.15 one above, `6678f813...`.

Undo: remove the `{{ comm_chip(p) }}` call (the macro can stay: unused, it prints nothing) and reload the custom
templates; take the Key line out of the card (git history). On Pako the call is the gated one in step 1: remove the
whole `{% if k == 'far' %}{{ comm_chip(p) }}{% endif %}`. No automation changes: the new pairing push
(`flight_watcher/event/new_pairing`) is unchanged, so the guard's count is unchanged.

## Applied on Pako 2026-11-13 about 05:45 HST (1.7.2, FW-0066): "Flight Watcher pilot upload"

`automations_flight_watcher.yaml` ends with **Flight Watcher pilot upload** (id `1794500000201`), after the van
time one, applied through the HA connector with Ryan's yes for the 1.7.2 rollout, right after 1.7.2 went live (the
event and the command topic exist only from 1.7.2); HA's own text (its key order and wraps) is the snapshot's. Triggered by `flight_watcher/event/pilot_upload`
only (never a pilot's prefix: only the admin's Watcher sends it), it pushes the payload's `title` ("James uploaded the
December 2026 pairings package") and `message` to `notify.mobile_app_ryans_iphone` and
`notify.mobile_app_ryans_iphone_16`, `interruption-level: time-sensitive` (not critical), tag
`flight_watcher_upload_<id>`, url `/flight-watcher/settings`, with one button for a file used at once (`state` live:
Remove, `FLIGHT_WATCHER_UPLOAD_REMOVE|<id>`) or two for a held copy (Approve `FLIGHT_WATCHER_UPLOAD_APPROVE|<id>`, Reject
`FLIGHT_WATCHER_UPLOAD_REJECT|<id>`). The same automation handles the buttons (`mobile_app_notification_action`, its
condition on the `FLIGHT_WATCHER_UPLOAD_` prefix, Ryan's own: the re-arm and recall-miss pattern) and publishes
`{"id": <id>, "action": approve | reject | remove}` to `flight_watcher/upload/decide`, the admin-only command Ryan's
Watcher takes. The guard passes and counts it (`python3 ha/check_push_isolation.py`: 23 automations with the Nov 12 ask-Hark one, 3
notification-action handlers, 0 offenders). Undo: delete the automation (its id above); Ryan's Settings uploads card still has the buttons.

## Applied on Pako 2026-11-13 about 05:47 HST (1.7.2): van alert settings

Ryan, Nov 12: "I like the layover card. Can you add a tick box to turn on the van time alerts and also add van time
alert settings in the form of sliders in the settings tab?" Flight Watcher 1.7.2 adds `switch.flight_watcher_van_alerts`
(the layover card's "Van alerts" tick box sets it too), `number.flight_watcher_van_alert_first` (5 to 120 min, step 5)
and `number.flight_watcher_van_alert_second` (0 to 60 min, 0 is no second alert); Ryan's Watcher only.
`dashboard_flight_watcher.json`, view `settings`: after the Monthly files uploads card, a "Van time alerts" heading
(`mdi:van-passenger`), a tile for the switch ("Van alerts") and a tile for each number ("First alert", "Second alert (0
is off)") with the `numeric-input` slider feature, each `grid_options` columns full (keys sorted, as HA stores a card
the connector writes). These entities exist only once 1.7.2 is live, so Claude applied this dashboard edit through the
HA connector right after 1.7.2 went live (a JSON patch after the uploads card, guarded by a test of that card); the
dashboard then matched the snapshot by sha256 of the redacted text (below). Undo: remove those four cards.

## Applied on Pako 2026-11-12 about 02:20 HST: "Ready to update" asks Hark (Ryan, Nov 12)

Ryan: "When I click ready to update I want you to trigger hark without my help. Get the info and bring it back
automatically." Before this the button opened Hark's project page and Ryan typed "ready" there.

1. **Flight Watcher ready to update (ask Hark)** (id `1794500000301`), before the pilot upload one in
   `automations_flight_watcher.yaml` (HA appended it last on Pako). Run by the button (`automation.trigger`) or a
   publish to `flight_watcher/hark/ready_to_update` (Ryan's prefix). `mode: restart`. It waits up to 30 min for
   `sensor.hark_working_flight` with `release_updated` true and a `last_updated` after the tap, then pushes Ryan's two
   iPhones (time-sensitive, tag `flight_watcher_hark_update`): "Hark updated <flight>" with Hark's `release_name`,
   or, since Nov 13 (Ryan's pick of Hark's wording), "Release not updated: <flight>", "Message Hark ready. Tap to open
   Hark." with a link to Hark's project (redacted here; it was "Hark has not updated <flight> yet"). Two templates stay on
   purpose: `wait_template` (it must see a write after the tap, which `wait_for_trigger` on the attribute cannot
   tell from Hark's routine refresh) and the `wait.completed` check. The guard passes.
2. **Dashboard** `flight-watcher`, view `flight`: the button is "Ready to update" with `tap_action`
   `perform-action` `automation.trigger` on that automation; the markdown card says "(it asks Hark for you)" and
   shows "Asked Hark at HH:MM HST: waiting" or ": updated HH:MM" for 3 h after a tap (from the automation's
   `last_triggered`). The layover card's "Update with Hark" chip still opens Hark's page (its `update_url`).
3. **Hark's side** (bus ASK `m_01M77V1DWJ3MYFKDGX0NEZC3QN`, answered Nov 12 04:10 HST, Ryan's decision with Hark):
   Hark does not poll and has no webhook. Its daily planner (08:00 HST) sets two one-shot fills per leg, 60 and 30 min
   before departure (the second skips when the first landed within 45 min), and it fills on demand when Ryan messages
   it "ready". So a tap waits for the next fill; the 30 min push tells Ryan to message Hark when none landed. A PingID
   approval, if Outlook asks for one, stays Ryan's tap.

Undo: put the button's `tap_action` back to the url (Hark's project page, git history) and delete the automation.

## Applied on Pako 2026-11-12 about 23:58 HST (1.7.1, FW-0072): "Flight Watcher van time"

`automations_flight_watcher.yaml` has **Flight Watcher van time** (id `1794426120072`) after the bid calendar one
(the van from the pairings package's VAN when it gives one, else Hark's working flight: the Watcher decides, the
automation only pushes). Triggered by `flight_watcher/event/van` only (never a pilot's prefix; the event is not
retained, so adding it pushed nothing old), it sends the payload's `title` and `message` as a critical push (sound
`default`, tag `flight_watcher_van_<minutes>`) to `notify.mobile_app_ryans_iphone` and
`notify.mobile_app_ryans_iphone_16`, exactly like "Flight Watcher charter". HA wrote its sound keys sorted, `volume:
1` and its own description wrap; the snapshot has HA's text. Undo: delete it (its id above).

Not in the snapshot: **Flight Watcher van time (temporary, FW-0072)** (id `1794429970349`), made Nov 11 with Ryan's yes
for that night's Sydney van. Its two pushes went out at 22:10 and 22:30 HST to both iPhones (traces checked, no
error). It was disabled so the van was never pushed twice, and
deleted 2026-11-13 about 06:00 HST with Ryan's yes. The guard passes (`python3 ha/check_push_isolation.py`).

## Applied on Pako 2026-11-11 (1.7.1): bid calendar, new pairing text, layover card

Applied through the HA connector with Ryan's [DESTRUCTIVE] yes once 1.7.1 was live, and checked on 2026-11-12 (read
only) by sha256 of the redacted text as in Refresh below:

1. **Flight Watcher bid calendar** (id `1794426120070`, FW-0070), appended at the end of `/config/automations.yaml`.
   Triggered by `flight_watcher/event/bid_calendar` only (never `flight_watcher_<pilot>/...`), it sends the
   payload's `title` and `message` as a critical push (sound `default`, tag `flight_watcher_bid_calendar_<key>`) to
   `notify.mobile_app_ryans_iphone` and `notify.mobile_app_ryans_iphone_16`, exactly like "Flight Watcher charter".
   HA wrote its sound keys sorted and `volume: 1`; the snapshot now has HA's text. Undo: delete it (its id above).
2. **Flight Watcher new pairing** push text (FW-0042, show only, Ryan Nov 11): the `msg` variable both iPhone pushes
   use ends with three lines from the event payload, each left out when blank: `Commute: <comm>` (with
   `(<comm_why>)` when it is 60 characters or less), `Value: <value>` and (1.7.1, FW-0042 part 2) the find's 98 h in
   672 h tag, its `month_rule` part ("Fits 672 (97:59)", "Over 98/672 (98:01)", "672 ? (block not read)") or else
   one made from `b672` / `b672_ok`. Its trigger, conditions, targets, sound and title are unchanged: nothing is
   silenced and no one else is pushed (`tests/test_fw171_b672.py`; the push guard passes). Rendered on Pako with a
   sample payload as "Commute: KOA/ITO (rpt 08:00)", "Value: 4617", "Fits 672 (92:55)". HA folded the template's
   long lines at other places; the snapshot now has HA's text (the same YAML value). Undo: the message without its
   last parts (the snapshot's git history).
3. **Layover card** (FW-0072): `dashboard_flight_watcher.json`, view `flight` (Working Flight), whose one section
   was one card (until Nov 12, below), `{"type": "custom:flight-watcher-layover-card", "grid_options": {"columns": "full"}, "update_url":
   <Hark's project page, redacted here>}` in place of the markdown card and the "Ready to update?" button grid. Undo:
   the connector's edits backup of the dashboard (or the two cards from git history).

The 23 automations here match Pako's 23 Flight Watcher automations in file order, sha256 of the redacted text of the
23 items `0a7ff0d9f8aac055fef0b2a41350e9cb657896bbca1e04759bc48ce543dcc8c4` (read 2026-11-13 06:2x HST, after 1.7.2 went
live, the pilot upload automation was added, the "Ready to update" push wording changed and the temporary van one was
deleted). The dashboard snapshot matches Pako's `/config/.storage/lovelace.flight_watcher`, sha256
`e322dc0eed2289d10236323e95afec78b4990867c7715eaa22ac936d9caac411` (5 views: Watcher, Working Flight, Details,
Recall/O75, Settings; read 2026-11-18 about 08:04 HST, right after the one patch of the edits above: the 1.7.12 Details
tile, the 1.7.14 near misses card, the 1.7.15 Swap ideas table, the 1.7.17 pot table's Commutable Key line). Before
that patch Pako read `be03a0a48b9df66962e49a86c285921858768f5f97d27fda88288c26a0595435` (read 2026-11-14 about 17:20
HST and again 2026-11-18 before the patch, with the van alert settings tiles, the Working Flight view, the pilot lookup
row and the Pilots cards below).

**Changed on Pako 2026-11-14 about 17:15 HST (1.7.8, Ryan's yes "all of it"):** once 1.7.8 was live, Claude put the
Pilots card on the dashboard through the HA connector (a JSON patch guarded by tests of the neighbouring cards): the
Settings view gets `{"type": "custom:flight-watcher-pilotdb-card"}` right above the Tickets heading (browse mode: search,
records, notes, held rows, daily copies), and the Watcher view gets `{"follow": true, "type":
"custom:flight-watcher-pilotdb-card"}` right under the pilot card (the record and notes of the pilot it shows), each
`grid_options` columns full. The card draws itself only for a Home Assistant admin on Ryan's copy. Undo: remove the
two cards.

**Changed on Pako 2026-11-14 about 15:39 HST (Ryan: "make the pilot name field much wider so I can see what I am
typing ... make it work good on iphone ipad and mac"):** in the Watcher view's finds section the two buttons ("Scan
FLICA now", "Update schedules") sit side by side, each `grid_options` columns 12, and the pilot lookup card has a row
of its own under them (columns 24, which HA caps at the section's width). The box was 5 of 12 columns beside the
buttons; now it is 269 px on an iPhone, 643 px on an iPad and about 570 px on a Mac. Claude made the edit through the
HA connector; 1.7.8 shortens the box's placeholder for the admin to
"Last name, first name or emp #" so the whole hint shows on an iPhone. Undo: the three cards' old order and columns
(4, 5, 3) from git history.

**Changed on Pako 2026-11-13 about 08:30 HST (Ryan: "Layover card only"):** once the 1.7.2 loader made the layover
card show on his phone (FW-0072 closed), the Working Flight view showed the flight twice: the Nov 12 stand-in markdown
card, the big "Ready to update" button, then the layover card. Claude removed the first two cards through the HA
connector (a JSON patch guarded by tests of all three card types); the view's one section now holds the layover card
alone. Its "Update with Hark" chip opens Hark's project for "ready"; Hark fills the release 60 and 30 min before each
departure anyway. The "Flight Watcher ready to update (ask Hark)" automation stays (MQTT
`flight_watcher/hark/ready_to_update` still runs it). Undo: put the two cards back from git history.

**Changed on Pako 2026-11-12 about 03:30 HST (Ryan: "Gin code should be on its own line so it doesn't get cut
off"):** the Working Flight markdown card shows `GIN dep` and `GIN arr` as the label and place, then the code alone
on the next line (`rsplit(': ', 1)` of Hark's text, `<br>`, the code in backticks). Undo: the two lines from git
history.

**Changed on Pako 2026-11-12 about 22:55 HST (Ryan, in Sydney: "My flight page is not working ... Please get it
going"):** his phone showed "Configuration error" where the layover card should be. The card's code and his data were
fine (it renders in Chromium with his live sensors, no error): the phone app kept a page open from before 1.7.1, so
the loader had never imported the card the dashboard now asked for. Claude put the built-in markdown card (the
Working Flight template from before 1.7.1) and the "Ready to update?" button back at the top of the view, above the
layover card, so the page shows the flight with no custom card at all; HA stored those two cards with sorted keys.
The fix for the cause is the 1.7.2 loader (`cards.py` LOADER_JS: it reads the card list again when the page comes
back to the screen and every 5 min). The dashboard matched Pako by sha256 of the redacted text after it (and again with the
van alert settings tiles, above). Undo: remove
the first two cards of the view's section (the layover card stays).

**Changed on Pako 2026-11-13 about 05:47 HST (1.7.2): the loader resource URL.** The one dashboard resource was
`/local/flight-watcher-loader.js` with no version, and HA serves `/local/` with a 31-day cache, so a phone kept the old
loader. Once 1.7.2 was live (it writes the new loader on start), Claude changed the resource URL to
`/local/flight-watcher-loader.js?v=1.7.2` through the HA connector (not before: a phone would then have cached the old
loader under the new URL). Ryan confirmed on his phone that the layover card shows (FW-0072 closed). Undo: the URL
without `?v=`.

**Changed on Pako 2026-11-11 by Ryan (the weather view removed):** Ryan deleted the Aviation Wx view (path `wx`) from
his dashboard `flight-watcher`; its other five views are as they were. Nothing else was removed:
`packages/flight_watcher_wx.yaml`, its sensors and its helpers stay on Pako and here. With the view gone the dashboard
snapshot has no Windy map left (see the last line).

**Applied on Pako 2026-11-10 (James's HA page retired):** James uses the pilot portal (FW-0061) and his HA user is
gone, so the `flight-watcher-james` dashboard and his seven HA helpers (`input_number.flight_watcher_james_*` federal
and state tax, longevity year, month offset; `input_text.flight_watcher_james_*` ER trips, picker search;
`input_boolean.flight_watcher_james_show_vac_trips`) were deleted through the HA connector, and "Flight Watcher
dashboard month reset" now resets Ryan's month offset only. The portal never read those helpers (its prefs are the
Watcher's own `/data/james/prefs.json`). `dashboard_flight_watcher_james.json` is removed from this folder; the
sections below that mention it are history. Undo: restore the edits backups (dashboard, automation, seven helpers)
with `ha_manage_backup(scope="edits", action="restore")`.

**Snapshot refreshed 2026-11-06 about 13:50 HST** (Settings tab: "Settings" heading relabeled "Credentials" on both
dashboards; Ryan's gets a "Monthly PDFs" heading and the 1.4.5 upload card above Tickets, Ryan only). Both dashboards
were checked against Pako by sha256 of the redacted text; the automations are unchanged since the 09:30 HST refresh and
the wx package since 2026-11-05.

**Automations refreshed 2026-11-06 about 16:45 HST** (1.4.6): "Flight Watcher recall miss alert" now sends a MISSED row
as a critical push titled "RECALL ALERT: missed ..." (sound `default`, `critical: 1`, `volume: 1`; anything else
time-sensitive), and the new "Flight Watcher Hark CCR alert" (`flight_watcher/event/recall_hark_alert`, time-sensitive,
Ryan's phones only) is live. Both were applied through the Home Assistant connector, and the 19 automations here match
Pako by sha256 of the redacted text.

**Applied on Pako 2026-11-06 about 20:30 HST (1.4.7, FW-0064):** "Flight Watcher request decided" (id `1793941354206`)
says "Seen on your FLICA schedule ... (a crew-to-crew trade)" for a `sched:` key instead of "Filed ...". The 19
automations here match Pako by sha256 of the redacted text.

## Applied on Pako 2026-11-08 (1.4.9, FW-0067): Working Flight views

A **Working Flight** view (path `flight`, icon `mdi:airplane-takeoff`) sits at index 2 of both dashboards (Watcher, Aviation
Wx, Working Flight, Details, Recall/O75, Settings), one markdown card each:

- `flight-watcher` (Ryan): reads `sensor.hark_working_flight` (Hark writes it over HA REST every 30 min: live status, gates,
  tail, MEL, NOTAM, GIN, release link) when it covers the same pairing as `sensor.flight_watcher_working_flight`, else the
  Watcher's sensor (1.4.9, from Ryan's own FLICA pairings, retained over MQTT, so it survives an HA restart while Hark's REST
  state does not). A **Ready to update?** button opens Ryan's Hark project (redacted here) to send "ready".
- `flight-watcher-james`: reads only `sensor.flight_watcher_james_working_flight` (his own schedule); no Hark data and no
  button. The view's `visible` list is James's and Ryan's, like his other views.

Both templates use `.get()` on the attributes, so a missing field never logs a template warning. Applied through the HA
connector (JSON patch at `/views/2`, with a `test` on the Details path first); HA stores the inserted view with sorted keys.
Undo: remove `/views/2` from each dashboard.

## Applied on Pako 2026-11-07 about 13:35 HST (1.4.8, FW-0066)

Edits 1 and 2 below were applied through the HA connector once 1.4.8 was live (`flight-watcher` 13:34,
`flight-watcher-james` 13:38 HST). Both dashboard snapshots here match Pako by sha256 of the redacted text. Undo: give
the two cards of edit 1 back the `user` visibility condition and rename the heading "Monthly PDFs"; delete the two
cards edit 2 inserted. Item 3 is still open. Items 4 and 5 were applied on Pako 2026-11-07 about 15:15 HST
(Ryan's yes): `configuration.yaml` backed up to `configuration.yaml.bak-20261107-fw0066`, both edits made, config
check valid, HA restarted.

Who the card reaches (read on Pako 2026-11-07): `flight-watcher` is `require_admin: true`, so only HA admins open it;
all five views of `flight-watcher-james` (Settings included) are `visible` to James's and Ryan's user ids only. So
after edits 1 and 2 the uploads card serves Ryan, the other HA admins and James, not every HA user: the non-admin
household users (four, a guest login among them) can open `flight-watcher-james` but see none of its views.

1. `flight-watcher` (Ryan's, `lovelace.flight_watcher`), view `settings`, section 0: the heading card "Monthly PDFs"
   (icon `mdi:file-upload-outline`) is renamed **"Monthly files"** and loses its `visibility` (the `user` condition
   naming Ryan's user id); the `custom:flight-watcher-uploads-card` right after it loses the same `visibility`. The
   divider (`markdown` "---"), the Tickets heading and the tickets card keep theirs. (The dashboard itself stays
   `require_admin: true`, so on it the card meets admins only.)
2. `flight-watcher-james` (`lovelace.flight_watcher_james`), view `settings`, section 0: after
   `custom:flight-watcher-settings-card-james` (Credentials) and before the divider, insert
   `{"type": "heading", "heading": "Monthly files", "icon": "mdi:file-upload-outline"}` and
   `{"type": "custom:flight-watcher-uploads-card-james", "grid_options": {"columns": "full"}}`, with no visibility
   condition (James is not an admin: his card reads `sensor.flight_watcher_james_uploads` and sends chunks to
   `flight_watcher_james/upload/chunk`). The view's own `visible` list (James, Ryan) stays as it is.
3. Open question for Ryan, not applied (still open): should the other household users upload too? That
   means adding their user ids to the `visible` list of the `flight-watcher-james` Settings view (they would then also
   see James's Credentials card there, which shows his FLICA username), or a separate view or dashboard for the
   uploads card alone. A separate [DESTRUCTIVE] edit; recommended: leave as is.
4. Applied 2026-11-07 (`/config/configuration.yaml`, then an HA restart): `recorder: exclude: entities:` add
   `sensor.flight_watcher_pilot_schedule` and `sensor.flight_watcher_james_pilot_schedule`. A pilot lookup's payload
   carries the looked-up pilot's contact (not retained in MQTT since the review fix), and a small payload (a "loading"
   or "no data" reply) is under the recorder's 16 KB attribute limit, so without this each lookup's contact stays in
   `home-assistant_v2.db` for `purge_keep_days` (3 on Pako). Nothing reads these sensors' history.
5. Applied 2026-11-07 (`/config/configuration.yaml`, then an HA restart): each chunk is a `call_service` event of about 256 KiB,
   and the recorder logs "Event data for call_service exceed maximum size of 32768 bytes" at WARNING for every one
   (about 10 for a 1.7 MB award, about 130 for 25 MB) and stores `{}` for it. Recommended: under the existing
   `logger:` add
   `filters: {homeassistant.components.recorder.db_schema: ["Event data for call_service exceed maximum size"]}`,
   which only silences that line. (`recorder: exclude: event_types: [call_service]` also stops the warnings and the
   one small last chunk being stored, but drops every service call from history and from the logbook's "triggered
   by" context.)

| File | Live copy on Pako |
|:--|:--|
| `automations_flight_watcher.yaml` | `/config/automations.yaml`: the automations whose alias starts with "Flight Watcher" (or that mention `flight_watcher`), in file order (read 2026-11-13 06:2x HST: 23, all on Pako; the temporary van automation was deleted that morning) |
| `dashboard_flight_watcher.json` | `/config/.storage/lovelace.flight_watcher` (dashboard `flight-watcher`) |
| `packages/flight_watcher_wx.yaml` | `/config/packages/flight_watcher_wx.yaml` |
| `check_push_isolation.py` | the push-isolation guard (below) |
| `pilots.json` | none: who the guard knows (admin `ryan`, pilots `["james"]`), their notify targets and action prefixes (1.5.0) |
| `sounds/flight-watcher-buzzer.wav` | `/config/www/flight-watcher-buzzer.wav` (`/local/`), the FW-0054 new-pairing buzzer; `sounds/make_buzzer.py` regenerates it byte for byte |

## Rules

- These are snapshots. The live copies are changed through the Home Assistant connector (automation and dashboard
  tools) or the HA UI, never by hand-editing `.storage`. Refresh the snapshot in the same PR as any related change.
- Redacted before commit: webhook ids (`'<redacted>'`, quoted or not on Pako), email addresses (`<redacted-email>`), Google Drive / Docs
  URLs (`<redacted-drive-url>`), Hark project links (`<redacted-hark-url>`), the Windy map's lat/lon (`<redacted>`), any token,
  password or API key (`'<redacted>'`), phone numbers (`<redacted-phone>`). No crew names or employee numbers.
- HA user ids and the IMAP config entry id are placeholders since the Nov 7 history cleanup: Ryan's user id is
  `00000000000000000000000000000001`, James's `00000000000000000000000000000002`, the config entry id 26 zeros. The
  sha256 check applies the same mapping to Pako's text. Never copy these files over Pako without putting the real ids back.
- Kept on purpose (opaque, not secrets): automation ids.

## Refresh

1. Read Pako only: the Pako HI Shell connector (`read_file`, or `bash` printing to stdout) or the HA connector's
   get-automation and get-dashboard tools. Never write on Pako to take a snapshot.
2. Automations: every top-level item of `/config/automations.yaml` whose alias starts with "Flight Watcher" or whose
   text mentions `flight_watcher` / `flight-watcher`. Keep Home Assistant's text as it is, apply the redactions,
   keep the 3-line header comment.
3. Dashboards: load the `.storage` JSON, redact its strings, write `json.dumps(obj, indent=2, ensure_ascii=False)`
   plus a newline. Add `dashboard_flight_watcher_<name>.json` for each second pilot's dashboard.
4. Package: copy and redact.
5. Verify: sha256 of the redacted text on Pako equals the file here; grep the diff for `@`, `drive.google`,
   `docs.google`, `webhook_id`, `token`, `password`; then run the guard and the tests:

       python3 ha/check_push_isolation.py
       cd flight_watcher && python -m pytest -q

## Push-isolation guard

`python3 ha/check_push_isolation.py [file] [--no-yaml] [--pilots=pilots.json]` checks the automations snapshot
(FW-0038: each pilot's Watcher pushes only that pilot's phones). Exit 0 with a one-line summary when clean, 1 with one
`OFFENDER` line per problem, 2 with one line naming the file when the automations file, the pilots file or
`flight_watcher/roles.py` cannot be read (the guard reads them when it runs, not at import, so `--pilots=<file>` works
while the default `ha/pilots.json` is broken). It uses PyYAML when installed, else a small built-in reader
(`--no-yaml` forces it).

- 1.5.0 (FW-0063): the pilots come from `ha/pilots.json` (admin `ryan`, pilots `["james"]`, each one's notify
  targets and action prefixes); add a pilot there when it joins the app's `pilots` option, no code change. An id is
  a pilot's when it starts with `flight_watcher_<name>` (the longest known name wins: `jane_doe` before `jane`),
  Ryan's when its first word is one of the app's reserved words (`flight_watcher/roles.py` `RESERVED`), and an
  unknown pilot's otherwise, which is an offender.
- Ryan's notify targets: `notify.mobile_app_ryans_iphone_16`, `notify.mobile_app_ryans_iphone`,
  `notify.mobile_app_ryan_macbook`. A target `pilots.json` gives a pilot is that pilot's. A notify target it gives to
  nobody is an offender (1.5.0, fail closed: with several pilots the guard cannot tell whose phone it is), so list
  each pilot's targets there before an automation pushes them.
- Triggered by `flight_watcher_james/...` or a `*.flight_watcher_james_*` entity: never a Ryan target, nor another
  pilot's; when it pushes, its conditions and actions read only James's topics and entities (1.5.0: reading Ryan's
  or another pilot's schedule into James's push is an offender).
- Triggered only by `flight_watcher/...` or Ryan's `*.flight_watcher_*` entities: Ryan targets only, or none; when it
  pushes, it reads no pilot's topics or entities (1.5.0).
  Neutral triggers (time, webhook, IMAP) that push must push one pilot and read only that pilot's data (an automation
  that reads several pilots' data and pushes is an offender).
- Pilot names in `pilots.json` follow the app's rule (`roles.NAME_RE`: 1 to 32 lowercase letters and digits, single
  underscores between words); any other name is exit 2.
- `<prefix>/event/ticket_fixed` pushing Ryan: needs a condition on `reporter == 'ryan'`.
- `mobile_app_notification_action` handlers filter on their own pilot's action prefixes only (Ryan `RECALL_`,
  `FLIGHT_WATCHER_`; James `JRECALL_`, `FLIGHT_WATCHER_JAMES_`), and pushes carry only the receiving pilot's.

Tests: `flight_watcher/tests/test_push_isolation.py` (the real snapshot passes; synthetic crossings fail).

- The Windy iframe coordinates were redacted in the dashboard snapshots (`lat=<redacted>`, `lon=<redacted>`): town-level home location stays out of git. Since Nov 11 (the wx view removed) no dashboard here has the map; redact them again if one comes back.
