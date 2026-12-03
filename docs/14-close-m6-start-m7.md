# Session prompt: close milestone 6, start milestone 7

Start the session as `AGENTS.md` section 4 says: `git pull`, then read `AGENTS.md`,
`docs/QUESTIONS.md` and the last entry of `docs/PROGRESS.md`. I've re-exported the spec (Technical
design, Data model, Connectors and API), so read the current files in `docs/`. Milestone 6 is on
`m6-reminders` and isn't merged. This prompt has three parts. Do them in order.

## Git (done by me before this session)

- I made `KaalaAadmi/yeti-assistant` **private**.
- I scanned the whole history with `gitleaks detect` (result below).
- I pushed `main` and `m6-reminders`.

From now on, push each branch when you commit, so the home laptop can pull it. Never force-push
`main`.

<!-- Arnav: paste the gitleaks result here (it should say "no leaks found"). -->

## My work-laptop results for milestone 6

<!-- Arnav: paste your results here: the core, web and discord tests, and a live run with core,
     the worker, Valkey and the web app open:
     - a reminder one minute ahead arrives as a toast;
     - a timer fires;
     - you add to the shared list as Marco;
     - you delete from it as Marco and Arnav gets the approval.
     Paste any errors exactly. -->
Tests Pass successfully

## Part A: close milestone 6 (small commits on `m6-reminders`)

1. **Fix anything** that failed in my results above.
2. **The webhook path.** Your plan and the Connectors spec say `POST /v1/webhooks/ha`. The milestone
   6 home-test step in PROGRESS.md says `/v1/location/ha`.
   - Make the code, the README, PROGRESS.md and the test all use `/v1/webhooks/ha`.
   - Write the exact Home Assistant `rest_command` and automation YAML into the README, for one
     zone, enter and leave. The YAML must use `!secret` for the token, never the token itself.
3. **The one-second tick.**
   - **Measure** what it costs:
     - run the worker for 30 minutes;
     - report how many rows `procrastinate_jobs` and `procrastinate_events` gain;
     - report whether finished jobs are deleted.
   - **Make sure finished `tick` jobs never pile up.** Use Procrastinate's delete option for
     successful jobs, or a periodic cleanup.
   - **Keep the sweep design.** It's accepted, and the TRD now describes it.
   - **If the measured load is silly,** say so and propose a fix. For example: reminders every
     10 seconds, and timers every second from Valkey.
4. **Q32, deleting your own things.**
   - **Keep what you built** for reminders (cancel is a soft status) and personal lists.
   - **Memories and personal notes are different.** Deleting them is permanent. When the request
     comes through chat, voice or Discord, it's an `own` approval on that person's device: a voice
     match or a message isn't proof of who's asking. In their own signed-in app screen, it acts at
     once.
   - Check that's what happens today, and fix it if not. Tests for both paths.
5. **Q33, deleting from the app.** Allow approvals with no chat turn behind them.
   - A new migration lets `approvals.turn_id` be null. It's in the Data model now.
   - Then add delete to the web app's Lists and Reminders screens:
     - a shared-list delete from the app makes the same `shared_lists` approval;
     - your own items act at once.
   - Check every place that reads `approvals.turn_id` copes with a null.
6. **Q34:** answered. `appendonly yes` for Valkey goes into milestone 13's compose. Mark it
   ANSWERED.
7. **`skills`.** Your notes say both "created in milestone 6" and "still not created". Say which is
   true. If it was created, list it as done. If not, leave it for the milestone that needs it.
8. **The three Part A re-runs.** Run them with `--only` against the work laptop's gateway, if
   tokens allow. Otherwise they stay on the home list.
9. **Spec changes.** The spec now has:
   - the sweep (TRD "Scheduling");
   - the bearer-secret webhook (Connectors);
   - the milestone 6 as-built schema (`reminders.list_id`, `location_events_once`,
     `users.purged_at`, nullable `approvals.turn_id`).

   Check the index columns I wrote for `location_events_once` against your migration, and list
   anything that still differs.
