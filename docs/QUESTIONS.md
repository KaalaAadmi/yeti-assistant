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

39. **How does a routine message reach Discord?** ANSWERED: keep the `outbox` table (durable, and the bot token stays in the bot) and make the poll a long poll. `GET /v1/discord/outbox` waits up to 25 seconds and returns the moment a row arrives. It is woken by Valkey pub/sub on `outbox:new`, chosen over Postgres LISTEN/NOTIFY because the bus already exists and works across processes. A row is claimed when handed out, and a claim not acked within 2 minutes lapses so the row goes out again. A row may carry `expires_at`, and an expired row is never handed out (the "leave now" nudge uses 10 minutes). If Discord refuses the DM (closed DMs) the bot calls `POST /v1/discord/outbox/{id}/fail`, and core marks the row failed and sends the web notice and push log line instead. Sent, failed and expired rows are deleted after 7 days. A person with no linked Discord account keeps their rows queued.
40. **What are the wake states called?** ANSWERED: `asleep`, `stirring`, `up`, `back_asleep` and `rewake`. `away` is not a wake state: leaving the Home zone is a location fact (read from `location_events`) that stops the leave reminders and the re-wake and leaves the wake state alone. `rewake` is entered on an office day when the person is not `up` by leave-by minus 30 minutes, and the same signals lead out of it. Wake signals count only in the morning window (05:00 to 12:00 by default, in the routine config), and each morning starts at `asleep` when the window opens. A held `away` from before the rename loads as `asleep`; old log rows stay as they were.

## Milestone 11 (Discord, finished)

41. **How is a Discord account blocked, and what about Arnav?** Recommendation: keep what was built. ANSWERED: keep both as built. The block is three rejected rows and clearing deletes them, and Arnav's Discord id stays a setting.
    - *The block.* A block is "three rejected link requests exist for this Discord id". Allowing the account again deletes those rows (`DELETE /v1/people/discord-blocks/{discord_id}`, the Allow button in People). There is no separate block table. Option A (built): no new table, and the history of who was refused is lost when Arnav clears it. Option B: a `discord_blocks` table with `cleared_at`, which keeps the history but adds a table and a second source of truth. Recommend A while the house is small.
    - *The owner.* Arnav's Discord id is a setting (`DISCORD_OWNER_ID`), not a column, so he cannot `/link` or `/unlink`, and the People table says "set in settings". Option A (built): leave it. Option B: move the owner to a column too, so he can change it from the app. Recommend A until he changes accounts.
42. **What does a rejected link request say to the account?** Built: "That link request was declined." and, on the third time, a longer line saying it can't ask again until Arnav allows it. It never names who declined. Option: say who it was asked of, which tells a stranger who is in the house. Recommend not naming anyone. ANSWERED: keep it. Never name who declined.
43. **Does an expired link request DM twice?** Inferred, not measured. `lapse` is one `UPDATE ... WHERE status = 'pending' RETURNING`, so a request is returned to one caller only, and only that caller sends the DM. The in-memory test covers one caller. Not tested against real Postgres with two sweeps at once. Recommend leaving it and watching at home. ANSWERED: the reasoning holds, and it is now measured. Under READ COMMITTED a second `UPDATE ... WHERE status = 'pending'` waits for the first one's row lock, rechecks the row, sees it is no longer pending and returns nothing. `tests/test_discord_links_pg.py` runs two sweeps at once on a scratch Postgres 17, 25 rounds, and gets one DM each round. It is gated on `DATABASE_TEST_URL`. A non-atomic `lapse` (SELECT, then UPDATE) fails it.

## Milestone 12 (the phone app, session 1)

44. **Keep the local device-key module, or use `expo-secure-enclave`?** ANSWERED: keep your module (option A) and revisit `expo-secure-enclave` at 1.0. Put the key label, the message format and the error names in one shared constants file. Add a test that the Swift and Kotlin sides and core all use them.
45. **The orb in the phone app has a faint square and a clipped glow.** ANSWERED: option B. Draw the orb natively with `react-native-svg` and Reanimated (A7).
46. **A red "Unable to find the 'DomWebView' view" toast in development.** ANSWERED: option C, now. Don't wait for the gateway: the orb goes native in A7 whatever the gateway shows. Once the web views are gone, check on the iPhone that the toast is gone too.

## Milestone 12 (closing)

