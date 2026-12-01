# Milestone 3 plan: live request status

Branch `m3-live-status`, from `main` after milestone 2. Every request shows what it is doing, live, in the web app and in Discord. Chat itself (`POST /v1/chat`, the SSE reply) does not change.

## What changes for a person

- In the web app, each running request shows one orb and a status word. A sub-agent shows as its own row under it. Both update live.
- In Discord, the bot posts one message per request and edits it as the status changes, at most about once a second. The final answer replaces the status.
- A private answer still goes by DM only. The channel message never holds anything private.
- A second app opened on the same account sees the same running requests. Reconnecting shows what is still running now, not a replay.

## Status

`queued → thinking → searching / using_tools → waiting_approval → writing → done / failed`

| State | Set when |
| --- | --- |
| `queued` | The turn is stored. |
| `thinking` | The model is working. Again after each tool answers. |
| `searching` | A read tool is running (`policy.risk_of` is `read`). |
| `using_tools` | A write or sensitive tool is running. |
| `waiting_approval` | A tool stopped for an approval. |
| `writing` | The first model text, or the "needs your approval" reply, is being written. |
| `done` | The turn finished with `ok` or `awaiting_approval`. |
| `failed` | The turn finished with `error` or `refused`. |

A turn that stops for an approval still ends `done`. The outcome (`turns.status = awaiting_approval`) travels on the terminal event as `outcome`, so the UI can say "Waiting for your approval". The approval itself is a separate row, so the order in the prompt holds. Several tools in one answer keep `using_tools` until the last one returns.

Each change is written to `turns.live_status`, to Valkey `request:<turn_id>` (24 hours), and sent as `request.status`. Repeats are dropped.

## Sub-agents

`agent_runs` is built as the spec has it. The main agent is a row with `parent_run_id` NULL. A sub-agent is a row with a parent. Only the main agent exists today, so no sub-agent rows appear, but `RequestStatus.agent_started / agent_set / agent_finished` are the whole shape and they publish `agent.status` with the model that answered. The model comes from the provider's answer (`response.model_name`), so it is the model that really answered, not the role alias. A main agent's `task` is the fixed text "Answer the request", so private input is not copied into a second table.

## Events

One `WS /v1/events` per signed-in person. Core publishes to the Valkey channel `events:<user_id>` and each socket subscribes to its own person's channel only. Payloads carry ids and words, never message text.

| Event | Sent to | Payload (besides `type`) |
| --- | --- | --- |
| `request.status` | the asker | `turn_id`, `conversation_id`, `channel`, `status`, `outcome` (terminal only), `snapshot` (reconnect only) |
| `agent.status` | the asker | `turn_id`, `run_id`, `parent_run_id`, `task`, `role`, `model`, `status`, `data_class` |
| `approval.created` | the approver, and anyone granted that area, except the asker | `approval_id`, `turn_id`, `category`, `area`, `summary`, `expires_at` |
| `approval.decided` | the asker, the approver and the decider | `approval_id`, `turn_id`, `status`, `outcome` |
| `presence.changed`, `budget.changed`, `alert.received` | Arnav only | not sent by anything yet |

The three owner-only types are filtered again at the socket, by role, so a later publisher that gets the recipients wrong still cannot leak them. `ready` is the first frame on a socket, sent once core is subscribed. A client waits for it before it sends a request, so nothing is missed.

**Reconnect.** After `ready`, core sends one `request.status` (with `snapshot: true`) and one `agent.status` per run, for each of that person's requests still running. The ids come from Postgres (`live_status` not terminal, last 15 minutes). The state comes from Valkey `request:<turn_id>` and falls back to Postgres if Valkey lost it. A start-up sweep marks turns left unfinished by a crash `failed`.

**`GET /v1/requests/{id}`** returns the status, the outcome and the sub-agents. A person gets their own, Arnav gets all, anyone else gets 404.

## Socket auth: a one-use ticket (Q21)

Browsers can't send `X-Dev-User` or an `Authorization` header on a WebSocket. `POST /v1/events/ticket` (signed in the usual way) returns a random ticket kept in Valkey for 30 seconds and used once (`GETDEL`). The socket connects with `?ticket=`. A cookie is not used: the web app and core are on different origins, and a cookie-authenticated socket is open to cross-site hijacking, because CORS does not apply to WebSockets. The ticket POST needs a header a foreign page can't send. It works unchanged with Authentik later: the POST takes the bearer token, and nothing else changes. The bot gets a ticket with its service token and `X-Discord-User-Id`, so it listens as the person it speaks for. A Discord guest has no account and no stream.

