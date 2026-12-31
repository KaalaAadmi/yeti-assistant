# YETI

A self-hosted household assistant. Python core in `core/`, the Discord bot in `discord/`, the web
app in `apps/web/`. The spec lives in `docs/`; start with `AGENTS.md`.

## Arnav's Mac (the dev machine now)

What differs from the retired work laptop:

- This Mac has 8 GB. Before a cold test run (the phone suite above all), stop the Simulator and the
  dev servers: with swap nearly full, first-load tests time out. Jest is held to two workers.
- Tools come from Homebrew: `uv`, `dbmate`, `postgresql@17`, `pgvector`, `valkey`, `gitleaks`,
  `pre-commit`. Node comes from nvm (v24). Run `pre-commit install` once, for the secret scan.
- JavaScript uses `npm ci` in `apps/web`, `apps/mobile` and `packages/api-client`. There is no pnpm
  workspace.
- This Mac can reach the homelab. Agents keep Tailscale off and never call it. A VS Code port forward
  may be listening on 4000, so check who owns the port before starting LiteLLM there.
- Settings use `env_ignore_empty`, so an empty shell variable does **not** override `.env`.
  `apps/web/e2e/dev_core.py` skips `.env` altogether.
- `yeti_dev` cannot create databases. The SQL tests and web screenshots use a scratch cluster:

```bash
B=/opt/homebrew/opt/postgresql@17/bin; D=$(mktemp -d)
$B/initdb -D $D -U postgres --auth=trust && $B/pg_ctl -D $D -o "-p 5544 -k /tmp" -l $D/log start
$B/psql -h localhost -p 5544 -U postgres -c "create role yeti_dev login" \
  -c "create database yeti_scratch owner yeti_dev" -c "create database yeti_shots owner yeti_dev"
for d in yeti_scratch yeti_shots; do $B/psql -h localhost -p 5544 -U postgres -d $d -c "create extension vector"; done
DATABASE_URL="postgres://yeti_dev@localhost:5544/yeti_scratch?sslmode=disable" dbmate --no-dump-schema -d core/migrations up
(cd core && DATABASE_TEST_URL=postgresql://yeti_dev@localhost:5544/yeti_scratch uv run pytest)
```

Web screenshots, against real core with seeded fake data:

```bash
SHOTS_DATABASE_URL=postgresql+asyncpg://yeti_dev@localhost:5544/yeti_shots core/.venv/bin/python apps/web/e2e/dev_core.py
(cd apps/web && npm run dev)     # port 3000
(cd apps/web && node e2e/shoot.mjs owner ../../docs/design/built web- 1440 Today Home)
# the phone against the same core, on a booted Simulator with Metro running:
maestro test apps/mobile/e2e/p0_real.yaml
```

## Three setups

Same setting names in `.env` everywhere, only the values change. Code that works only with the
homelab is a bug. Rows marked ⚠️ also change behaviour. (The full table is in
`docs/Connectors and API.md`, "Settings per machine".)