47. **Are the output caps right?** ANSWERED: keep the caps (option A): 16384 and 32768 in `dev/litellm.yaml`. At home the caps live in the K8 Plus LiteLLM config, not in YETI.
48. **What does "Continue" send?** ANSWERED: keep Continue visible, so the history reads true.
49. **Home results say only "Tests Pass."** ANSWERED: "Tests Pass." meant the work-laptop checks. No home test has been run, and none will be until the apps are complete (A3). Milestone 12 stays merged: it closed on what the work laptop proves.

## Milestone 12b (phone parity)

50. **Who may edit or delete a shared note?** ANSWERED: option B. Everyone in the house reads a shared note, and only its author edits it. Its author, Arnav, or someone with the `shared_notes` grant may delete it. A personal note is its author's alone (read, edit, delete). Built: `PATCH /v1/notes/{id}` with `deleted: true` answers 403 for a reader who may not delete, 404 for another person's personal note. `NoteOut.can_delete` tells the app whether to show Delete. Tests: `test_who_may_delete_a_shared_note`, and the mobile "Note detail: who may edit and delete (Q50)" tests. The original question follows. The PRD says a personal note is readable only by its author, and that deleting a shared note needs Arnav or a grantee. It does not say who edits one. `Connectors and API.md` lists `GET /v1/notes`, `POST /v1/notes` and `PATCH /v1/notes/{id}` only. Built: anyone in the household reads a shared note (`GET /v1/notes/{id}`), and only its author edits or deletes it (`test_a_shared_note_is_read_by_all_and_edited_only_by_its_author`). The phone's note detail is read-only when the note is not yours. Option A: keep author-only edit and delete. Option B: author edits, and Arnav or a `shared_notes` grantee also deletes, as the PRD says for deletion. Option C: anyone in the house edits a shared note. Recommend B, because it matches the PRD's one stated rule and keeps edits attributable.

## Milestone 12b (web restyle)

51. **Proposals have no Edit.** App flows, "Skill and memory proposals", shows Approve, Edit and Reject, where Edit opens the note in Obsidian. Neither app has Edit, and core does not know the vault's name for an `obsidian://` link. Option A: add Edit later with an `OBSIDIAN_VAULT_NAME` setting. Option B: drop Edit from the spec. Recommend A, with the skill proposals (P1). ANSWERED: option A. Edit comes with the skill proposals in P1, with an `OBSIDIAN_VAULT_NAME` setting. Nothing built now.

52. **May Arnav read other people's private requests in History?** The PRD says "Each person sees only their own command history. Arnav, as owner, can see everyone's." DESIGN.md (History) and the web picture say a private request shows only "Private request" to anyone but its owner. Today core sends every person's request and reply text to the owner (`GET /v1/history`, no masking; `Connectors and API.md` says the same of conversations). Option A: core replaces the text and tool output of another person's `private` turn with "Private request", for History and conversations. Option B: keep it as the PRD reads and change the design. Recommend A: private data is the person's own, and masking in core covers both apps. ANSWERED: option A. Built: `GET /v1/history` and `GET /v1/conversations/{id}` answer "Private request" for another person's private turn, with no tool calls, and `masked: true`. A turn with no data class yet (running or crashed) is masked too, because the class is only written when a turn finishes. Tests: `core/tests/test_masking.py`.

## Milestone 12b (lights and routines)

53. **Home Assistant's light intent cannot fade.** `HassLightSet` takes `color` (a CSS colour name), `temperature` (kelvin) and `brightness` (0 to 100) and nothing else: no `transition` (read in Home Assistant's `light/intent.py`), and no RGB value. The designs show "over 5 min" and "over 10 min", and `31-m12b-plan.md` lists transition time and RGB. Option A: the routines engine fades by sending stepped brightness changes, one a minute, over the chosen time. Option B: drop the fade. Recommend A, unless the spec says otherwise, and building A this session on Arnav's "don't drop it". `light_set` itself takes no `transition`, and colours are named swatches. ANSWERED: A, the stepped fade, as built.

54. **Who approves a routine on someone else's private room?** The PRD says a routine on your own room is yours to save and one on shared rooms goes to Approvals. A partner may control Arnav's room. Built to the PRD's rule that approval goes to whoever owns what the action touches: the room's person approves. A routine that mixes another person's private room with other rooms is refused, so each approver sees only their own. Recommend keeping it. ANSWERED: keep the rule as built.

55. **A shared routine waits only 10 minutes for approval.** Saving a routine is an approval, and every
approval lapses after 10 minutes, so a flatmate's routine is lost if Arnav doesn't look in time. Option A:
keep it, and the screen says to save again. Option B: routine saves wait longer (say 7 days), which the
TRD would need to allow. Built A. Recommend B. ANSWERED: B, with 24 hours. Built: a routine waiting for another person waits 24 hours, every other approval 10 minutes (`test_a_routine_waiting_on_someone_else_lasts_a_day`, `test_other_approvals_keep_ten_minutes`, `test_a_lapsed_routine_never_runs`).

