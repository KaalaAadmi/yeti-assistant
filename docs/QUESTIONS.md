# Questions

Open questions for Arnav. Newest last.

## Prompt 2 (credentials)

1. **Prompt 1 code is missing.** ANSWERED (03-foundations): prompt 2's skeleton stands. Part B builds the rest of prompt 1 on it.
2. **Spec paths.** ANSWERED: `AGENTS.md` now names the flat files in `docs/`. No renaming.
3. **Email approval setting.** ANSWERED: `email.require_approval` stays a constructor argument, default true. Milestone 2 adds the owner-only `house_settings` table and the setting moves there. List the table under "Spec changes to make" when it's built.
4. **Approval mechanism.** ANSWERED: yes. `NeedsApproval` carries the exact server, tool and inputs. In milestone 2 it becomes an `approvals` row and the stored action runs exactly once after approval.
5. **Foreign keys.** ANSWERED: add `email_log.turn_id → turns` in the migration that creates `turns` (Part B). Add `email_log.approval_id → approvals` in milestone 2's migration.
6. **Catalogue.** ANSWERED: the catalogue holds the 12 service items plus `searxng`, `weather`, `scrutiny` and `prometheus`. `litellm` and `discord` stay out. `firefly-proxy`, `authentik-oidc`, `google-oauth` and `github` join with their features. The code already matched, so no change was needed.
7. **Live Vaultwarden.** ANSWERED as a task: Arnav runs `cd core && uv run python -m yeti.credentials --check` and reports back. Open until he does.

## Prompt 3 (foundations, Part B)

8. **Discord bot on the work laptop.** ANSWERED: it runs for real as a separate "YETI Dev" bot in Arnav's test server. Its token is the `discord` item in a local test Vaultwarden (`dev/vaultwarden/`, `localhost:8222` only, data git-ignored, Podman or Colima). No token in `.env`. The real YETI bot and Base Camp are home-only.
9. **Gateway models.** ANSWERED: `yeti-fast` is `groq/openai/gpt-oss-20b` and `yeti-deep` is `groq/openai/gpt-oss-120b`. No preview models. This affects only the work laptop's gateway.
10. **Chat reply shape.** ANSWERED: follow the spec. `POST /v1/chat` streams server-sent events: text chunks, a final event with the turn id and data class, and an error event. Milestone 3 adds step-by-step status events. The web app and the bot consume the stream from the start.
11. **Postgres.** ANSWERED: install `postgresql@17` on port 5433 and leave Postgres 18 untouched.
12. **Agent library.** ANSWERED: `pydantic-ai-slim[openai]`, with a one-line reason in the report.
13. **Dev seed.** ANSWERED, changes 03-foundations item 3: no `core/migrations_dev`. The four fake users are seeded from code at start-up, only when `YETI_ENV=development` and only if missing. A test proves it never runs outside development.
14. **Test vault over HTTPS.** ANSWERED: `https://localhost:8222` with Vaultwarden's `ROCKET_TLS` and an mkcert certificate; `BW_CA_CERT` goes to `bw` as `NODE_EXTRA_CA_CERTS`; `BW_SERVER` must be https; TLS checks are never turned off. The web vault and `bw` 2025.11+ refuse http.
15. **One test vault.** ANSWERED: `yeti-test-vault` (`dev/vaultwarden/data/`) is the only one. YETI's test account gets "Can view" on the `YETI` collection, not "except passwords".
16. **Gateway key.** ANSWERED: `master_key: os.environ/LITELLM_MASTER_KEY` (starts with `sk-`), the same value as `LITELLM_API_KEY` in the work `.env`. Still bound to 127.0.0.1.
17. **Production settings.** ANSWERED: `LITELLM_API_KEY` is required only when `YETI_ENV=development`. In production, `CONNECTORS_LIVE`, `DEV_EMAIL_TO` and `YETI_DEV_LOGIN` are ignored, with one start-up warning if any is set. The production compose comes later and needs its own `yeti-valkey`, the `homelab` and `db` networks, and `extra_hosts` for `host.docker.internal:host-gateway` and `vault.home.arnavbhattacharya.com:host-gateway`.

## Milestone 2 (permissions)

