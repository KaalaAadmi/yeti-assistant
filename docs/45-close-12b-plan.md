# Plan: close 12b's P0 gaps (prompt 45)

Starting commit `4c62bfd`. Native execution, tests first, one reviewer and a Ponytail review per part.

## Part A: invented fields impossible

- [ ] **A1 schema test of the fake** (`core/tests/test_fake_core.py`): call every route `fake_core.py`
  serves and validate each JSON body against core's OpenAPI schema for that route, with
  `additionalProperties: false` added to every object schema that lists properties. It fails on
  today's fake (the invented `brief` fields).
- [ ] **A2 response models** for every route that returns a bare `dict` or `list[dict]`: healthz,
  challenges and passkey options (`extra="allow"`: WebAuthn's own shape), media (search, request,
  requests, downloads, space), office week and days, list items, home actions, home people, room
  privacy and access, memories delete, push token, notice test, Discord and webhook routes.
  `TodayOut.brief` and `office_week` become models. Chat's `done` event gets a `ChatDone` model.
  A test walks the OpenAPI and fails on any 2xx JSON response with no properties (the dev-only
  routine runner is the one exception).
- [ ] **A3** regenerate `packages/api-client`; delete the apps' hand-written response types
  (phone `TodayData`, web `weekOf`, and the rest grep finds).
- [ ] **A4 typed fixtures**: every response fixture in web and phone tests is typed from
  `components["schemas"]`, so an invented field fails `tsc`. Fix `fake_core.py` to core's shapes.

## Part B

- [ ] **a. brief**: `gather` stores `weather` (now and the day) in the brief; `leave_tick` holds the
  plan's legs (with leave-by) and the running-late state (10 minutes, so it expires by itself);
  `today_of` lays both into `brief`. Legs, leave-by and running late show only while today is
  planned `office`. Both Today screens. Tests: `test_day`, `test_commute` with the fakes.
- [ ] **b. phone notices**: `LiveProvider` lets `InAppNotices` hear events. One test per kind:
  reminder, timer, running late, approval (and media, reminder request, as the web's toast).
- [ ] **c. phone Reminders and Lists**: place, Places group, repeating mark. `ListOut.place` (from the
  list's shop reminder), shown in both apps.
- [ ] **d. sources**: web tools return `(title, url)`; the turn stores them (migration 30), `done` and
  `TurnRecord` carry them, a masked turn drops them. Chips and tappable `http(s)` links in both
  apps, opening in the browser.
- [ ] **e. web day off**: "Mark a day off" on Today.
- [ ] **room "private to" on the phone**, same route and rule as the web.
- [ ] Undo twice makes one approval; the purge takes the name out of a waiting Undo; the phone's
  today and tomorrow are Europe/Dublin dates (test 00:30 IST).

## Part C

- [ ] Real-core screenshots (web `shoot.mjs`, phone Maestro against `apps/web/e2e/dev_core.py`, seeded
  with a brief, legs, running late and a turn with sources from a scripted model).
- [ ] `QUESTIONS.md` (Q75 to Q89 ANSWERED), `DESIGN.md` section 11 (leave-by widget waived),
  `HOME-TESTS.md`, `PROGRESS.md`, the field-level section 11 table.
- [ ] Merge only if no P0 row is missing from an app.
