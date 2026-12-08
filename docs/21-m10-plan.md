# Milestone 10 plan: mornings and office days

Branch `m10-mornings`, from `main` after M9 closed. The prompt is `docs/20-close-m9-start-m10.md`
Part B. Done when (AGENTS.md section 3): each routine runs on its schedule against fake data,
marked "(demo data)", and with `weather` and `tfi` live it gives real times.

This is two sessions. Session 1 builds steps 1 to 8 and the evals. Google Calendar (step 9) is
session 2. Each step below ends in a commit that passes `uv run pytest` and `ruff`.

## What already exists, and what that changes

| Found in the code | Consequence |
| --- | --- |
| `HOUSE = ZoneInfo("Europe/Dublin")` in `reminders.py` and `chat.py`, with `wall_to_utc` helpers | One new `clock.py` owns the zone and the helpers. The two copies keep working and are not touched. |
| `Reminders(clock=...)` is already injectable | `Clock` is the same idea: a callable returning an aware UTC `datetime`. |
| Procrastinate `SCHEDULE` in `jobs.py`: `tick` runs every second, `claim` is compare-and-set | One `routine_tick` job runs every minute and asks `Routines.due(now)`. A restart loses nothing because a routine is a row. Two workers cannot both fire: `routine_runs` has a unique index on `(routine_id, for_day)`. |
| `Delivery.place()` fires on zone events from `location.record` | The office zone arrival reuses the same webhook path and marks the day. |
| `/v1/webhooks/ha` takes `{person, zone, event, at}` only | A new body, `PhoneSignal`, on `/v1/webhooks/ha/phone`. Same bearer secret. Core never sees an SSID. |
| `live.emit(user_ids, event)` per person; `Notifier` is a log line | `routine.notice` goes through `live.emit` and `Notifier.push`. |
| Discord bot is a client of core, with no outbound path from core | Core needs a way to DM. See "Discord DM" below. |
| `tfi` and `miniflux` are in `connectors/registry.CATALOGUE` and `credentials.py` | Nothing to add to the catalogue. `weather` is a `settings_url` connector. |
| `settings.py` has `home_lat`, `home_lon`, `tfi_stop_ids`, `met_eireann_forecast_url` | Add `met_eireann_warnings_url`, `tfi_realtime_url`, `tfi_static_url`, `miniflux` comes from the item. |
| No `routines`, `routine_runs`, `office_days`, `state_transitions` tables | One migration, `20250101000017_mornings.sql`. |

New dependencies, both checked in this session: `holidays` (Irish bank holidays, knows 26 December
and the October bank holiday) and `gtfs-realtime-bindings` (the protobuf decoder).

## Decisions

1. **One clock.** `yeti/clock.py`: `Clock = Callable[[], datetime]`, `DUBLIN`, `local(now)`,
   `at_local(day, hh, mm)` (a wall time in Dublin to UTC, the "gap" and "fold" rules of
   `reminders.py` reused), and `FixedClock` for tests. Every routine function takes `now`, never
   reads the wall clock itself. Principle: **make the time an input**.
