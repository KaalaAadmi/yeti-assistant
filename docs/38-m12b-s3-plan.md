# M12b session 3 plan: loose ends, lights, routines

**Goal:** close the web-restyle loose ends, then lights (brightness, colour, white) and routines in
core, web and phone. Fake Home Assistant only.

**Spec:** `docs/37-m12b-s3-lights-routines.md`, `31-m12b-plan.md` session 3, App flows "Lights,
colours and routines", PRD "Who approves what" and the two Home rows.

Each step: failing test, code, mutation check, Ponytail review of the staged diff, commit, push.
Screens also get a screenshot in `docs/design/built/`.

## Where the spec says who approves a routine
- PRD, Home/Routines: "A routine that touches only the person's own room is theirs to save; one
  that touches shared rooms goes to Approvals."
- App flows, steps 3 and 4: own room, "tapping Save with Face ID is the approval"; shared, Arnav or
  a `house_routines` grantee.
- Silent: a partner's routine on a light in Arnav's room she may enter. Taken as Arnav's thing
  (PRD table), so Arnav approves (category `arnav`). Question filed.

## Part A
1. `yeti/masking.py`: `mask(row: dict, author_id, viewer: User) -> dict`. Another person's
   `private` turn: `input_text` and `reply_text` become "Private request", `tool_calls` becomes
   `[]`, `masked: True`. Used by `GET /v1/history` and `GET /v1/conversations/{id}` (and the list's
   `first_message` if it can show another's). Tests: Arnav reading Marco masked; Marco reading own;
   non-private unchanged; the function alone. Both apps show it with the private style.
2. Q51, Q52 ANSWERED. "Where the spec overrides the pictures" in `DESIGN.md`. Superpowers and
   Ponytail rules in `AGENTS.md` section 4. Commit Arnav's re-exported docs as they are.
3. Phone: remove Media's "Waiting for approval"; expired approval shows "Expired at", no Approve;
   find the flaky suite's cause.
4. Rerun the four SQL tests.

## Part B
5. **`light_set` in the connector** (the one choke point for chat, buttons, routines, approvals).
   - Args: `name` or `area`, and at least one of `brightness` int 0..100, `color` from a fixed
     list of CSS names, `temperature` int 2000..6500 K. `color` and `temperature` not together.
     Any other key is refused (there is no `transition` slot in HA's light intent: question filed).
   - Targets are looked up with `domain: light`; none, or any non-light, is refused.
   - Room privacy is the existing `may_control`. Fake HA gains `color`, `temperature`,
     `brightness_pct`. `/v1/home/actions` gains `color`, `temperature`; `brightness` 0 stays 0.
     `DeviceOut` gains `brightness` (percent or null). Button actions are logged.
   - Tests: ranges and types, Marco against Arnav's bedroom (button and chat), lock/garage/alarm
     by name, area and extra `domain`, unlock/open/disarm never reachable.
6. **Light screen, web** (`/home` light panel) then **phone** (`light.tsx`): on/off, brightness,
   swatches, warm-to-cool, "make a routine with this light".
7. **Routines core** (`yeti/home_routines.py`, migration 25: `home_routines`,
   `home_routine_runs`).
   - Definition: `name`, `trigger` (`time`, `sun`, `zone`, `wake`, `leave_by`, `calendar`),
     `days`, `steps` (light on/off/set, switch on/off, scene; optional `at` HH:MM),
     `only_if_home`. Nothing else is a valid step.
   - Scope: `own` when every target is in a room `private_to` the person; else `house`.
   - **Save** = an approval (`server: routines`, `tool: save_routine`) whose action holds the whole
     definition, so approval binds to content. Own: approver is the person, and the app signs it at
     once with passkey or device key. House: approver is Arnav, area `house_routines`. Partner or
     other on someone's private room: that is the owner's (`arnav`). The existing decision route is
     the only way to approve, so chat and Discord cannot.
   - Routes: `GET/POST /v1/home/routines`, `PATCH/DELETE /v1/home/routines/{id}`,
     `POST .../{id}/run` (`/v1/routines` is already mornings settings).
8. **Scheduler:** in the worker's minute tick. Claim `(routine, key)` once. Runs as its owner
   through `home.call`, so privacy and role are rechecked at run time; an `own` routine whose
   target stopped being its person's is skipped. A time more than 2 minutes late is recorded
   skipped. Each run is a `routine` turn with its tool calls, so History shows it.
9. **Chat tools** (same pattern as lists and reminders): list, propose, pause, run, delete. No
   save tool.
10. **Routines screens, web then phone:** list with on/off, editor (when, do, only if), waiting
    house routines, Run now, Delete.
11. PROGRESS, QUESTIONS, HOME-TESTS. Final review and report.

## Review Focus
- A routine edited while its approval waits must not activate the new text.
- A light moved to another room, or a room made private, after approval.
- Two workers or a restart must not run one routine twice.
- A removed or demoted person's routines must stop.
- A crafted `light_set` with `area` of a private room, or `domain: ["lock"]`.

## Amendments from the advisor review (they override the text above)
- **Mask** also when `data_class` is missing: it is only written when a turn finishes.
- **Approver** for a private room is that room's person (`private_to`), whoever asked. Someone
  else's private room mixed with other rooms is refused. One function decides scope and approver for
  the route and the chat tool. The action's `user_id` is set by core. At execution the scope is
  recomputed and must still match. The approval summary is rendered from the definition.
  `routines` joins `ROLE_SERVERS`, `SERVER_CATEGORY`, `area_of`.
- **PATCH** changes `enabled` only. An edit is a new approval with the routine's id; the old
  version runs until then.
- **Scenes**, and devices with no known room, are always `house`.
- **Later steps** are claimed by (routine, start date, step index), so they survive a restart and
  belong to the start day. `only_if_home` is judged once, at the start. Pausing, editing or deleting
  drops the unrun steps.
- Claim keys: date (time, sun, wake, leave-by), location event id (zone), event id and start
  (calendar). Zone uses the person's own location only. "Last person leaves" is left out (P1,
  vacuum). Nothing before a routine was saved or enabled is recorded as skipped.
- **light_set:** `domain: ["light"]` is accepted, any other domain refused; only listed keys go to
  HA. The fake accepts colour and temperature and reports only brightness, as the real fixture does.
- Sunrise and sunset: stdlib calculation from `home_lat`/`home_lon`.

## Second review: fade and run rules (also override the text above)
- A light step with a brightness takes `over_minutes`. The level is computed from elapsed time on each
  minute tick (a missed tick or restart corrects itself), from the level the light had, never below 1.
  Colour or temperature go with the first change only. A person's change ends the fade, as do pause,
  edit and delete. Room access is rechecked each tick. A fade more than 2 minutes past its end is dropped.
- Steps name one exact device; an ambiguous name is refused.
- A later step more than 2 minutes late is skipped, like a start.
- The first step's claim decides for the whole occurrence; time and sun keys are the start time.
- Run turns are `personal`, and the memory summariser leaves `routine` conversations alone.
- A removed person's routines are deleted with their things, after 7 days.

## After the reviews
- Migration 26 keeps the rule that approved a routine (`category`); a run must match it.
- A change to a deleted routine saves nothing; a paused one stays paused.
- A run's History turn says how it went, and "(demo data)" on the fake house.
- A trigger seen late is only blamed on downtime when it is a time or the sun.

## Review Focus owners
| Failure | Test | Step |
|---|---|---|
| Edit while approval waits | `test_approval_activates_exactly_what_was_shown` | 7 |
| Light moved or room made private | `test_a_run_rechecks_the_room` | 8 |
| Two workers, restart | `test_one_occurrence_runs_once`, `test_a_later_step_survives_a_restart` | 8 |
| Removed or demoted person | `test_a_demoted_persons_routine_stops` | 8 |
| Crafted `light_set` | `test_light_set_refuses_crafted_requests` | 5 |
