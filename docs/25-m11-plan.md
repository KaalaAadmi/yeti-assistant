# Milestone 11 plan: Discord, finished

Session prompt: `docs/24-m11-discord.md`. Branch `m11-discord`. Part A is already pushed.

## Order of work

Each step is one commit (or two) with tests.

1. This plan.
2. **B1.3** Reminders and timers go by DM to a linked member (outbox into `Delivery`).
3. **B1.1** Approval outcomes in Discord (migration 20, new outbox kind `discord_reply`, origin table, expiry sweep, bot sends the reply).
4. **B1.2** Buttons on `routine.notice` DMs (outbox carries buttons, new service-token route, bot renders buttons and checks who pressed).
5. **B1 matrix** One core test drives each P0 feature through the Discord entry as a linked partner and a linked flatmate.
6. **B2** `/link` and `/unlink` (migration 21, routes, passkey approval, bot slash commands, web screens).
7. **B3, B4** Privacy and approval tests, Discord eval cases.
8. README, `.env.example`, `HOME-TESTS.md` section 7, PROGRESS, QUESTIONS.

## Design

### B1.1 Approval outcome in Discord

- The bot already follows a turn until `done`. When `done.status` is `awaiting_approval` it now posts one `POST /v1/discord/origin` with `{turn_id, channel_id, message_id, dm}`. Core checks that the turn belongs to the caller, then stores a row in `discord_origins` (keyed by turn id).
- `ApprovalService` gets one optional hook, `on_closed(approval, text)`, called when an approval is rejected, runs, fails or expires.
- The hook (`yeti/discord_out.py`) looks up the origin of the approval's turn.
  - No origin means the request did not come from Discord. Nothing happens.
  - Private turn (`turns.data_class = private`) or a DM origin goes by `discord_dm` to the asker, with the full words (summary and result).
  - Anything else becomes an outbox row of kind `discord_reply` with the channel id and the message to reply to. The text is one of four fixed phrases. It never has the summary, a tool name, the result or a name.
  - The origin row is deleted when the outbox row is made. The outbox row clears its channel and message ids when it is acked or failed, and is deleted with the other old rows after 7 days.
- Expiry is found by a worker job `sweep_approvals` (every minute). It expires pending approvals past their time and calls the same hook.
- The bot's outbox loop sends `discord_reply` rows with `channel.fetch_message(...).reply(...)`, mentions off. If the message or channel is gone it calls `fail`.
- Rows are `{id, kind, discord_id, body, channel_id, reply_to_id, buttons}`. A `discord_reply` row has no `discord_id` (it is not for one person).

### B1.2 Buttons

- `notify` passes the buttons to the DM row. The row stores `{says, day, options}` as `buttons jsonb` (`says` is the routine kind, which decides planned or actual, as in the web app).
- The bot sends them as `discord.ui` buttons. The custom id is `office:<says>:<day>:<value>` (under 100 characters).
- A press calls `POST /v1/discord/office-day` with the service token and `X-Discord-User-Id` of the presser. Core runs the same code as the web `PUT /v1/office-days/{day}`. A person who is not a member, or a body the web route would refuse, is refused in the same way.
- The bot first checks that the presser is the person the DM was sent to (DMs only reach their owner, but the check is explicit and tested). It answers an outsider with nothing (ignored).
- A typed "home tomorrow" is unchanged: it is a chat turn.

### B1.3 Reminders and timers

- `Delivery` gets an optional `dm` callable. `_tell` DMs the person it is for (everyone with a Discord id when the reminder is for the house). Text is their own, so a DM is fine.
- The outbox is built before `Delivery` in `main.build_daily`.

### B2 Linking

- Migration 21: `discord_link_requests` as in `Data model.md` (`users.discord_id` already exists). Plus `discord_blocks (discord_id PK, cleared_at)` is not needed: the block is "three rejected rows for this Discord id". Arnav clears it by deleting those rows (`DELETE /v1/people/discord-blocks/{discord_id}`). See Q41.
- `POST /v1/discord/link {discord_id, user_id}` (service token). Order of checks: already linked, then blocked, then one pending, then the person must be an active household member who is not Arnav (the owner's Discord id is set in config). Returns 201 with the request, or a plain reason.
- `link.requested` goes to the chosen person as an event. `GET /v1/link-requests` lists theirs. `GET .../challenge` and `POST .../decision` reuse the passkey flow with the request id in place of an approval id.
- Approve sets `users.discord_id`. If that person had another account linked, it is replaced (the old Discord id simply has no user, so it is a guest). If the Discord id was linked to someone else it is moved. The result goes by `discord_dm` to the Discord account.
- Expiry after 1 hour is part of the same sweep job. Reject or expire sends a DM.
- `/unlink`: `POST /v1/discord/unlink` (bot, as the caller), `DELETE /v1/me/discord` (web, own), `DELETE /v1/people/{id}/discord` (Arnav).
- `GET /v1/discord/members` (service token): active household names for the select menu. Guests and removed people are left out.
- Bot: `discord.app_commands.CommandTree`, commands copied to the allowlisted guild only, synced at start-up. The select menu and the reply are ephemeral. The confirmation is a DM.

### B3, B4

Tests listed under each step. Eval cases with `channel: discord` go to `evals/main-agent.yaml`. They run at home.

## Feature matrix

Filled from `core/tests/test_discord_matrix.py` (core, real routes, scripted model) and the bot tests. See the table at the end of this file once the test has run.