2. **Routines are rows, not code paths.** `routines(user_id, name, schedule, enabled, config)` as
   in the Data model, with `UNIQUE (user_id, name)`. The Data model says `name UNIQUE`, which
   cannot hold one row per person, so that is a spec change to make. Defaults live in one
   `DEFAULTS` dict in `routines.py`. A person with no row gets defaults, and only the owner's are
   `enabled` by default (the prompt says only Arnav's are on).
3. **Fire once.** `routine_runs` gets `for_day date` and a unique index
   `(routine_id, for_day)`. A run inserts first (`ON CONFLICT DO NOTHING RETURNING`), and sends only
   if it won. Test with two workers and a restart. For per-event routines (reminders at leave-by
   minus 10) the key is `(routine_id, for_day)` for the `leave_reminders` routine and the two
   reminders are marked in the run's `output`, claimed with `jsonb_set` compare-and-set.
4. **Wake state is a pure function plus a store.** `wake.py` has `step(state, signal, now, cfg) ->
   (state, reason) | None` with no I/O, so every transition is a table-driven test. The store
   (Valkey `wake:<user>` and a `state_transitions` row) is a thin shell around it.
5. **Leave-by is a pure function.** `commute.py` takes a list of bus times, a list of Luas times and
   the legs, and returns a `Plan(leave_by, luas, bus, source)`. No network inside. The TFI
   connector gives it the times.
6. **The brief is data first.** `brief.py` gathers weather, warning, calendar, leave-by, count,
   reminders and headlines in parallel into one `BriefData`. A template turns it into text. yeti-fast
   rewrites the template from the same data inside a fence, and a check refuses any time (`\d\d:\d\d`)
   or event title that is not in the data. If the model fails or is refused, the template text is
   sent. Principle: **the model does the voice, never the facts**.
7. **Discord DM.** Core cannot reach Discord. The smallest thing that works: core writes the DM to a
   table (`outbox`, `kind='discord_dm'`) and the bot polls `GET /v1/discord/outbox` with its service
   token and acks with `POST`. Claim is compare-and-set, so it is sent once. The bot change is
   small (about 30 lines). Chosen over a Discord REST call from core, because core would then need
   the bot token and the owner has kept the token in the bot only (README, Discord section). That
   is one recorded question, Q39.
8. **Taint.** Headlines from Miniflux are fenced like web text, and the brief marks the turn as
   having read outside content. The brief has no write tools, so the taint rule only matters for
   the night-before chat answer that follows. A `news` result sets `read_web` on the stored brief
   turn so M9's rule applies to the follow-up chat.
9. **Dev route.** `POST /v1/dev/routines/{name}/run` with optional `{at, user}`, 404 unless
   `settings.dev_login_enabled`. It calls the same `Routines.run(name, user, now)` the job calls, so
   there is one code path.

## Data (migration 17)

```sql
ALTER TABLE office_days DROP CONSTRAINT ...;  -- planned and actual allow 'off'
CREATE TABLE routines (...)  -- per the Data model, plus UNIQUE (user_id, name)
ALTER TABLE routine_runs ADD COLUMN for_day date;
CREATE UNIQUE INDEX routine_runs_once ON routine_runs (routine_id, for_day) WHERE for_day IS NOT NULL;
CREATE TABLE state_transitions (...)  -- per the Data model
CREATE TABLE office_days (...)        -- per the Data model, planned/actual allow 'off'
CREATE TABLE tfi_trips (...)          -- the filtered timetable: trip, stop, route, arrival secs, service
CREATE TABLE tfi_calendar (...)       -- which service runs on which date
CREATE TABLE outbox (...)             -- discord_dm: id, user_id, kind, body, created_at, sent_at
```

`office_days` stores a date and two words. No times, no Wi-Fi names. `state_transitions.reason` is a
JSON list of signal names such as `["charging_off","focus_off"]`, never a value. There is a test
that scans a recorded transition for any string from the fake SSID.

`tfi_trips` is the "tables stay small" rule: the weekly job streams the zip, keeps only
`stop_times` rows for `tfi_stop_ids`, and the trips and routes they belong to.

## Connectors, each with a fake

| Connector | Live | Fake |
| --- | --- | --- |
| `weather` | `GET {forecast}?lat=..;long=..` XML, coordinates rounded to 2 decimals, 30 minute cache, `User-Agent`, credit "Met Éireann". Warnings JSON filtered to Dublin by region name. | A canned forecast and one warning, "(demo data)". |
| `tfi` | `GTFS-R v2 TripUpdates` over HTTP with `x-api-key`, decoded with the protobuf bindings. Static zip weekly. | A small timetable and a feed that can be set to late, cancelled or down. |
| `news` | Miniflux `GET /v1/entries?status=unread&category_id=..&limit=5`. | Five canned headlines, one with an injection. |
| `calendar` | Session 2 (Google). | A shared calendar with three events for the day. |

**TFI polling rule.** `Tfi.live(now, window)` returns the cached feed if it is under 60 seconds old.
The routine job calls it only inside `[leave_by - 90 min, arrival]`. Outside that window only the
on-demand tool calls it, and it still obeys the 60 second cache. Test: 100 calls in a minute make
one request.

**Leave-by algorithm** (`commute.plan`), working backwards from `target = 10:15`:

1. `office_at = target`. A bus is usable if `bus_arrival_at_stop + walk_bus_to_office <= target`.
   Take the latest such bus. Bus times come from live updates if present, else the timetable.
2. `change_deadline = bus_departure_at_change_stop - walk_luas_to_bus`. Take the latest Luas
   arrival at the change stop that is `<= change_deadline`.
3. `luas_board_time` is that Luas's departure from Goldenbridge.
4. `leave_by = luas_board_time - walk_home_to_luas - buffer`.
5. If a later bus misses the 10:15 target but a Luas still connects, say so in `note`.

Fallbacks, in order: live feed down gives timetable and `source="timetable"` ("(timetable, not
live)"); no timetable gives `config.typical_minutes` and `source="estimated"` ("(estimated)"). The
fixture test covers a normal run, a missed connection (the Luas is late so the bus is gone, and the
plan picks the earlier Luas), the feed down and the timetable missing.

The commute legs in config (Arnav's results): board `Goldenbridge (Red Line)`, change
`Abbey Street (Red Line)`, buses `38D, 38A, 38`, bus stop off `Damastown IBM`, walks 5, 6 and 5
minutes. The stop ids are ids in `tfi_stop_ids`, resolved by the weekly job from the stop names, so
the config holds names a person can read.

**Luas live updates.** The prompt says to report if Luas has no live updates. `Tfi.live` records
which route types it saw in the last feed, and `GET /v1/dev/tfi` (dev only) shows the counts. The
home test step is "run it and read the Luas count".

## Wake state (Phase 0)

The spec names no states in text (the diagram is not in the export). The prompt gives the logic, so
the five are: `asleep`, `stirring`, `up`, `back_asleep`, `away`. `away` is for "left the Home zone
and not coming back this morning", so the re-wake and the reminders stop. This is a recorded spec
question (Q40), and the names are in one tuple in `wake.py`.

| From | Signal | To |
| --- | --- | --- |
| asleep | `charging_off`, or `focus_off`, or `im_up`, or `first_message` | stirring |
| stirring | 15 min with no `charging_on` and no `focus_on` | up |
| stirring | `charging_on` or `focus_on` | asleep |
| up | `charging_on` or `focus_on` within 90 min of Up | back_asleep |
| back_asleep | `charging_off`, `focus_off`, `im_up`, `first_message` | stirring |
| any | left Home zone | away |
| away, up | local midnight | asleep |

`im_up` and `first_message` go straight to `up` (the person said so). Thresholds (15, 90) come from
config. Home Wi-Fi yes/no is a modifier: a charging or Focus signal while not on the home Wi-Fi is
ignored (the phone is somewhere else), and `reason` records `"wifi_home"` or `"wifi_away"`, never
the name. The 15 minute step is a deadline, not a timer: `wake.step` is called with `now` by the
`routine_tick`, so a restart does not lose it.

**Re-wake on office days only:** if the plan for today is `office` and the state is not `up` at
`leave_by - 30 min`, send one `routine.notice` (once, claimed in `routine_runs.output`).

## Office days

- `plan_day(date, office|home|off)` and `office_week()` tools. Both act on the asker only. A guest
  has neither. A tool call naming another person is refused with the standard "not allowed" text.
- `actual` is set to `office` by the office zone arrival (in `zone_changed`), to `home` at 19:00 when
  no office arrival happened and the day was in the Home zone or on the home Wi-Fi, and otherwise by
  asking "Office today, sir?" (Office / Home / Off) at 19:00.
- A bank holiday is written as `off` for planned and actual by the night-before job, for the next 14
  days, using `holidays.Ireland()`.
- Week is Monday to Sunday in Dublin time. Count is `actual = 'office'` in the week. A day marked
  `off` is not counted and not asked about. Test the count around Sunday midnight, in both zones'
  clock changes.

## The night-before check-in (21:30, Sunday to Thursday)

`night_checkin` runs for tomorrow's date. It skips (writing `routine_runs.status='skipped'` with a
reason) when tomorrow is planned, `off`, a Saturday or Sunday, or a bank holiday. Otherwise it builds
the question from tomorrow's calendar and the week's count, and sends:

- a `routine.notice` event (`kind: "night_checkin"`, `day`, `question`, `buttons: ["office","home"]`);
- an outbox DM for Discord, whose reply goes through chat, where `plan_day` is a tool;
- a `Notifier.push` log line.

An answer from the web buttons is `PUT /v1/office-days/{date}`. At 23:00 the same job's second
phase finds the day unplanned and writes nothing. The morning brief sees "unplanned" and asks.

## Late mornings

Every 2 minutes between `leave_by - 90 min` and the target, `leave_by` is recomputed. Reminders go
at `leave_by - 10` and `leave_by`, once each, and are skipped if the last location event is not the
Home zone. Running late: `now + 60 min (if not up yet: wake + 60) + journey > 10:15` sends one
`routine.notice` with the two buttons "Go in" and "Work from home" and the text "Go in and join the
10:30 from the bus, or work from home?". The Work from home answer is the same `PUT` with `home`.

## Brief and Today

`GET /v1/today` returns `{brief, leave_by, office_week: {done, target}, reminders, shopping_open}`
for the caller. The brief is the stored text of today's `routine_runs.output`, so reading it never
re-runs it. `POST /v1/today/brief` asks for it ("brief me"), which runs once for the day
(the unique index) and returns the stored one on later calls. The web app gets a `Today` screen and
a "Mornings" section in Settings. A "(demo data)" suffix is added whenever any connector in
`BriefData.fakes` is true.

## Order of work and commits

1. Clock, dev route, migration 17, `Routines` store and `GET`/`PATCH /v1/routines`. Tests: both DST
   changes, own-only, dev route 404 in production.
2. Office days: store, tools, routes, bank holidays, week count.
3. `weather` and its fake. `news` and its fake. `calendar` fake.
4. `tfi`: timetable loader, GTFS-R decoder, fake, 60 second cache, `commute.plan`. Tests.
5. Wake state and the phone-signal webhook, plus README Home Assistant YAML.
6. Night-before check-in and the outbox, plus the bot's small change.
7. Leave-by job, reminders, late-morning question.
8. Brief, template, model path, `GET /v1/today`, web Today screen and Settings section.
9. Evals (six cases).
10. PROGRESS, README, `.env.example`, push.
11. Session 2: Google Calendar.

## Tests (named in the prompt, plus the ones this plan adds)

- Both DST changes (spring forward 29 March 2026, fall back 25 October 2026): routines fire at the
  local time, once.
- Leave-by on a fixture: normal, missed connection, feed down, timetable missing.
- At most one live poll a minute.
- Each phone signal moves the wake state, including Back asleep.
- Re-wake on office days only.
- Each routine fires once with two workers and after a restart.
- A bank holiday is skipped.
- The week count around Sunday midnight.
- The template brief when the model is down; the model path is refused if it invents a time.
- Discord DM only for the brief, never a channel post.
- No cross-person reads (`GET /v1/routines`, `office-days`, `today`, the tools).
- No SSID anywhere: the webhook body has no SSID field, and a body with one is rejected.

## Risks

- **Luas may have no live updates.** Then leave-by uses the timetable for Luas and live for the bus.
  The home test reports it.
- **A phone signal storm** (charging toggles). `step` is idempotent, and a transition to the same
  state writes nothing.
- **The bot change** is the one cross-repo-in-spirit edit. It is small and has its own tests.
- **Time zones in tests.** Every test passes `now` in UTC and checks the local rendering.