| Setting                                         | Work laptop                                                      | Home laptop                                | Box (production)                                                               |
| ----------------------------------------------- | ---------------------------------------------------------------- | ------------------------------------------ | ------------------------------------------------------------------------------ |
| `YETI_ENV`                                      | `development`                                                    | `development`                              | `production` ⚠️ fakes off, read-only rule off, real recipients (with approval) |
| `DATABASE_URL`                                  | `postgresql+asyncpg://yeti_dev:yeti_dev@localhost:5433/yeti_dev` | same (its own local Postgres 17)           | `postgresql+asyncpg://yeti:<password>@postgres:5432/yeti`                      |
| `VALKEY_URL`                                    | `redis://localhost:6379/1`                                       | same                                       | `redis://yeti-valkey:6379/0` (YETI's own container)                            |
| `BW_SERVER`                                     | `https://localhost:8222` (test vault)                            | `https://vault.home.arnavbhattacharya.com` | same, via `extra_hosts`                                                        |
| `BW_CLIENTID`, `BW_CLIENTSECRET`, `BW_PASSWORD` | test vault's `yeti` user                                         | real `yeti` user                           | real `yeti` user                                                               |
| `BW_COLLECTION`                                 | `YETI`                                                           | `YETI`                                     | `YETI`                                                                         |
| `BW_CA_CERT`                                    | `$(mkcert -CAROOT)/rootCA.pem`                                   | empty                                      | empty                                                                          |
| `LITELLM_BASE_URL`                              | `http://localhost:4000`                                          | `http://localhost:4000`                    | `http://litellm:4000`                                                          |
| `LITELLM_API_KEY`                               | local gateway key                                                | local gateway key                          | empty ⚠️ read from the vault item `litellm`                                    |
| `DISCORD_*` IDs                                 | YETI Dev bot's server                                            | Base Camp                                  | Base Camp                                                                      |
| `SEARXNG_URL`                                   | empty: fake                                                      | `http://homelab:8089`                      | `http://searxng:8080`                                                          |
| `WEB_FETCH_BLOCKED_DOMAINS`                     | `arnavbhattacharya.com`                                          | same                                       | same                                                                           |
| `OBSIDIAN_VAULT_PATH`                           | `./dev-data/vault`                                               | `./dev-data/vault`                         | the real vault, mounted                                                        |
| `CONNECTORS_LIVE`                               | your choice                                                      | your choice                                | ignored ⚠️                                                                     |
| `DEV_EMAIL_TO`                                  | your address                                                     | your address                               | ignored ⚠️                                                                     |
| `MEDIA_LIVE_REQUESTS`                           | false                                                            | false (true to test a real request)        | ignored ⚠️                                                                     |
| `YETI_DEV_LOGIN`                                | on                                                               | on                                         | ignored ⚠️                                                                     |

In production core ignores these settings and logs one warning if any is set. The work
laptop has no Tailscale and no homelab credentials, ever, so every homelab connector stays fake
there. `yeti-private` has no model in `dev/litellm.yaml` on either laptop: private data is refused,
never sent to Groq. `.env.example` has the three values above every setting.

Start from `cp .env.example .env`, then fill the lines marked PASTE (`openssl rand -hex 32` for
`YETI_SECRET_KEY` and `YETI_DISCORD_SERVICE_TOKEN`). With `BW_CLIENTID`, `BW_CLIENTSECRET` and
`BW_PASSWORD` empty, core starts with every connector fake and one log line saying credentials are
off. At home, check the real vault first (prints names, masked secrets and hosts, then exits):

```bash
cd core && uv run python -m yeti.credentials --check
```

## One-time setup (work laptop)

```bash
brew install bitwarden-cli dbmate gitleaks pre-commit mkcert
pre-commit install                       # gitleaks runs on every commit; fix a hit, never force it
mkcert -install                          # a local CA your machine trusts, for the test vault
```

Postgres and Valkey must be running on this Mac (see "Local services"). Then:

```bash
cd core && uv sync && uv run pytest                                   # no network, no keys
uv run uvicorn yeti.main:app --no-proxy-headers --host 127.0.0.1 --port 8000 --reload   # migrates, loads credentials
uv run python -m yeti.worker                                          # second terminal: the clock (below)
cd ../discord && uv sync && uv run python -m yeti_discord             # token: YETI_DISCORD_BOT_TOKEN in .env
```

### Sign-in with tokens

The dev login is the everyday way in. Core also takes Authentik access tokens whenever
`OIDC_ISSUER_URL` and `OIDC_CLIENT_ID` are set. To try that with no Authentik:

```bash
cd core && uv run python -m tests.idp   # a test issuer on 127.0.0.1:9100; prints both settings
```

Put both settings in `.env`, restart core, and give the four seeded people their test accounts:

```bash
psql "<the dev database>" -c "update users set authentik_sub = role || '-sub'"
(cd apps/web && OIDC_ISSUER_URL=http://127.0.0.1:9100/application/o/yeti/ npm run dev)
```

"Sign in" then shows the issuer's list of people (`owner-sub` is Arnav). The phone app asks core for the
issuer, so it needs no setting of its own. The dev picker stays beside the button while `YETI_DEV_LOGIN` is
on, in development builds only. Both sign-ins checked for real (core with `YETI_DEV_LOGIN=false`):

```bash
(cd apps/web && NEXT_PUBLIC_YETI_CORE_URL=http://127.0.0.1:8000 npx next build && OIDC_ISSUER_URL=http://127.0.0.1:9100/application/o/yeti/ npx next start)
(cd apps/web && node e2e/signin.mjs)                    # in the system Chrome; fails on any CSP violation
maestro test apps/mobile/e2e/sign_in.yaml               # booted Simulator, Metro on 8081, core on localhost
```

Core runs with `--no-proxy-headers`, so that only `YETI_TRUSTED_PROXY` says where a
request came from. The tests run the permission rules with both kinds of sign-in.

### Network rules (production only)

With `YETI_ENV=production`, `core/yeti/network.py` decides who reaches which route: Tailscale-only
(owner screens and `/healthz`), the household's routes, and those for the bot and Home Assistant on the
box. A new route answers Tailscale only until it is listed, and `tests/test_network.py` fails until it
is. `core/yeti/limits.py` allows 120 calls a minute a person (600 for pictures) and 10 an address for
anything unsigned, counted in Valkey; the bot's own outbox calls have 600. Production also needs `YETI_TRUSTED_PROXY`, and stops at start-up
when LiteLLM does not list `yeti-fast`, `yeti-private` or `yeti-embed`. `deploy/litellm.yaml` is an
example gateway config whose local roles have no fallback. Posters are fetched by core from
`POSTER_HOSTS` only. None of this applies in development.

### The web app

```bash
cd apps/web && npm install
npm run dev                  # http://localhost:3000, talks to core on http://127.0.0.1:8000
npm test && npm run typecheck
npm run api                  # after changing core's routes: regenerates src/api/schema.d.ts
```

Needs `YETI_DEV_LOGIN=true` and `YETI_ALLOWED_ORIGINS=http://localhost:3000` in `.env` (both are in
`.env.example`). Pick one of the four fake people, then chat. Answers from fake data end with
"(demo data)". Only the owner sees the Connectors, Services, System and Usage pages. To invite someone,
the owner uses People; the link opens `/join` on `YETI_WEB_URL`. Change core's address with
`NEXT_PUBLIC_YETI_CORE_URL`. `typescript` is pinned to 5 because `openapi-typescript` 7 does not
work with TypeScript 7.

### The phone app (milestone 12)

`apps/mobile` is an Expo app (Expo Router, TypeScript). iOS first. The Android code is written but untested.
It is a development build, not Expo Go, because the approval key is a native module.

```bash
cd apps/mobile && npm install
npm test && npx tsc --noEmit
# Simulator (needs Xcode). Core must be running with YETI_DEV_LOGIN=true.
APP_VARIANT=development EXPO_PUBLIC_API_URL=http://localhost:8000 npx expo run:ios
```

- Sign-in is the dev picker: it lists `/v1/dev/users` and sends the pick as `X-Dev-User`.
- `EXPO_PUBLIC_API_URL` is core's address. Plain http is allowed only in the `development` profile, and
  only for that host. Preview and production builds need https.
- The Simulator has no Secure Enclave. "Register this iPhone" says "Approvals need a real iPhone" there.
  Chat, the picker, Settings and the screens all work in the Simulator. Face ID approval does not.
- Shared code lives in `packages/design-tokens` (colours, type, motion, generated from
  `docs/design/tokens.json` by `node build.mjs`) and `packages/api-client` (typed client and the stream
  reader). The web app keeps its own copy for now.

#### Core on the Tailscale address (home)

At work core listens on `127.0.0.1`, which a phone can't reach. At home the Mac must listen on its
Tailscale address so the iPhone can, and nothing else:

```bash
cd core && uv run uvicorn yeti.main:app --no-proxy-headers --host "$(tailscale ip -4)" --port 8000
```

Then set `EXPO_PUBLIC_API_URL=http://<mac-name>.<tailnet>.ts.net:8000` in the `development` profile of
`apps/mobile/eas.json`. Dev login must stay on at home until real sign-in lands, so anyone on your
tailnet can pick a person. Keep the tailnet to your own devices. `HOME-TESTS.md` section 8 has the steps.

#### Permissions and approvals (milestone 2)

Every tool call goes through one policy check and is written to the log. A guest gets no tools. A
flatmate or partner can ask for a sensitive action (for example "lock the front door"), and it
waits for approval. It runs once, after the right person approves it. A forbidden action never runs.
Discord and chat never approve. Discord only says "waiting for approval".

Approving happens in the web app with a passkey:

1. Open `http://localhost:3000` (the WebAuthn settings in `.env.example` assume this address and `localhost`).
2. Pick a person who can approve (Arnav, or someone Arnav has granted that area, for example `house_devices`), open
   **Approvals**, and press **Register this browser**. The browser asks for Touch ID or a security key.
3. Ask for the sensitive action as another person. It shows up under **Approvals**. Press **Approve**, confirm with the passkey,
   and the action runs once.

Screens: **Approvals** (everyone except guests), **History** (your own requests, or everyone's for Arnav),
**People** (Arnav only: add, change role, grant or withdraw one of five areas: `shared_calendar`, `shared_lists`, `shared_notes`, `house_routines`, `house_devices`, remove).
Routes: `GET /v1/history`, `GET /v1/approvals`, `GET /v1/approvals/{id}/challenge`,
`POST /v1/approvals/{id}/decision`, `/v1/passkeys`, `/v1/people`.

#### Live request status (milestone 3)

Core needs Valkey running now: it carries the events, each request's live state (24 hours) and the
one-use tickets that open a socket. If Valkey is down a chat still works; only the live view is lost.

Each signed-in person has one stream, `WS /v1/events`, with only their own events: `request.status`
(`queued`, `thinking`, `searching`, `using_tools`, `waiting_approval`, `writing`, `done`, `failed`),
`agent.status`, `approval.created` and `approval.decided`. A socket cannot send our sign-in header, so
the app first calls `POST /v1/events/ticket` and opens the socket with the ticket (30 seconds, once).
On reconnect the first frames are `ready`, then the state of what is still running. `GET /v1/requests/{id}`
returns one request (your own; Arnav sees all). The web app shows one orb per running request and a row
per sub-agent above the chat. In Discord the bot posts one status message per request and edits it at
most once a second, then replaces it with the answer. A private answer goes by DM and the channel only
says so.

To watch a request take its time, set `FAKE_TOOL_DELAY_MS=5000` in `.env` and ask for something that
uses a fake tool, for example "turn on the living room lights". It is development only and core
ignores it in production with a start-up warning.

### Reminders, timers and lists (milestone 6)

Core serves requests. A second process, `cd core && uv run python -m yeti.worker`, runs the clock on
Procrastinate (a job queue on Postgres, schema in migration 10). Without it nothing goes off, and
the vault is not re-read and idle conversations do not close. It runs five jobs, each with a lock so
a slow one never piles up: `tick` every second (timers, then reminders), `scan_vault` every 30 s,
`close_conversations` every 60 s, `purge_location` at 03:30 (events older than 90 days) and
`purge_removed` hourly (the 7-day deletion). A reminder is a row, so a restart loses nothing, and one
that came due while the worker was down goes out on the next start. Run two workers and a reminder
still goes out once.

Try it with core and the worker running:

```bash
curl -H 'X-Dev-User: owner' -X POST localhost:8000/v1/reminders -H 'content-type: application/json' \
  -d '{"text":"tea","when":"2030-01-01T09:00"}'          # a time with no zone means Dublin time
curl -H 'X-Dev-User: owner' -X POST localhost:8000/v1/timers -H 'content-type: application/json' \
  -d '{"minutes":1,"label":"pasta"}'
curl -H 'X-Dev-User: partner' -X POST localhost:8000/v1/dev/zone -H 'content-type: application/json' \
  -d '{"zone":"Home","event":"enter"}'                    # stands in for Home Assistant (dev only)
```

The web app shows a toast with Snooze and Done when a reminder goes off, and Reminders and Lists
pages. Push to the phone is a log line until milestone 12. For a real zone, set `HA_WEBHOOK_SECRET`.
Configure Home Assistant with a `rest_command` and an automation for zone enter/leave (using `!secret`):

```yaml
# configuration.yaml (or rest_commands.yaml)
rest_command:
  yeti_zone_event:
    url: "http://<yeti-host>:8000/v1/webhooks/ha"
    method: POST
    headers:
      Authorization: !secret yeti_authorization # in secrets.yaml: "Bearer <HA_WEBHOOK_SECRET>"
      Content-Type: "application/json"
    payload: '{"person": "{{ person }}", "zone": "{{ zone }}", "event": "{{ event }}"}'

# automations.yaml
automation:
  - alias: "YETI: Track Arnav Home Zone"
    trigger:
      - platform: zone
        entity_id: person.arnav
        zone: zone.home
        event: enter
        id: enter
      - platform: zone
        entity_id: person.arnav
        zone: zone.home
        event: leave
        id: leave
    action:
      - action: rest_command.yeti_zone_event
        data:
          person: "Arnav"
          zone: "Home"
          event: "{{ trigger.id }}"
```

A retried call finds the unique event on file and fires nothing twice.

### Mornings and office days (milestone 10)

The worker also runs the day: the 21:30 night-before question (Sunday to Thursday), the 19:00 office
check, leave-by every two minutes inside the 90 minutes before you leave, and the morning brief on
Up. Each routine's times are in Settings, Mornings. Nothing here sends to a channel. A routine's
words reach you in the app (a toast, and the Today screen) and as a Discord DM, which the bot picks
up from core's outbox every 15 seconds.

With no real connectors the weather, news, calendar and Luas and bus times are fake and every answer
ends "(demo data)". Real calendars come from Google, set up below.

The Discord bot waits on core's outbox with a 25 second long poll, so a DM arrives within a second or
two. A message nobody picks up expires, and a DM that cannot be sent is marked failed and shown in the
app. The wake state (up, asleep, away) comes from the phone signals below.

#### Google Calendar (milestone 10)

Read-only. YETI shows today's events in the brief and can look up events in chat. It never writes.

1. In Google Cloud, create a project and enable the Google Calendar API.
2. OAuth consent screen: user type External, then publish it to production. In Testing mode Google
   expires the tokens after 7 days.
3. Under Data Access, add `calendar.events.readonly` and `calendar.calendarlist.readonly`.
4. Create an OAuth client of type Web application. Add the redirect URI
   `http://localhost:8000/v1/connect/google/callback` (or your real address, and set
   `GOOGLE_REDIRECT_URI` to match).
5. Save the client ID and secret as the `google-oauth` item in the YETI vault collection (username =
   client ID, password = client secret). Never commit the downloaded `client_secret_*.json`.
6. In development add `google-oauth` to `CONNECTORS_LIVE`. Tests always use a fake Google.
7. Open Settings, Calendars, Connect, and tick the calendars to use.

Google shows an "unverified app" warning. That is fine for a private app. Disconnect revokes the
token at Google. Check myaccount.google.com, Security, Third-party connections.

To run a routine now, in development only:

```bash
curl -H 'X-Dev-User: owner' -X POST localhost:8000/v1/dev/routines/morning/run
curl -H 'X-Dev-User: owner' localhost:8000/v1/today
```

Whether you are up comes from three phone signals, sent by Home Assistant (the Companion app). They
are the charger, Sleep Focus, and a yes or no for "on the home Wi-Fi". The Wi-Fi's name is never
sent, and core refuses a body that has any other field. Use the same `HA_WEBHOOK_SECRET` as above:

```yaml
# rest_commands.yaml
rest_command:
  yeti_phone_signal:
    url: "http://<yeti-host>:8000/v1/webhooks/ha/phone"
    method: POST
    headers:
      Authorization: !secret yeti_authorization # in secrets.yaml: "Bearer <HA_WEBHOOK_SECRET>"
      Content-Type: "application/json"
    payload: '{"person": "{{ person }}", "signal": "{{ signal }}", "wifi_home": {{ wifi_home }} }'

# automations.yaml
automation:
  - alias: "YETI: phone signals for Arnav"
    trigger:
      - platform: state
        entity_id: sensor.arnavs_iphone_battery_state
        to: "Charging"
        id: charging_on
      - platform: state
        entity_id: sensor.arnavs_iphone_battery_state
        from: "Charging"
        id: charging_off
      - platform: state
        entity_id: binary_sensor.arnavs_iphone_focus
        to: "on"
        id: focus_on
      - platform: state
        entity_id: binary_sensor.arnavs_iphone_focus
        to: "off"
        id: focus_off
    action:
      - action: rest_command.yeti_phone_signal
        data:
          person: "<YETI name>"
          signal: "{{ trigger.id }}"
          wifi_home: "{{ 'true' if is_state('binary_sensor.arnavs_iphone_wifi_home', 'on') else 'false' }}"
```

`binary_sensor.arnavs_iphone_wifi_home` is a template sensor you make from the Companion app's Wi-Fi
connection sensor (`is_state` of the SSID against your home network), so only the yes or no leaves
Home Assistant. Entity names depend on your phone's name, so check them in Developer tools.

Removing a person (People, Remove) disables them at once and deletes their memories, personal
notes, reminders, personal lists and location data 7 days later. People shows who is waiting, with
Undo. The export link and the Authentik disable wait for milestone 13.

### Local services (work laptop)

Core needs Postgres 17 with `pgvector` and `pg_trgm`, and Valkey. Homebrew's `pgvector` bottle
supports only Postgres 18 and 19, so build it for 17 (a harmless linker warning is printed).

```bash
brew install postgresql@17 valkey
git clone --branch v0.8.1 https://github.com/pgvector/pgvector.git /tmp/pgvector-src
make -C /tmp/pgvector-src PG_CONFIG=/opt/homebrew/opt/postgresql@17/bin/pg_config
make -C /tmp/pgvector-src PG_CONFIG=/opt/homebrew/opt/postgresql@17/bin/pg_config install

# Port 5433 keeps any other Postgres on 5432 untouched.
printf "port = 5433\nlisten_addresses = '127.0.0.1'\n" >> /opt/homebrew/var/postgresql@17/postgresql.conf
brew services start postgresql@17
brew services start valkey
```

Create the role, database and extensions. This is safe to run twice.

```bash
/opt/homebrew/opt/postgresql@17/bin/psql -h 127.0.0.1 -p 5433 -d postgres -v ON_ERROR_STOP=1 <<'SQL'
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'yeti_dev') THEN
    CREATE ROLE yeti_dev LOGIN PASSWORD 'yeti_dev';
  END IF;
END $$;
SELECT 'CREATE DATABASE yeti_dev OWNER yeti_dev'
  WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'yeti_dev') \gexec
\c yeti_dev
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
SQL
```

The extensions need the superuser, which is why they are not in a migration. `.env.example` already
holds `DATABASE_URL` (port 5433) and `VALKEY_URL`. Check: `valkey-cli ping` prints `PONG`.
Everything in `yeti_dev` is fake data and can be dropped at any time.

### The model gateway

Fake data only: this sends prompts to Groq. `yeti-fast` is `gpt-oss-20b`, `yeti-deep` is
`gpt-oss-120b`. `yeti-private` is unmapped on purpose, so a private turn gets YETI's "can't do
that" reply. `yeti-embed` is Qwen3-Embedding-0.6B in Ollama on the laptop, so notes are embedded
locally and never sent to Groq. The gateway listens on 127.0.0.1 only. `yeti-stt` and `yeti-tts` (hold
to talk) are unmapped on purpose too: they must be local models with no fallback, so in development the
mic button says "Voice isn't set up here".

Embeddings (needed for vault and note search, otherwise search is keyword only with a warning):

```bash
brew install ollama
brew services start ollama
ollama pull qwen3-embedding:0.6b      # 1024 dimensions, the size the tables use
```

`LITELLM_API_KEY` in `.env` is the one copy of the gateway's key. Make it once, paste it into
`.env`, and never generate another (a new key will not match the old one and every call fails
with "No connected db"):

```bash
echo sk-$(openssl rand -hex 16)   # once only: paste the output as LITELLM_API_KEY= in .env
```

Every time you start the gateway, it reads the key from `.env`:

```bash
cd yeti-assistant              # the config path is relative to the project root
export GROQ_API_KEY=...        # in your shell only, never in a file in this repo
export LITELLM_MASTER_KEY=$(grep '^LITELLM_API_KEY=' .env | cut -d= -f2-)
uvx --from 'litellm[proxy]' litellm --config dev/litellm.yaml --host 127.0.0.1 --port 4000
```

YETI sends LiteLLM the role name and the prompt, nothing else. LiteLLM decides how each role
thinks and how long it may write, so core sets no thinking flag and no `max_tokens`. Core waits
30 s for `yeti-fast` and `yeti-private`, 120 s for `yeti-vision` and 300 s for `yeti-deep`,
`yeti-coder` and `yeti-writer`. Change one with `MODEL_TIMEOUT_<ROLE>` in `.env` (seconds).

### Memory (Hindsight)

Optional. With `HINDSIGHT_URL` empty, YETI has no memory and everything else works. The notes,
the vault and its proposals need no Hindsight.

Hindsight is pinned to `images.hindsight.ai/hindsight:1.3.0`, the full image with the embedder and
reranker inside (never `latest`). It runs from `dev/hindsight/compose.yaml`, locked down: no control
plane, no built-in MCP endpoint, no prompt copies, no Hugging Face calls, port on 127.0.0.1 only.
Its model calls go through the gateway as the role in `HINDSIGHT_LLM_ROLE` (default `yeti-fast` in
dev, and production refuses anything but `yeti-private`).

```bash
# once: its own database, next to yeti_dev (needs the pgvector extension, as yeti_dev does)
psql -p 5433 -d postgres -c 'CREATE DATABASE hindsight_dev OWNER yeti_dev'
psql -p 5433 -d hindsight_dev -c 'CREATE EXTENSION IF NOT EXISTS vector'
# Postgres must accept the container: listen_addresses = '*' and a pg_hba line for the Podman network
podman machine stop && podman machine set --memory 6144 && podman machine start   # the full image needs ~4 GiB
# If your shell exports DOCKER_HOST at Colima (check: echo $DOCKER_HOST), point it at Podman for this command,
# or compose reports "failed to connect to the docker API":
export DOCKER_HOST=unix://$(podman machine inspect --format '{{.ConnectionInfo.PodmanSocket.Path}}')
podman compose -f dev/hindsight/compose.yaml --env-file .env up -d
```

Then set `HINDSIGHT_URL=http://127.0.0.1:8888` in `.env`. To check the client against the real
service, run `HINDSIGHT_TEST_URL=http://127.0.0.1:8888 uv run pytest tests/test_hindsight_contract.py`
in `core/` (add `HINDSIGHT_TEST_API_KEY` if the server wants a key). On the box Hindsight is the
`yeti-hindsight` service of `deploy/compose.yaml`, and the smoke run holds that contract against it.

### Prompts and evals

The system prompts are Markdown files in `prompts/` (see `prompts/README.md`). Core reads them at
start-up and refuses to start if one is broken. Each person picks a personality and how YETI
addresses them in the web app's Settings.

`evals/*.yaml` hold the example requests, with the person, the room and what must happen. Run them
(they call the model, so fake data only; free tiers need the delay):

```bash
cd core
uv run python -m yeti.evals --delay 3            # every case, one at a time
uv run python -m yeti.evals --only main-agent    # one group or one case id
uv run python -m yeti.evals --compare            # exit 1 if a prompt's score fell since the last run
```

A case whose model role the gateway doesn't serve is skipped, and left out of the score. Each run
(of all groups or some) writes one row to `eval_runs`. `--compare` goes prompt by prompt: it
compares each prompt with the latest earlier run that scored it on the same models, and reports a
prompt with nothing to compare against without failing it. Run the evals before and after any edit
to `prompts/`.

If the provider runs out of tokens (Groq's free tier has a daily cap), the cases it could not answer
print `unavailable`, and the run exits 2 and stores nothing. Run again after the reset, or fewer
groups at a time with `--only`.

### The test Vaultwarden

A throwaway vault on this laptop, `https://localhost:8222`, on 127.0.0.1 only, data and its
certificate in `dev/vaultwarden/data/` (git-ignored). It holds test items only, never anything real.
It must be HTTPS even on localhost: the web vault and `bw` refuse plain http. Needs Podman
(`brew install podman && podman machine init && podman machine start`) or Colima
(`brew install colima docker && colima start`), plus mkcert from the setup above. No Docker Desktop.

```bash
dev/vaultwarden/run.sh start      # also: stop, status. Port 8222 must be free.
```

Put `BW_SERVER=https://localhost:8222` and `BW_CA_CERT=` the output of
`echo "$(mkcert -CAROOT)/rootCA.pem"` in `.env`. YETI passes that file to `bw` as
`NODE_EXTRA_CA_CERTS`; certificate checking is never turned off.

Then, once, in the browser at https://localhost:8222:

1. Create two accounts: yours (any email like `me@example.test`) and the bot's (`yeti@example.test`).
2. As yours: New organization "YETI Test" (free), and in it a collection named exactly `YETI`.
3. Invite `yeti@example.test` to the organization with access to the `YETI` collection and the
   permission **Can view** (not "Can view, except passwords": YETI must read the passwords). Log in as
   that account, accept the invitation, then confirm it as yourself under the organization's Members.
4. As `yeti@example.test`: Settings, Security, Keys, View API key. Those are `BW_CLIENTID` and
   `BW_CLIENTSECRET`; its master password is `BW_PASSWORD`. Put the three in `.env`.
5. As yours, add Login items to the `YETI` collection, owned by the organization:
   - `miniflux`, `sherpa`, `tfi`: any username, password `fake-test-token-1234567890`, URI
     `https://localhost:9`. These stay fake because `CONNECTORS_LIVE` is empty.
6. `cd core && uv run python -m yeti.credentials --check` should list the three items.

### Home Assistant (milestone 7)

Run a real one with demo devices. The config is in `dev/homeassistant/config/` (`default_config:` and `demo:`).

```sh
podman run -d --name yeti-ha -p 127.0.0.1:8123:8123 \
  -v "$PWD/dev/homeassistant/config:/config" ghcr.io/home-assistant/home-assistant:stable
```

Then in the browser at http://localhost:8123:

1. Create an owner, then a second non-admin user called `yeti` (Settings, People).
2. Add the **Model Context Protocol Server** integration. It cannot be set up from YAML. Through the
   API it is a config-entry flow with handler `mcp_server`.
3. Settings, Voice assistants, Expose: expose the devices YETI may see. A device that is not exposed
   is not offered and is refused.
4. Sign in as `yeti`, Profile, Security, create a long-lived access token.
5. In the test Vaultwarden, add a login to the `YETI` collection named `home-assistant`. Username
   `yeti`, password the token, URI `http://localhost:8123/api/mcp/assist`. The `yeti` bot account is
   read-only, so add it as the owner (web vault, https://localhost:8222).
6. Set `CONNECTORS_LIVE=home-assistant` and run `uv run python -m yeti.credentials --check`.

Use the Vaultwarden container you already have. `dev/vaultwarden/run.sh start` makes a new, empty one.

Rooms are Home Assistant areas, keyed by the area name. A job (`sync_rooms`, every 5 minutes) copies
them into the `rooms` table. It adds new areas and renames nothing you set: privacy and access are
kept. Who may enter a private room is the `room_access` table, edited in the Home screen by Arnav or
by the room's person. Making a room private to Arnav adds his partner by default.

Home Assistant has no alarm intent, so arming through Device control fails with "couldn't do that"
(Q35). The alarm rules are tested through the policy table and the fake house.

### Sherpa (milestone 8)

In development Sherpa is a fake that runs inside core (`connectors/fake_sherpa.py`), so search and
requests work with no setup. Its answers say "(demo data)". The `sherpa` item above can stay fake.

To use the real one at home:

1. Apply the Sherpa patch once, in the **homelab** repo (`KaalaAadmi/homelab-new`, Sherpa is `apps/sherpa`),
   not in YETI: `git am` it there, push, then rebuild the Sherpa container on the box. The patch file
   is in YETI's history (`git show eff49ca:docs/0001-Sherpa-API-record-a-YETI-person-without-Discord-unde.patch`).
   Check `curl http://homelab:8320/health`. Done on 8 December 2026 (homelab commit `52365a8`).
2. In Vaultwarden, set the `sherpa` item: password = Sherpa's API token, URI `http://homelab:8320`
   (`http://host.docker.internal:8320` when core runs in a container on the box).
3. Set `CONNECTORS_LIVE=sherpa`. Search, lists and the space report then work for real, read-only.
4. Add `MEDIA_LIVE_REQUESTS=true` only while you test a real request. It is ignored in production,
   where requests are always live.
5. The contract test is skipped unless both are set:
   `SHERPA_TEST_URL=... SHERPA_TEST_TOKEN=... uv run pytest tests/test_sherpa_contract.py`.

A job (`check_media`, every 15 minutes) tells a person once when their own request is available.
Requests made from Discord are left to Sherpa's own bot.

### The YETI Dev Discord bot

1. https://discord.com/developers/applications, New Application, "YETI Dev".
2. Bot, Reset Token, paste it into `YETI_DISCORD_BOT_TOKEN` in `.env` (not the vault: the bot never
   reads it). Turn on **Message Content Intent**.
3. OAuth2, URL Generator: scopes `bot` **and `applications.commands`** (the second is what lets the
   server show `/link` and `/unlink`); permissions View Channels, Read Message History, Send
   Messages, Send Messages in Threads, Create Public Threads, Embed Links, Attach Files, Add Reactions. Open the URL and add it to your test server (only you in it).

   **A bot added before milestone 11 has no `applications.commands` scope.** Build the URL again
   with both scopes and open it, choosing the same server. Discord then updates the bot in place:
   you don't kick it or reset its token, and nothing it remembers is lost. Restart the bot and its
   log says `2 slash commands registered`. If it says `could not register /link and /unlink`, the
   scope is missing.

4. In Discord, Settings, Advanced, Developer Mode. Right-click the server, yourself and each channel
   to copy IDs into `DISCORD_GUILD_ID`, `DISCORD_OWNER_ID`, `DISCORD_ALLOWED_CHANNEL_IDS` and
   `DISCORD_ALWAYS_ANSWER_CHANNEL_IDS` in `.env`.
5. Set `YETI_DISCORD_SERVICE_TOKEN` in `.env` (`openssl rand -hex 32`). Core and the bot read the same value.
6. Start core, then the bot, each in its own terminal:

```bash
cd core && uv run uvicorn yeti.main:app --no-proxy-headers --host 127.0.0.1 --port 8000
cd discord && uv run python -m yeti_discord
```

The bot registers `/link` and `/unlink` for the one server in `DISCORD_GUILD_ID` each time it starts
(not globally, so they show up at once and nowhere else). A flatmate types `/link`, picks their name
from a menu only they can see, and approves it with a passkey in the YETI web app within the hour;
the bot then says the result by DM. `/unlink` unlinks at once. You can unlink anyone, and clear a
block after three declined requests, from People.

The bot answers every message in the always-answer channels, and anywhere else on the list when
mentioned or replied to. It ignores every other channel and leaves any other server. Private answers
come by DM. Tests (no network, no Discord): `cd discord && uv run pytest`.

At start-up core logs one table with each connector's state: `live`, `live (read-only)`, `fake`,
`off (no credential)` or `off (unreachable)`. The owner sees the same at `GET /v1/health/connectors`.

In development, send `X-Dev-User: owner` (needs `YETI_DEV_LOGIN=true`) to call owner-only routes:

```bash
curl -H 'X-Dev-User: owner' localhost:8000/v1/health/connectors                  # 200, the list
curl -H 'X-Dev-User: flatmate' localhost:8000/v1/health/connectors               # 403, owner only
curl -H 'X-Dev-User: owner' -X POST localhost:8000/v1/admin/credentials/reload
```

The first time you point it at the real vault, check what it finds (prints names, masked secrets
and hosts only, then exits):

```bash
cd core && uv run python -m yeti.credentials --check
```

## Production: the box

Setting up, upgrading, rolling back, restoring and what to do when something is wrong:
[`docs/RUNBOOK.md`](docs/RUNBOOK.md). Images and the compose project are in [`deploy/`](deploy/README.md);
what has to change in the homelab's repo first is in
[`deploy/HOMELAB-CHANGES.md`](deploy/HOMELAB-CHANGES.md). `deploy/smoke.sh <registry> <tag>` runs the
built images as production on any machine with Docker. None of the development setup above applies there.

## Real or fake connectors

Development: a connector is live only if it is in `CONNECTORS_LIVE` and has an item in the Vaultwarden
`YETI` collection (or a URL, for `searxng` and `weather`). Everything else is fake and its answers
say "(demo data)". Live ones are read-only, except `home-assistant` and `email`. Start small:
`CONNECTORS_LIVE=searxng,weather,tfi,miniflux`.

## Credentials

Service secrets are never in `.env`. `yeti.credentials` reads them from Vaultwarden with `bw` (its
own data folder, `~/.cache/yeti/bw`), keeps an encrypted copy in Postgres, and refreshes every 6 hours
or on `POST /v1/admin/credentials/reload`.