56. **An expired approval's summary is repeated in the asker's next reply.** "The approval for … expired"
is put at the top of the next answer, and that turn keeps its own class, so Arnav's History can show the
summary of another person's approval, including one from a private turn. Option A: deliver the notice
outside the stored reply. Option B: store the class on the approval and mask the turn like it. Recommend
A. Not changed in this session (found in review; it predates it). ANSWERED: A. Built: the notice is its own `notice` event, never part of a stored reply, and the Discord bot sends it by DM only (`test_history_never_holds_another_persons_approval_summary`, `test_the_asker_still_sees_the_notice`, `test_a_notice_is_sent_by_dm_only`).

## Milestone 12b (wardrobe)

57. **The Wardrobe Engine has no API contract.** Nothing in `docs/` gives its routes, so there is no
live adapter: `wardrobe` set to live is off. Option A: Arnav adds the Engine's routes and auth to
`Connectors and API.md`, and the adapter is written to them. Option B: the adapter guesses. Recommend A.
Built: a fake Engine with the same methods core calls. ANSWERED: A. The routes are in `docs/wardrobe-engine-api.md` and the live adapter is written to them; `CONNECTORS_LIVE` stays empty until the Engine's branch is merged and deployed.

58. **Connectors and API gives two tool lists for `wardrobe`.** One has `suggest_outfit`,
`outfit_for_event`, `wore`, `list_items`, `add_item`, `verdict`; the other `add_item`, `outfit_today`,
`log_worn`, `shop_verdict`. Built: chat has `get_outfit` (which covers events and "another option") and
`log_worn`. Adding an item and judging a shop photo are screen only, because Chat takes no photo.
Recommend: keep these two names and say so in the spec, until photo upload in Chat exists. ANSWERED: keep the two names (`get_outfit`, `log_worn`).

59. **Is `yeti-vision` local?** It can fall back to a cloud model, so only `yeti-private` counts as
local for wardrobe photos. Option A: keep. Option B: make `yeti-vision` local with no fallback and use
it. Recommend A until B is true of the box. ANSWERED: A. Core now sends no wardrobe photo to any model at all.

60. **The Engine's own model routes are outside core's guard.** App flows says the Engine tags photos
through its own LiteLLM routes, so core cannot stop it using a cloud model. Recommend: confirm at home
that those routes are local with no cloud fallback before the live adapter goes on (HOME-TESTS 2.19). ANSWERED: the second opinion runs only when Arnav taps the button. It sends his profile, the catalogue text and the shop images to the cloud reviewer, and he keeps it that way. Everything else in the Engine stays local: the vision and text routes are local with no fallback, and `FALLBACK_MODEL` is empty.

61. **Where are shop verdicts kept?** The Data model has no table for them. Built: the Engine (here the
fake) keeps them. Option A: keep. Option B: a YETI table. Recommend A. ANSWERED: A, the Engine keeps them.

62. **"The evening before or that morning" for an event outfit.** Built: that morning (the brief and
Today). Recommend adding the evening before to the night-before check-in only if the morning is too late. ANSWERED: the morning, as built.

