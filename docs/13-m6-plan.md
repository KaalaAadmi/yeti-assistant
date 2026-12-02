# Milestone 6 plan: reminders, timers and shopping lists

Branch `m6-reminders`. Written before the code, as prompt 12 asks. Differences from the spec are
marked **Differs**. The same list goes to "Spec changes to make" in the final report.

## The shape, in one paragraph

A second process, the Procrastinate worker, runs five periodic jobs. The one that matters is a
`tick` that runs every second and calls `fire_due`. `fire_due` looks for timers and reminders that
are due and *claims* each one with a compare-and-set before it delivers it. The claim is the
delivery record, the way `ApprovalStore.claim` is for approvals. A job that runs twice, or on two
workers, finds the claim already taken and does nothing. Core never defers jobs. It only writes rows
and Valkey keys that the worker finds.

**Differs.** The TRD says "reminders are Procrastinate jobs at their due time". I use one periodic
sweep instead of one job per reminder. Reason: a per-reminder job has to be rescheduled on every
edit, snooze, cancel and removal, and lost or doubled when it isn't. The sweep reads the one source
of truth, the row. The cost is up to one second of lateness for a reminder and none for a timer's
claim. (Guess, to measure: one job row a second. Procrastinate deletes finished ones.)

## Pieces and where they live

| Piece | File | Notes |
|---|---|---|
| Migration: Procrastinate's own schema | `migrations/..10_procrastinate.sql` | `procrastinate schema --read`, pinned to the installed version. AGENTS.md says plain SQL through dbmate only. |
| Migration: M6 tables | `migrations/..11_reminders_lists.sql` | `reminders` (+ `list_id`), `lists`, `list_items`, `skills` (the Data model says M6), unique index on `location_events`, `users.purged_at`. |
| Reminders | `yeti/reminders.py` | `ReminderStore` (Pg and Memory), `Reminders` service, `next_due()` for `rrule`. |
| Timers | `yeti/timers.py` | `timer:<id>` key and a `timers` sorted set in Valkey; Memory twin for tests. |
| Delivery | `yeti/delivery.py` | `Delivery.reminder_due`, `timer_done`. One `Notifier` protocol; `LogNotifier` is the "push" until milestone 12. |
| Lists | `yeti/lists.py` | `ListStore` (Pg and Memory), `Lists` service. |
| Chat tools | `yeti/daily.py` | `Daily` bundle and `reminder_tools`, `list_tools`. `chat.py` only calls them. |
| Jobs | `yeti/jobs.py` | `make_jobs(dsn, ctx, connector=None)` builds the Procrastinate app and the five tasks. |
| Worker process | `yeti/worker.py` | `python -m yeti.worker`. Builds the same stores as core. Replaces `workers.py`. |
| Removal | `yeti/removal.py` | `remove`, `restore`, `purge_due`, the `export_link` seam. |
| Webhook | `main.py` | `POST /v1/webhooks/ha`, dev `POST /v1/dev/zone`. |
| Web | `Toasts.tsx`, `Reminders.tsx`, `Lists.tsx`, People changes | Vitest for each. |

## Decisions

**Reminder kinds.** One table, three shapes, checked in code:
- *At a time:* `due_at`.
- *Repeating:* `due_at` is the next run and `rrule` holds `DTSTART:<local time>` plus `RRULE:...`.
  The DTSTART is a naive Europe/Dublin wall-clock time, so "every Sunday 09:00" stays 09:00 across
  daylight saving. `next_due()` asks `dateutil.rrule` for the next local time and converts it with
  `zoneinfo`. A wall time that doesn't exist (the spring gap) lands an hour later. **Guess.** Tested.
- *By place:* `zone` and `zone_event`, no `due_at`. It fires from a zone event, not the clock.
  A repeating place reminder is refused. A place reminder always has one owner.