18. **Locks and alarms: approve or refuse?** ANSWERED: split by Home Assistant entity domain and the service called, not by tool name. Forbidden, and no approval changes it: `lock.unlock`, `cover.open_cover` on a garage, `alarm_control_panel.alarm_disarm`, and the car unlock. Sensitive (category `shared_house`): `lock.lock`, `cover.close_cover` on a garage, `alarm_control_panel.alarm_arm_*`. The rule is the table `policy.HOME_RULES`, tested in both directions. A guarded domain with an unknown service fails closed. Device control shows no device class, so a cover counts as a garage when its name contains "garage" (a `ponytail:` heuristic).
19. **Which category does each tool belong to, and which can be granted?** ANSWERED: grantable areas are exactly `shared_calendar`, `shared_lists`, `shared_notes`, `house_routines` and `house_devices`. `arnav`, `homelab` and `people` are never granted. `approvals.area` holds the area for a `shared_house` approval, and a grant covers only that area. Home Assistant actions use `house_devices`. Email is approved by the asker (`own`) when they email only themselves, and by Arnav (`homelab`) for anyone else. `house_settings` writes come later, each as a `homelab` approval.
20. **Idempotency keys in Postgres, not Valkey.** ANSWERED: they stay in Postgres (the `idempotency_keys` table). Milestone 3 adds Valkey for events and live status, and the keys still stay put. The table uses `status` and `body` where the Data model tab says `response`; list it under "Spec changes to make".

## Milestone 3 (live request status)