63. **`wardrobe_items` in the Data model is not built.** The Engine owns the catalogue, so only
`outfit_log` exists, and its `item_ids` are text (the Engine's ids), not uuid. Recommend the spec says so. ANSWERED: the spec now says so (no `wardrobe_items` table). `outfit_log` is dropped too (migration 28): the Engine keeps the wear log.

64. **Sizes and body words are recognised by a fixed pattern.** A message that matches it stays on
`yeti-private`. It misses indirect wording ("I've got broader lately"), and a shopping item such as
"jeans W32" read back in a later turn is not caught. Option A: keep the pattern and add words as they
are missed. Option B: keep every wardrobe turn and everything it touches private. Recommend A. ANSWERED: A, plus one rule, built: a turn that calls `get_outfit` or `log_worn`, or shows a wardrobe item, is private, and a size read back from a list or reminder keeps the turn on `yeti-private`.

## Milestone 12b (the Wardrobe Engine)

65. **Two Engine shapes are not written down.** `wardrobe-engine-api.md` says "as before" for `POST /outfits`
and doesn't give the fields of `candidate` or `first_pass` in `POST /buy-check`, or how an outfit names its
collage. YETI reads `outfits[].{suggestion_id, rank, name, why, item_ids, collage, chosen_at}`,
`candidate.name` and `first_pass.{verdict, reason}`, as its fake serves them. Recommend: add these shapes
to the file from the Engine's `yeti-routes` branch before `wardrobe` goes live. ANSWERED: the shapes are in the file ("Exact shapes"), and the fake and adapter follow them (prompt 42).

66. **How does production YETI reach the Engine? (milestone 13)** The Engine has no published port. Option A:
core and worker join the K8 Plus's `homelab` network. Option B: the Engine gets a port bound to the
Tailscale address only. Recommend A: nothing new is published. ANSWERED: A, in milestone 13 (prompt 42).

67. **A buy check is refused after a web read.** `BuyCheck` counts as a write, so after a web search or fetch
in the last ten turns "should I get this? <link>" is refused with "I read a web page just now" (`LogWorn`
too). Option A: keep. Option B: let `BuyCheck` through: its link must be one in Arnav's own message, and
it only asks the Engine for an opinion (it stores a verdict). Recommend B. Built A: it is a taint rule, so
it stays until you decide. ANSWERED: B, for `BuyCheck` only, and only for a link in his own message this turn. Built.

68. **The memory summariser may tag a wardrobe fact `personal`.** It runs on `yeti-private`, but its own tag
decides the class (Q30), so "wears the navy overshirt on dates" could later reach a cloud model, which Q64
rules out for the turn itself. Option A: keep. Option B: anything summarised from a private turn is
`private`. Recommend B. ANSWERED: B. Built.

## Milestone 12b (People, Services, System, Usage)

69. **Typing a key into the app.** The technical spec's "Connecting services" has Arnav paste a key in the
app; credentials otherwise come only from the Vaultwarden YETI collection, which YETI never writes to.
Option A: no key entry; Services shows state and "Check again", and keys are added in Vaultwarden.
Option B: YETI gets write access to the collection. Recommend A. Built A. ANSWERED: A. The technical spec says so.

70. **Most people changes need no approval.** The spec counts every write to people as sensitive. Invites
and cancelling one now wait for approval, but role changes, grants and removing someone (built in
milestone 2) apply at once for Arnav. Option A: keep. Option B: put them behind the same approval.
Recommend B, as its own small change. Built A (unchanged). ANSWERED: B. Built.

## Milestone 12b (prompt 42)

71. **Does undoing a removal need approval?** Removing someone now waits for approval (Q70), but Undo
applies at once: it was not in the answer, and it gives a person their access back. Option A: keep.
Option B: put it behind the same approval. Recommend B. Built A (unchanged). ANSWERED: B. Built: Undo waits for approval, in both apps.

72. **Two Engine shapes are still unwritten:** the request body of `POST /outfits` (the file says "as
before") and whether `request` in `GET /outfit-sets` is text or the resolved object. YETI sends
`{request, weather, source}` as before and reads either form. Recommend: add both to the file before
`wardrobe` goes live.
ANSWERED: both are in the API file. Built: YETI sends the documented body, and History shows the
occasion and window.

73. **How far does "a former member" reach?** Built: approvals, History's turn and tool text, and invites,
matching the name as a whole word and as written ("marco" in lower case stays). Notices too. A name that is also
an ordinary word ("Will") changes that word, and approvals still waiting are left as they are.
Conversation titles and summaries and other people's memories are not changed. Where someone else has the same name,
only the removed person's own rows change. Recommend: keep, and add titles and summaries if you want them
gone too.
ANSWERED: keep as built. Other people's conversation titles and memories are theirs, and not changed.

## Milestone 12b (hold to talk)

74. **Private replies and voice.** The voice prompt says private details are spoken only when the person is
alone, and an app can't know that. Built: the apps never play a private turn, they only show it. Still
open: `prompts/private.md` tells a voice turn to say the answer was "sent to their phone", and in the apps
that sentence is the reply on screen, so the answer may never appear. Recommend: an app voice turn writes the
full private answer on screen (a prompt change, not made yet).
ANSWERED: yes. Built: an app voice turn writes the full answer on screen. "Sent to your phone" stays
for a speaker or Voice PE turn (Phase 2). Its eval case is added; not run, as `yeti-private` is
unmapped in dev.

## Milestone 13 (plan in `docs/m13-plan.md`)

75. **Dev login set in production: refuse or ignore?** The connectors file says it is ignored, and core
does that. Prompt 44 says core refuses to start with it on. Recommend: refuse, for `YETI_DEV_LOGIN`
only; the other dev settings stay ignored.
**ANSWERED (prompt 45): refuse to start, for `YETI_DEV_LOGIN` only.**

76. **Who is the first owner?** Production has no people, and the spec doesn't say how Arnav becomes one.
Option A: a `YETI_OWNER_EMAIL` setting; while there is no owner, the first sign-in with that email from
our Authentik becomes the owner. Option B: a command run on the box. Option C: a `YETI_OWNER_SUB` setting,
Arnav's Authentik user id. Recommend A (no id to look up), but only if people can't change their own
email in Authentik; otherwise C.
**ANSWERED (prompt 45): A, with three conditions: only `email_verified` true and from a Tailscale address makes the first owner; YETI then binds the `sub` and only it counts; all three tested.**

77. **How is an Authentik account tied to a person?** YETI has no Authentik admin access, so it can't make
the invite the technical spec describes. Option A: Arnav makes the account in Authentik, the person opens
YETI's join link, signs in, and YETI binds that sign-in to the invite (one use, 24 hours). Option B: match
by email. Recommend A.
**ANSWERED (prompt 45): A.**

78. **Removing someone.** The technical spec disables their Authentik account; `AGENTS.md` forbids admin
access. Recommend: YETI refuses their token at once by itself (except for the export, Q89), and tells Arnav
to disable the account in Authentik after the export or the 7 days.
**ANSWERED (prompt 45): as recommended.**

79. **Flatmates can't open the web app.** It is behind Caddy and reached over Tailscale, but the join link
and the Google Calendar callback are web addresses. Option A: the tunnel also serves the join page, its
call and the Google callback, and nothing else of the web app. Option B: joining happens only in the phone
app. Recommend A, and say so in the technical spec, which says the tunnel serves only the household API.
**ANSWERED (prompt 45): A.**

80. **One address or two?** Owner routes need Arnav's Tailscale address; everyone else comes by the tunnel.
Option A: one name, `yeti.<domain>`, which AdGuard resolves to the box's Tailscale address for Arnav's
devices and public DNS sends to the tunnel. Option B: a server address setting in the app. Recommend A, if
the tailnet uses AdGuard for DNS. Passkeys are tied to the name, so this must be settled before any are made.
**ANSWERED (prompt 45): A. Arnav sets AdGuard as the tailnet's DNS for that name.**

81. **Which routes are "Tailscale only", and what counts?** Recommend: people, invites (not join), services,
system, usage, budget, wardrobe, `/metrics` and `/healthz`; only `100.64.0.0/10` and Tailscale's IPv6
range, not the home network; and core believes `X-Forwarded-For` only from Caddy's address.
**ANSWERED (prompt 45): as recommended.**

82. **Where is the tunnel rate-limited, and how much?** The spec gives no number. Recommend: in core with
Valkey (no Caddy plugin, testable here): 120 requests a minute per person, 10 a minute per address for
anything unsigned, chat included in the person's limit.
**ANSWERED (prompt 45): as recommended.**

83. **Which ports are published?** The spec lists none for YETI. Home Assistant is on the host network and
must reach core's webhooks. Recommend: core on `127.0.0.1:8000` only; Caddy and the Discord bot use the
container name.
**ANSWERED (prompt 45): as recommended.**

84. **"Everything from Vaultwarden."** Some values can't be: the Vaultwarden sign-in itself,
`YETI_SECRET_KEY`, the database passwords, the Discord bot's service token and the APNs `.p8` file
(`APNS_KEY_PATH`). Recommend: those stay in
the box's `.env` or a mounted file (the technical spec's Ansible Vault), everything else comes from the collection. Keep a
copy of `YETI_SECRET_KEY` outside the box: without it a restored database's saved tokens can't be read.
**ANSWERED (prompt 45): as recommended.**

85. **How is "local roles never fall back" checked?** Core only sees role names. Recommend: a home step that
stops the local model and expects a refusal, and an example LiteLLM file in `deploy/` with a test.
**ANSWERED (prompt 45): as recommended.**

86. **Where do the home tests run?** Several steps use the dev setup (`X-Dev-User`, `/v1/dev` routes, the
four fake users), which production doesn't have. Recommend: run them once, on the box in production, and
rewrite those steps in session 6.
**ANSWERED (prompt 45): as recommended.**

87. **Token lifetimes.** "Short-lived" has no number. Recommend: access 10 minutes; refresh 30 days,
replaced at each use; the web keeps its refresh token in the tab's session storage.
**ANSWERED (prompt 45): as recommended, plus a strict Content Security Policy on the web app.**

## Closing milestone 12b (prompt 44)

88. **What must be built before 12b merges?** The section 11 check in `PROGRESS.md` found:
   a. both apps: the Today cards for weather, bus and Luas legs and running late are always empty, because
      core never sends those fields (the fake core and the tests made them up);
   b. phone: no in-app notice ever shows, so a reminder, timer or running-late notice arriving with the app
      open is silent;
   c. phone: Reminders shows no place (no Places group) and marks no repeating reminder;
   d. both apps: no source chips on web answers, and links aren't tappable;
   e. web: today can't be marked as a day off;
   f. neither: no Widgets surface for leave-by (the product spec only names a widget for the vacuum).
Also, outside section 11's rows, only the web can set a room "private to" someone. Recommend: one or two
sessions build a to e and the room setting; first give `brief`, `office_week` and the media responses real
response models in core and regenerate the client, so the apps and their tests can't invent fields; waive f
until after Gate 0. Then 12b merges.
**ANSWERED (prompt 45): build a to e and the phone's room "private to" setting; waive f (the leave-by widget) until after Gate 0.**

89. **The export link for someone being removed.** The technical spec gives them one before their data is
deleted, and `removal.py` leaves it empty until milestone 13. YETI refuses a removed person's token, so they
can't sign in to fetch it. Option A: a one-use emailed link that downloads their notes and memories with no
sign-in (but private data is never emailed, and anyone holding the link could read them). Option B: Arnav
downloads it and hands it over (but personal notes are only their owner's, by any route). Option C: for the
7 days their sign-in works for the export route only, and gets 401 everywhere else; the Authentik account is
disabled after the export or the 7 days, not at once as the technical spec lists it. Recommend C.
**ANSWERED (prompt 45): C.**


90. **When is the disk "running low on space"?** DESIGN.md section 11 has Media → Running low on space, and
neither the PRD nor the technical spec gives a figure. The phone warned "Low disk space" whenever anything
was on the delete-first list, even with 952 GB free; it now shows the used and free figures and the
delete-first list, as the web does, with no warning. Option A: leave it so. Option B: warn in both apps
below 10% free. Option C: Sherpa says when it is low. Recommend B. Nothing depends on it.
**ANSWERED (prompt 46): B. Built: both apps warn "Running low on space" below 10% free, with the used and free figures.**

91. **Where core reads Authentik's signing keys.** Core learns the address from the issuer's discovery page,
and the issuer is the address the apps use. AGENTS.md says API calls never use the
`https://….home.arnavbhattacharya.com` names, and the connectors spec gives no inside address for Authentik.
Option A: the issuer's own address. Option B: an inside address for the keys alone, in `OIDC_JWKS_URL`, with
the issuer still checked exactly as the token says it. Recommend B; it is built (empty means A). Arnav gives
the address, and the connectors spec should list it.
**ANSWERED (prompt 47): B, as built. Arnav supplies `OIDC_JWKS_URL` at home, usually
`http://<authentik container>:9000/application/o/<app slug>/jwks/` on the `homelab` network.**

92. **The Google Calendar link isn't tied to who started it.** Older than sign-in, found by its review. The
callback needs no sign-in and trusts `state`, so someone who starts "Connect calendar", sends the link to
another person and gets them to consent on Google's screen then holds that person's calendar. With one dev
login this meant little; with real accounts it matters. Option A: the callback hands `code` and `state` to a
page of the web app, which finishes through a signed-in call, and core refuses if the signed-in person is not
the one who started (core's `finish` already takes `signed_in`). Option B: a cookie set at start, which
fails when the phone opens another browser. Recommend A, built with the web sign-in (S2), before anyone
else moves in.
**ANSWERED (prompt 47): A. Built in S2: the page finishes through a signed-in call; when Connect was
started on the phone it offers "Finish in the YETI app", and the app finishes with its own token.**

93. **What else must the tunnel serve?** Q79 opens the join page, its call and the Google callback. Signing
in from outside also needs the web pages `/auth`, `/connect/google` and `/export`, the web app's
`/_next/static` files, and core's `/v1/auth/config`, `/v1/connect/google/finish` and `/v1/export`. Option A:
add exactly those to the tunnel. Option B: the pages and files only work over Tailscale, so only Arnav can
join, export or connect a calendar. Recommend A; S3 and S4 need the answer.
**ANSWERED (prompt 48): A. The tunnel serves exactly the paths in the technical spec.**

94. **Signing out of YETI leaves Authentik signed in.** The spec says sign out clears tokens, the push
token and notices, and it does. Built as well: the next sign-in asks Authentik for the password again
(`prompt=login`). Someone who opens Authentik itself in that browser is still signed in there. Option A:
leave it. Option B: sign out also ends the Authentik session (its end-session page), which signs the person
out of their other house apps in that browser too and needs a redirect address in the provider. Recommend
A, and say "sign out of Authentik too" on a shared computer.
**ANSWERED (prompt 48): A. After sign-out the web says "On a shared computer, sign out of Authentik too."**

95. **Pictures against 120 a minute.** The wardrobe asks core for one picture per item, all at once, and
posters now come through core too, so a wardrobe of 100 items would hit Q82's limit in normal use.
Option A: picture GETs (wardrobe photo, collage, poster) of a signed-in person count in their own
bucket of 600 a minute; everything else stays 120. Option B: one bucket of 120, and both apps load
pictures slowly. Recommend A; it is built, and is one number to change. The bot's calls for nobody
(the outbox: claim up to 20, then ack each) have 600 too, so a backlog after an outage is not sent twice.
**ANSWERED (prompt 49): A.** Picture GETs have their own bucket of 600 a minute; the bot's outbox 600.

96. **Callers on the box that are neither Tailscale nor the tunnel.** The Discord bot and Home
Assistant call core directly. Option A: a third list in core for their routes, open only to a request
that didn't come through Caddy or the tunnel. Option B: put them on the tunnel list, where the
internet can try the bot's token. Recommend A; it is built. "Didn't come through Caddy" also lets in a
home-network caller if core's port were published on the LAN (the secrets still guard these routes), so
it must stay on `127.0.0.1` as the TRD says.
**ANSWERED (prompt 49): A, tightened; built in S4.** The box's routes answer only core's loopback and the exact addresses in `YETI_BOX_CALLERS` (the bot's, Prometheus's, and the one host callers arrive from: measured on stock Docker as the gateway of core's `db` network, HOME-TESTS 1.13). Production refuses to start if the list is empty, holds the proxy or tunnel address, or anything in Tailscale's ranges.

97. **Telling tunnel visitors apart.** cloudflared sits on the `homelab` network and Caddy trusts no
proxy, so core sees cloudflared's one address for everyone outside, and one stranger could use up
the unsigned limit for the whole household. Option A: `YETI_TUNNEL_ADDRESS`, cloudflared's fixed
address; only then is Cloudflare's `CF-Connecting-IP` believed, for rate limits only. Option B: the
Caddy block rewrites `X-Forwarded-For` from that header. Recommend A; it is built, and empty means
one shared bucket. S4 pins both addresses.
**ANSWERED (prompt 49): A, and required.** Production does not start without `YETI_TUNNEL_ADDRESS`.

98. **Which hosts posters come from.** Core fetches posters only from `POSTER_HOSTS`. Only
`image.tmdb.org` is in Sherpa's code; music, book, comic and manga covers are whatever address the *arr
apps hand back, so some may be blank at first. Option A: start with TMDB, and add each host core's log
names once you trust it (HOME-TESTS 3.15). Option B: any public `https` host, which lets outside
content choose where core connects. Recommend A; it is built.
**ANSWERED (prompt 49): A.** `image.tmdb.org` to start; likely other hosts are listed in HOME-TESTS 3.15, not added.

99. **A health check from the box.** `/healthz` answers Tailscale only, as Q81 says, so a Docker
healthcheck inside core's container, or a monitor on the box, gets 404 in production. Option A: also
answer a call that came straight from the box (move it to the box list). Option B: S4's healthcheck
checks something else, such as the open port. Recommend A; not built, and S4 needs the answer.
**ANSWERED (prompt 49): A; built in S4.** `/healthz` and `/metrics` answer Tailscale and the box, as a fourth list; `/healthz` only says it is up.

100. **Arnav's extra reach on the household's routes, through the tunnel.** Some routes are everyone's
but let Arnav do more: another person's history, devices and conversations, removing someone's device,
and any room's access list. With Arnav's own sign-in these work from anywhere. Option A: leave it; the
sign-in is the guard, and approvals still need the device. Option B: those extra powers work only from
Tailscale, checked in one place. Recommend B before the tunnel is opened; not built, as the spec lists
only the owner screens.
**ANSWERED (prompt 49): B; built in S4.** The owner's extra reach over other people's things works only from Tailscale, through `yeti.reach.reaches_others`; a test fails if a tunnel route asks for the owner's role anywhere else. One effect: the media space report over Discord is refused even to Arnav.

101. **Which networks core joins.** The technical spec ("Addresses") has core on `homelab` and `db`, with
Postgres reached on `db`; prompt 49 lists only `homelab` for Postgres. Built as the spec says
(`homelab`, `db` and the internal one). A side effect on stock Docker: host callers arrive from `db`'s
gateway. Option A: keep it. Option B: move Postgres to `homelab` and drop `db`. Recommend A.
**ANSWERED (prompt 50): A.** Core keeps `homelab`, `db` and `yeti-internal`; every other container on `homelab` **and** `db` drops `NET_RAW`, because `db`'s gateway is a trusted address.

102. **`/metrics` is not built.** The spec names it and S3 listed it, shut; no milestone 13 session builds
it, so the Prometheus job in `deploy/HOMELAB-CHANGES.md` would get 404. Option A: build it in S6.
Option B: after milestone 13. Recommend B: `/healthz` is enough to alert on.
**ANSWERED (prompt 50): B.** After milestone 13. Prometheus is not a box caller until then; `/metrics` keeps answering 404.

103. **What counts as Arnav's extra reach (Q100).** Routes where the owner check guards Arnav's *own*
things (his Google account, proposals, his wardrobe, buy checks, Discord's office day) or a choice
everyone's data doesn't hang on were left on the plain role check; they are named one by one in
`core/tests/test_reach.py`. Option A: that reading. Option B: every owner check needs Tailscale.
Recommend A.
**ANSWERED (prompt 50): A.**

104. **How long an expired token still counts as its person.** Prompt 49 says an expired but validly
signed token counts in that person's bucket. Someone holding an old leaked one could use up their 120 a
minute from outside (auth still answers 401). Option A: leave it. Option B: count it as unsigned once it
is more than a day past expiry. Recommend B.
**ANSWERED (prompt 50): B, with 10 minutes, not a day.** Built: past 10 minutes after expiry the token counts as unsigned.

## Milestone 13, session 5 (Hindsight and backups)

105. **A fourth network for Hindsight.** Q101 named `homelab`, `db` and `yeti-internal`. Hindsight reads
every personal fact, so it should have no route out, and `homelab` and `db` both have one. Built: an
external network made with `--internal`, `yeti-memory`, holding Hindsight, core, the worker, LiteLLM and
Postgres. The backup and restore containers use it too instead of `db`, for the same reason. Option A: keep it. Option B: put Hindsight on `db` and `homelab` and rely on its settings alone.
Recommend A.
**ANSWERED (prompt 51): A.** Keep `yeti-memory`.

106. **`yeti-embed` on Hindsight's key.** Prompt 50 limits the key to `yeti-private` and `yeti-embed`; the
spec has Hindsight run its embedder and reranker inside its own container, so only `yeti-private` is ever
called. Built: local models, the key as prompted. Option A: keep both roles on the key. Option B: limit it
to `yeti-private`. Recommend B: nothing uses the other.
**ANSWERED (prompt 51): B.** Hindsight's key allows `yeti-private` only.

107. **A reminder delivered after last night's backup fires again after a real restore.** The restored
database still has it as due. Option A: deliver it once more (built: a repeat is better than a silent
miss). Option B: restore marks every overdue reminder delivered. Recommend A.
**ANSWERED (prompt 51): A.** Deliver it once more.

## Milestone 13, session 6 (ready for the home run)

108. **Where the things a lost box takes with it live.** The TRD keeps a copy of `YETI_SECRET_KEY` outside
the box, in Arnav's own password manager. A restore also needs the rest of `.env`, the Backrest
repository password, Vaultwarden's and Authentik's backups and the APNs `.p8`, and the spec doesn't say
where those go, or that the password manager is not the Vaultwarden on the box. Option A: a password
manager that doesn't depend on the box (or a printed sheet) holds the secrets, and Vaultwarden's and
Authentik's backups go off the box. Option B: Backrest backs up those folders too, and only its
repository password is kept elsewhere. Recommend A, with the Backrest password on the sheet. The runbook
is written for A.
**ANSWERED (prompt 52): A.** Every secret in the runbook's "Secrets" table lives in a password manager
that doesn't run on the box (Apple Passwords works; the box's Vaultwarden doesn't count), a printed sheet
at home holds the Backrest repository password and the password manager's recovery, and Vaultwarden's
and Authentik's data go off the box encrypted, through Backrest.

109. **Which names does AdGuard rewrite?** Prompt 56 says "that one name". Recommend: `yeti.arnavbhattacharya.com`
alone. Core tells your own devices from the tunnel by their address, so YETI's name needs it, and
YETI's Caddy block serves no `auth.arnavbhattacharya.com`, which would break if rewritten to the box. Written
that way; say if Authentik's was meant too.