**Claiming.** `claim(id, status, due_at, to_status, to_due_at)` is one `UPDATE ... WHERE status = $
AND due_at = $ RETURNING`. A one-off goes `scheduled` to `delivered`. A repeater keeps `scheduled`
and moves `due_at` to the next run. Snooze sets `status = 'snoozed'` and a new `due_at`. Delivery is
**at most once**. If the worker dies between the claim and the event, the reminder is in the app's
list as delivered and not done. That is the backstop the prompt asks for ("missed stays in the
app"). It is never delivered twice.

**Timers.** Valkey, as the spec says. `timer:<id>` holds the JSON. The sorted set `timers` holds
`id` scored by the due time. The claim is `ZREM`, which returns 1 to exactly one caller. A restart
of core changes nothing because core isn't the one that fires them. A restart of the worker
changes nothing because the state is in Valkey. A fired timer also gets a `delivered` reminder row
(`Timer: pasta`) so a missed one stays in the Reminders list. **Assumption:** Valkey keeps its data
across a restart. The compose for the box turns on `appendonly` in milestone 13. Say so there.

**For other people.** `person` = a name: row with `owner_id` = them, `created_by` = asker and
`status = 'pending_accept'`. Nothing fires. They get a `reminder.requested` event and accept or
decline in the app. `person` = "house" or "everyone": `owner_id` null, scheduled at once, delivered
to every active non-guest. Setting one for yourself is `scheduled` at once.

**Delivery.** `reminder.due` and `timer.done` go through `Live.emit` to the owner's channel only
(or each house member's). Private text is never put anywhere shared: the Discord bot only follows
`request.status` for its own request, and the chat tools take a `quiet` flag that Discord sets. Under
`quiet` a list or a reminder is described without its text ("You have 3 reminders. The details are in
the app."). That is code, not only a prompt line. `Notifier.push` logs the id and kind, never the text.

**Place reminders.** `POST /v1/webhooks/ha` takes `{person, zone, event, at?}`. It finds the person,
inserts into `location_events` with `ON CONFLICT DO NOTHING`, and fires reminders **only if the row
was new**. That makes a retried webhook harmless. It is the atomic record for place reminders.
- **Auth. Differs from "signed" if read as an HMAC.** A shared secret in `Authorization: Bearer`,
  compared with `hmac.compare_digest`, the way the Discord service token is. HA's `rest_command`
  can't compute an HMAC. The route is off (404) until `HA_WEBHOOK_SECRET` is set.
- **Dev simulator.** `POST /v1/dev/zone` acts as the dev-login person, only where
  `dev_login_enabled`. It calls the same function, with `source = 'dev_simulator'`.
- **Retention.** `purge_location` runs daily at 03:30 and deletes events older than 90 days.
- **Sharing.** Unchanged code; I add a test that events written through the webhook still show only
  since the grant.

**Lists.** Tables as in the Data model. One shared list, "Shopping", is created on start. A person's
own lists are created when they first add to one by name (`personal: true`). Tools on the `lists`
server: `add_item`, `list_items`, `mark_done`, plus `remove_item` and `delete_list`.
- Adding and ticking never ask.
- `remove_item` and `delete_list` on a **shared** list raise `NeedsApproval` with category
  `shared_house` and area `shared_lists`. Arnav, or someone he granted `shared_lists`, approves.
  `policy.SERVER_CATEGORY` and `area_of` learn about `lists`. The executor runs the stored action.
- On a **personal** list the same two act at once. **Question for Arnav:** the PRD table says
  "delete your own reminders" is an `own` approval, but prompt 12 names only shared lists. I follow
  the prompt. Cancelling a reminder only sets `status = 'cancelled'`, it deletes no row.
- **Shop reminder:** a place reminder with `list_id`. On arriving it fires only when the list has
  open items, and stays `scheduled` so it fires on each visit. The text is built from the open items.
- Web: add and tick only. A delete from the app would need an approval with no turn behind it
  (`approvals.turn_id` is NOT NULL), so deleting is by chat. **Differs** from "Everyone (by list)".

**Procrastinate.** The worker runs `python -m yeti.worker`, not the `procrastinate` CLI. The CLI
wants a module-level `App`, and ours needs settings and stores at construction. Five periodic tasks:

| Task | Cron (6 fields) | Does |
|---|---|---|
| `tick` | every second | `fire_due`: timers, then reminders |
| `scan_vault` | every 30 s | `vault.scan()` and `vault_memory.sync` (moved from `workers.py`) |
| `close_conversations` | every 60 s | `closer.run_once` (moved) |
| `purge_location` | daily 03:30 | 90-day deletion |
| `purge_removed` | hourly | the 7-day deletion |

Each has a `queueing_lock` so a slow run can't pile up behind itself. `concurrency=4` so a slow vault
scan can't hold up `tick`. `core` stops running `workers.py` and no longer scans the vault itself.
Core still writes through `vault.index_path` when it saves a note. The worker builds its stores
with the same `build_brain` core uses.

**The 7-day deletion.**
- *At once:* `users.removed_at = now()`. Every user query already filters `removed_at IS NULL`, so
  the person can't sign in, chat or be recalled. The reminder sweep skips reminders and timers of
  anyone removed. Nothing else is touched.
- *Differs from today's code:* `remove_person` no longer anonymises, drops devices or grants, or
  calls `forget_person` at once. That would make undo impossible. All of it moves to the purge.
- *Undo:* `POST /v1/people/{id}/restore` clears `removed_at`. `GET /v1/people/removed` lists who is
  waiting, with the date the deletion happens. People shows them with an Undo button.
- *After 7 days:* `purge_removed` deletes the Hindsight bank, their personal household notes, their
  reminders, personal lists, location events and shares, then drops devices and grants, anonymises
  the row and sets `purged_at`. Every step is safe to repeat. `purged_at` stops it running again. If
  Hindsight is down it doesn't set `purged_at`, logs, and tries again an hour later.
- *Export:* `removal.export_link(person)` returns `None`. It is the seam. Production sign-in fills it.
  (Authentik disable is the same: milestone 13.)

## Order of work (small commits)

1. This plan.
2. Migrations, dependencies, `HA_WEBHOOK_SECRET`.
3. Reminders: store, rules, `next_due`, tests (every kind, restart, DST, snooze, `pending_accept`).
4. Timers: Valkey store, tests (fires once, survives a "restart", cancel).
5. Delivery and the reminder and timer routes, with the events.
6. Webhook, dev simulator, retention, sharing test.
7. Lists, policy and executor, approval test.
8. Chat tools, prompt, eval cases.
9. Procrastinate: `jobs.py`, `worker.py`, move the old loop, README.
10. Removal and restore.
11. Web: toasts, Reminders, Lists, People.
12. Docs: QUESTIONS, PROGRESS, spec changes.

## Tests I will write (names, so they can be checked)

Every kind fires once for the right person (fake clock) · each kind fires after a restart without
firing twice · DST for a repeater · snooze · `pending_accept` · a place reminder from a simulated
zone event · the shop reminder · private text never reaching a shared channel · shared-list delete
approval · 7-day deletion and undo · a retried webhook fires nothing twice · two workers racing on
one reminder · the worker's task table and one real run through Procrastinate's in-memory connector.