21. **How does the socket sign in: a cookie or a ticket?** ANSWERED: a ticket. `POST /v1/events/ticket` takes the same sign-in as chat (the web app's dev header today, Authentik's session later; the Discord bot's service token plus the user it speaks for). It returns a one-use token kept in Valkey for 30 seconds and spent with `GETDEL`. `WS /v1/events?ticket=...` redeems it. A cookie was rejected because the web app and core are on different origins and CORS does not protect a WebSocket. The ticket route calls the same `chat_caller` as chat, so when Authentik replaces the dev header only that dependency changes. A Discord guest gets 403.
22. **What does a request that waits for approval end as?** ANSWERED: `done`, with `outcome: awaiting_approval` on the final `request.status`. The turn itself is finished; the approval is a separate item with its own events. `refused` and `error` end `failed`. The web app shows "Waiting for your approval" for that case.
23. **How does the Discord bot follow only its own request?** ANSWERED: `POST /v1/chat` takes an optional `request_id` (a UUID the client picks), used as the turn id. The bot makes one, opens its stream, then chats, and reads only events for that id. Status messages in Discord hold status words only, never tool names, task text or model names, so a private request reveals nothing in a channel.

## Milestone 4 (prompts and evals)

24. **People who already exist and the house personality.** `YETI_PERSONALITY_DEFAULT` is written into a new person's row. Existing rows got `composed` from the migration default. Should the house setting also reach existing people who never chose, which needs a "chose it myself" flag the Data model doesn't have? I built the smallest thing: the setting applies to new people and to a Discord guest. Change it only if you want the flag. ANSWERED: keep what was built.
25. **Triage context from the bot.** The bot sends only the message today, so core fills `recent` with "none", `channel_name` with "unknown" and `already_replied` with "no". The bot would have to send them for the triage prompt to use its "someone else already answered" rule. Do you want that in milestone 4, or with the Discord work? ANSWERED: do it in milestone 4. Done: the bot sends `channel_name`, `already_replied` and up to ten `recent` messages from allowlisted people, and core cuts each to 300 characters.
26. **Where do evals write `eval_runs`?** The runner uses in-memory stores and the fake house, so a run needs no Postgres except to store the result. It writes the row through `DATABASE_URL` and prints the table either way. With no reachable database it prints a warning and exits 0 for a plain run, so evals still work on a bare laptop. `--compare` needs the database and exits 2 without it. ANSWERED: keep what was built.

## Milestone 5 (memory and notes)

27. **Background work without Procrastinate.** The worker is a small asyncio loop in `workers.py`, started by the lifespan. It scans and syncs the vault every 30 s and closes idle conversations every 60 s. Procrastinate would add a dependency and a second process for two timers. Say so if you want it for milestone 6's jobs. ANSWERED: yes. Procrastinate comes in with milestone 6, as its own worker process, and the vault scan and the conversation closer move onto it. Built in milestone 6.
28. **Hindsight on the work laptop.** The podman VM has 2 GiB, too small for the full 1.3.0 image (about 4 GiB). Only the `-slim` image was pulled, so Hindsight itself was never run live here. Core talks to it through `HindsightBackend`, tested against a fake and by a contract test gated on `HINDSIGHT_TEST_URL`. The live check is on the home list. ANSWERED: the full 1.3.0 image now runs here (Podman machine at 8 GiB). The contract test passes against it, and a retain, recall, forget and forget-person run worked live. Doc note: `docs/PROGRESS.md`, prompt 12.
29. **Seven-day wait before deleting a person's memory.** Not built. `remove_person` calls `memory.forget_person` at once and returns 502 if Hindsight fails, so nothing is left half deleted. Add the wait if you want a grace period. ANSWERED: built in milestone 6 on Procrastinate. Removing someone disables them at once and deletes the memory bank and personal notes 7 days later. Arnav can undo within the 7 days.
30. **When does recalled memory make a turn private?** If the recalled text matches `closing.SENSITIVE` (health, money and similar), the turn runs on `yeti-private`. Plain facts do not. This keeps dev chat working where `yeti-private` is unmapped. A word list is a blunt tool, so tell me if you want the summariser to tag each fact instead. ANSWERED: the summariser tags each fact `personal` or `private`, and recall is filtered by the turn's role. Anything not exactly `personal` counts as private. Built in prompt 12 (Part A), with tests.
31. **Hindsight LLM trace.** `LLM_TRACE_ENABLED` defaults on and keeps prompts and answers for a day. The compose sets it to `false`, so deleted memory text does not linger there. ANSWERED: kept off. Live check: during retain, recall and forget, every connection from the Hindsight container went to the host's Postgres and gateway (and its own ports), none to outside addresses. This was a sampled socket table, not a packet capture.

## Milestone 6 (reminders, timers and lists)

32. **Does deleting an item on your own list need an approval?** ANSWERED: Keep what was built for reminders (cancel is a soft status) and personal lists (acts at once). Memories and personal notes are permanent: deleting them via chat, voice or Discord requires an `own` approval on that person's device; in their own signed-in app screen they act at once.
33. **Who may delete from a shared list in the web app?** ANSWERED: Migration `20250101000012_approvals_nullable_turn.sql` drops NOT NULL on `approvals.turn_id`. In the web app, deleting a personal list item acts at once; deleting a shared list item creates a `shared_lists` approval with `turn_id = NULL`.
34. **Does Valkey keep timers across a restart?** ANSWERED: `appendonly yes` for Valkey goes into milestone 13's compose.


## Milestone 7 (home control)

35. **Arm and disarm need a Home Assistant intent that does not exist.** Device control (`/api/mcp/assist`) has `HassTurnOn`/`HassTurnOff` but no alarm intent. Measured on HA 2026.12: both fail on an `alarm_control_panel`. The connector classifies arm as sensitive and disarm as forbidden, so the policy is right and tested. A real "arm the house" fails with "Home Assistant couldn't do that." Options: expose a script or scene named "arm the house" (a guess, not tested live), or later add a REST call. Which do you want? Until you say, use the script. ANSWERED: keep what was built. Arming is sensitive, disarming forbidden, and a failed arm intent says YETI couldn't. No REST call. If an alarm ever arrives it will be an exposed script, a future change.
36. **Rooms are keyed by area name.** Device control shows the area name and no id, so `rooms.ha_area_id` holds the name. Renaming an area in Home Assistant makes a new room and drops privacy on the old one. ANSWERED: keep it, and rename in YETI first. Say if you would rather use the REST area registry.

## Milestone 8 (media)

37. **What does Sherpa say about a repeat request?** The contract shows only a 422 ("X (year) was already requested by <name>."). The fake files every repeat that way, and the connector passes the words on so the model can tell the person who asked first. The connector also accepts a 201 with `already_tracked: true` in case the real Sherpa does that. I could not check the real one here. ANSWERED: from Sherpa's code, `service.request` raises `RequestError` when the item is already tracked and not deleted, so a repeat is always the 422 naming the first requester. `already_tracked: true` with a 201 happens only in a race between two requests. The connector handles both.
38. **Where does the space report live?** The spec lists it on `media`. I put `space_report` on its own server `media-admin`. A server missing from the role table is owner-only, so flatmates and guests never see it and no special case is needed. `request_media` also takes an optional `query`, so a title that Sherpa cannot find by id can still be searched. Say if you want it back on `media` with a per-tool owner check. ANSWERED: keep `media-admin`. The Connectors spec now says so.

## Milestone 10 (mornings and office days)

39. **How does a routine message reach Discord?** The bot is a separate process and core has no way to call it. I added an `outbox` table. Core writes a direct message to it, and the bot polls `GET /v1/discord/outbox` every 15 seconds with the service token, sends the DM, then acks it. A person with no linked Discord account keeps their rows queued. The cost is up to 15 seconds of delay. Say if you would rather the bot hold a small HTTP port that core calls. OPEN.
40. **What are the wake states called?** The spec shows them only in a diagram that the exported text does not have. I used `asleep`, `stirring`, `up`, `back_asleep` and `away` (left the Home zone for the morning). They live in one tuple in `wake.py`, so renaming is a one-line change and a data update. OPEN.