## Valkey

Core gets the `valkey` client (reason: pub/sub for events and live state; no other package does it). Everything goes through one small class, `yeti/live.py`, over a four-method `Bus` (`publish`, `subscribe`, `set` with a TTL, `get` and `take`). Tests use `MemoryBus` (no network). A contract test runs the real client when `VALKEY_TEST_URL` is set.

- The passkey registration challenge moves from the in-memory `Passkeys._registering` to Valkey `passkey:register:<user_id>` with a 5-minute TTL. That was the `ponytail:` there.
- Idempotency keys stay in Postgres (Q20).
- A Valkey failure never fails a request or an approval. Publishing and saving state log a warning and carry on. Registering a passkey needs Valkey and fails if it is down.

New keys not in the Data model tab: `ticket:<token>` (30 s) and `passkey:register:<user_id>` (5 min). Listed in the report.

## Request id

A client may send `request_id` in the `POST /v1/chat` body and core uses it as the turn id. The Discord bot needs it: its socket carries all of one person's requests, and the bot must follow only the one it asked for. The SSE reply is unchanged. The web app does not need it, since it shows every running request of the person.

## Web app

`src/api/events.ts` gets a ticket, opens the socket, reconnects with a growing delay, and keeps a map of requests. `Requests.tsx` draws one `ThinkingOrb` (library `thinking-orbs`, MIT, reason: the spec names it) per running request and one smaller one per sub-agent row. A finished request stays for two seconds. Orb states:

| Request state | Orb |
| --- | --- |
| queued | breathing |
| thinking | working |
| searching | searching |
| using_tools | connecting |
| waiting_approval | listening |
| writing | composing |
| done | solving |
| failed | breathing, paused |

## Discord

`CoreClient.watch(user_id)` gets a ticket, connects with `websockets` (reason: a WebSocket client; it is already installed with core's uvicorn), waits for `ready`, and yields events. If anything fails it yields nothing and the bot answers as before. `Handler` makes a `request_id`, opens the watch, then sends the chat. A `StatusMessage` posts one message on the first event and edits it, never faster than once a second (a timer flushes the latest text). `finish` cancels any pending edit and puts the answer in the same message (long answers: the first 2000 characters there, the rest as replies).

Private rule while status is shown: the channel message holds status words only. No tool names, no sub-agent task text, no model names, no answer. If the answer turns out private in a server channel, the status message becomes "I've sent that to you by DM." and the answer goes by DM. If the DM is closed, the channel is told why and still never gets the answer.

## Dev tool delay

`FAKE_TOOL_DELAY_MS` (default 0) makes a fake tool answer after that many milliseconds, so a request stays in `using_tools` long enough to watch. It only applies in development. In production it is ignored with the existing start-up warning, like `CONNECTORS_LIVE`.

## Migration `20250101000006_live_status.sql`

`turns.live_status` (CHECK on the 8 states, default `queued`, backfilled from `status`) and `agent_runs` as in the Data model tab. It has a down migration.

## Tests (no network, no keys)

Core:
- status order for a plain turn, a turn with a read tool, a turn with a write tool, a turn waiting for approval, and a failed turn;
- the same order is what is written to `turns.live_status`;
- no cross-person events, and owner-only types never reach a non-owner;
- a ticket works once, expires, and a bad one is refused;
- reconnect returns the current state of running requests, and nothing for finished ones;
- `GET /v1/requests/{id}` for own, Arnav (all), and someone else (404);
- approval events go to the right people;
- the passkey challenge lives in Valkey and lapses after 5 minutes;
- `FAKE_TOOL_DELAY_MS` applies in development and is ignored in production;
- a Valkey that is down does not fail a chat.

Discord: status then answer in one message; the edit throttle (never under 1 second apart, last status not lost, final answer after any pending edit); private answer by DM while status is shown, with the secret in no channel edit; no watch means the bot behaves as before.

Web: the reducer, a socket reconnect, one orb per request and one row per sub-agent.

## Not in this milestone

Sub-agents that really run (the `sem:agents` cap), phone push, an Approvals screen that live-refreshes from `approval.created` (the events are sent and tested; the screen still reads `GET /v1/approvals`), and Authentik sign-in.