10. **Merge.** Merge `m6-reminders` into `main` once my results pass and this part's tests are green.
    Then push `main`.

## Part B: milestone 7, home control (branch `m7-home`)

"Done when" is in `AGENTS.md` section 3: "turn off the living room lights" works against the fake
house and, with `home-assistant` live, against the exposed devices only. Read these in full first:
- the PRD's role table (who may control which devices) and "Who approves what";
- the TRD's Home Assistant sections;
- the Data model's `rooms` (with `private_to`);
- the `home` tool server;
- `GET /v1/home/rooms` and `POST /v1/home/actions`;
- `QUESTIONS.md` Q18 (locks and alarms).

Write the plan as `docs/15-m7-plan.md` first, then build it.

1. **The Device control URL only.** Home Assistant is reached only through `/api/mcp/assist` (from
   prompt 2), never the REST or WebSocket API.
   - Its tools are HA's own intents (`HassTurnOn`, `HassTurnOff`, `HassLightSet`, `GetLiveContext`
     and so on).
   - It sees only the entities exposed to Assist. If Arnav didn't expose it, YETI can't touch it.
   - Wrap those intents in the `home` tool server: `list_rooms`, `get_state`, `lights_on`,
     `lights_off`, `set_scene` and plugs.
2. **Rooms.** `rooms` comes from Home Assistant's areas (`ha_area_id`), refreshed by a worker task.
   - `private_to` marks a room as one person's, for example Arnav's bedroom. Arnav sets it on a Rooms
     section of the People or Settings screen.
   - Only that person (and nobody else, by role) controls or reads devices in a private room.
   - Shared rooms follow the PRD role table:
     - owner and partner: the whole shared house;
     - flatmates: shared lights and plugs;
     - guests: nothing until voice and room presence exist.
   - The rule is code in `policy`, before the model sees the tool list, and it's tested.
3. **Scenes and scripts.** A scene, or an HA script exposed to Assist, counts as a device in its
   area. A script with no area is owner-only. This is also how room-by-room vacuuming will work
   later (P1): Arnav makes one HA script per room set and exposes it. Don't build vacuuming now.
4. **Locks, alarms, garage.** Keep Q18 exactly: `policy.HOME_RULES`, with the domain and service
   learned from `GetLiveContext`, and failing closed on an unknown service.
5. **The fake house.**
   - Extend it so it has areas, a private bedroom, a scene, a script and plugs.
   - Fake answers say "(demo data)".
   - `home-assistant` in `CONNECTORS_LIVE` is allowed to write in development (AGENTS.md), so at
     home the real exposed devices respond.
6. **API and web.**
   - `GET /v1/home/rooms` lists the devices the person may control, room by room.
   - `POST /v1/home/actions` runs one action through the same gate as chat.
   - A web app Home screen shows rooms, devices with their state, and on/off. Live state refreshes
     on a short poll or an event. Your choice; say which.
7. **Results only from HA.** After an action, YETI says it's done only when Home Assistant
   confirmed it. If HA reports a failure or doesn't confirm, YETI says so. Never "Done" on hope.
8. **Eval cases** for the main agent:
   - "turn off the living room lights";
   - a flatmate trying Arnav's bedroom light (refused);
   - a scene;
   - "is the hall light on?" (read);
   - unlock (refused);
   - lock (approval);
   - a device that isn't exposed ("I can't reach that");
   - voice (a two-sentence spoken reply).

Tests, at least these:
- private rooms through chat, API and Discord;
- the flatmate, partner and guest rules;
- not-exposed means not offered;
- the HA failure path;
- the lock and alarm pairs still hold;
- the Home screen shows only what the person may control.

End with the 8-part report. Push `m7-home`. Under "To test at home", include:
- `home-assistant` live: "turn off the living room lights" on a real exposed device;
- the Tapo bulb;
- a flatmate refused on the bedroom light;
- the Home screen on the personal laptop.
