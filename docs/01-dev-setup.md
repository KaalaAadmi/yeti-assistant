# Prompt: make YETI run end to end in local development

You are working in the YETI repository (Python core in `core/`, Next.js web app in `apps/web/`).
YETI is a self-hosted household assistant. The spec is the source of truth; the rules below are
the parts of it this task touches. Read the existing code first, then make the changes. Keep
what already works; don't rewrite modules that already follow these rules.

## Goal

With only the `.env` below filled in, these commands must work on a fresh machine and give a
working text chat in the web app, talking to real models through LiteLLM:

```bash
cd core && uv sync && uv run pytest
uv run uvicorn yeti.main:app --host 127.0.0.1 --port 8000 --reload
cd ../apps/web && npm install && npm run dev
# optional, separate terminal:
cd ../../discord && uv sync && uv run python -m yeti_discord
```

## 1. Configuration

- One settings module (pydantic-settings) that loads `.env` from the **repo root** no matter
  which folder a command runs from. Every variable in the `.env` below exists there with the
  same name; remove settings that are no longer listed (direct provider keys,
  `OBSIDIAN_LIVESYNC_URL`, `VOICE_ENROLLMENT_DB`, `WYOMING_STT_*`, sandbox settings other than
  `GITHUB_TOKEN`, `DISCORD_TRIAGE_CHANNEL_ID`).
- Replace `.env.example` with the file below, unchanged. Make sure `.env` is in `.gitignore`.
- Required to start: `YETI_SECRET_KEY`, `DATABASE_URL`, `VALKEY_URL`, `LITELLM_BASE_URL`,
  `LITELLM_API_KEY`. If one is missing, exit at startup with one clear line naming it.
  Everything else is optional.
- At startup, log one table of every connector: `connected`, `mock (dev)` or `off (no key)`.
  Expose the same thing at `GET /v1/health/connectors` (owner only).

## 2. Models: LiteLLM roles only

- Every model call goes to `LITELLM_BASE_URL` (OpenAI-compatible, `/v1/chat/completions`
  and `/v1/embeddings`) with `LITELLM_API_KEY`. YETI never calls Groq, OpenRouter or Google
  directly and holds no provider keys.
- Model names are roles: `yeti-fast` (default), `yeti-deep` (multi-step and planning),
  `yeti-private`, `yeti-embed`, `yeti-vision`, `yeti-writer`, `yeti-coder`. LiteLLM decides
  which real model serves each role and handles fallbacks; YETI does no model fallback itself.
- Data classes: every tool and memory source is `public`, `personal` or `private`. Once any
  `private` data enters a turn, the rest of the turn uses `yeti-private` only. If
  `yeti-private` fails, YETI says it can't do that right now; it never retries on another role.
- Timeouts: 30 s for interactive calls. A failed call returns a short apology to the user and a
  logged error, never a stack trace in chat.

## 3. Mocks only in development

- Mock connectors (fake home, weather, transport, Sherpa, calendar) may run only when
  `YETI_ENV=development` and the connector has no key or URL. In any other environment a missing
  connector is `off`: its tools are not offered to the model at all.
- Every answer built from mock data is marked "(demo data)" in the app and logged as mocked, so
  fake bus times can never pass for real ones.
- `YETI_DEV_LOGIN=true` (development only) gives the web app a picker for four seeded fake users:
  owner, partner, flatmate, guest, each with the right permission level. Seed them in a migration
  that runs only in development. Outside development the flag is ignored and sign-in is
  Authentik OIDC (`OIDC_*`).

## 4. Connectors to fix

- **Sherpa:** base `SHERPA_API_URL` (port 8320), `Authorization: Bearer $SHERPA_API_TOKEN`,
  endpoints `GET /v1/search?kind=<movie|series|anime|music|book|comic|manga>&q=`,
  `POST /v1/request` (body includes `for: {discord_id, name}` naming who asked),
  `GET /v1/requests`, `/v1/downloads`, `/v1/space`. Read-only plus request; there is no delete.
- **Home Assistant:** REST and WebSocket with `HOME_ASSISTANT_TOKEN` (a non-admin user). Only
  lights, switches, scenes and `HA_VACUUM_ENTITY_ID`; locks and alarms are forbidden tools.
- **Weather:** Met Éireann's open forecast API at `MET_EIREANN_FORECAST_URL` with
  `lat=$HOME_LAT;long=$HOME_LON` (check the exact query format against Met Éireann's
  documentation before relying on it). Not the observations endpoint.
- **Transport:** NTA GTFS-Realtime with `TFI_API_KEY` in the header the NTA developer portal
  shows for that API; stops from `TFI_STOP_IDS`. Cache responses for 30 s.
- **Web research:** SearXNG at `SEARXNG_URL` (`/search?format=json`); fetched pages are wrapped
  as untrusted data, never instructions.
- **Memory:** read and write the Markdown folder at `OBSIDIAN_VAULT_PATH`; YETI writes freely
  only inside `YETI/`. Create `dev-data/vault/` with a few fake notes (and commit them) so
  memory works in development.
- **Music Assistant:** `MUSIC_ASSISTANT_URL`; optional, `off` if unreachable.

## 5. Discord bot: a separate thin client with a channel allowlist

- Move the bot into its own package, `discord/` (`yeti_discord`), run as its own process. It
  holds `DISCORD_BOT_TOKEN`; core does not. The bot calls core's normal app API at
  `YETI_CORE_URL` with `Authorization: Bearer $YETI_DISCORD_SERVICE_TOKEN` and an
  `X-Discord-User-Id` header for the person it speaks for. Core accepts that header only with the
  service token, and maps it through `users.discord_id`; unlinked members get guest permissions.
- **Allowlist, enforced in code as well as by Discord permissions:**
  - Ignore every message, reaction and command from a channel (or thread whose parent channel) is
    not in `DISCORD_ALLOWED_CHANNEL_IDS`, before any processing or logging.
  - In `DISCORD_ALWAYS_ANSWER_CHANNEL_IDS`, answer every message. In the other allowed channels,
    answer when mentioned or replied to; otherwise run a cheap prefilter (drop bots, short
    chatter, muted channels) and send only likely questions to core's
    `POST /v1/discord/triage`, at most 30 an hour. Speak at most once per thread, only when
    triage is confident.
  - DMs only if `DISCORD_ALLOW_DMS=true`, and only from linked users or `DISCORD_OWNER_ID`.
  - Messages from any guild other than `DISCORD_GUILD_ID` are ignored, and the bot leaves any
    other guild it is added to.
  - "Not now, YETI" or a 🤫 reaction mutes the bot in that channel for an hour.
- Private answers (health, money, private notes) are sent by DM only, never in a channel.
- Discord never approves anything: risky actions create an approval on the approver's own
  device (in development, the web app's passkey), and the bot only shows that it's waiting
  and then the result.
- Request status: one message edited as the turn progresses (thinking, sub-agent steps, answer).
- `/link` lists the household's names; picking one creates a link request that the chosen person
  approves in their app. One pending request per Discord account; three refusals block it.

## 6. Tests (all must pass with no network and no keys)

- Settings: missing required values fail with the right message; `.env` is found from any folder.
- Mocks: allowed in development, refused (connector `off`) when `YETI_ENV=production`.
- LiteLLM: calls use role names and the virtual key; a private turn never uses another role.
- Sherpa client against mocked HTTP (respx): paths, bearer header, `for` field.
- Discord: messages from non-allowed channels, other guilds and unlinked DMs are dropped before
  any call to core; always-answer channels skip triage; the triage rate limit holds.
- One end-to-end test: a dev user asks "turn on the living room lights" and the fake Home
  Assistant receives the call.

## Rules

- Never commit `.env`, tokens or real personal data. Don't print secrets in logs.
- No Docker socket, Portainer, Authentik admin, Cloudflare or torrent access anywhere.
- Migrations stay plain SQL in `core/migrations/`, applied with dbmate on startup.
- When done, reply with: what changed, the exact commands to run, anything you couldn't do and
  why, and any assumption you made.

## The `.env.example` to use

```dotenv
# =============================================================================
# YETI - local development .env
# Save as .env in the root of the yeti repo. Never commit it.
# Rules: one value per line, no spaces around "=", never a comment on the same
# line as a value. Lines marked PASTE are the only ones you fill in.
# =============================================================================

# --- Core ---------------------------------------------------------------------
YETI_ENV=development
YETI_HOST=127.0.0.1
YETI_PORT=8000
# PASTE: run  openssl rand -hex 32
YETI_SECRET_KEY=
YETI_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
# Development only: lets the web app sign in as one of the seeded fake users
# (owner, partner, flatmate, guest) without Authentik. Ignored unless YETI_ENV=development.
YETI_DEV_LOGIN=true

# --- Database and cache (on this machine; see the setup steps) ----------------
DATABASE_URL=postgresql+asyncpg://yeti_dev:yeti_dev@localhost:5432/yeti_dev
# Database 1 is YETI dev's; 0 stays free for production later
VALKEY_URL=redis://localhost:6379/1

# --- Models: LiteLLM only -----------------------------------------------------
# YETI asks LiteLLM for roles (yeti-fast, yeti-deep, yeti-private, yeti-embed...).
# Provider keys (Groq, OpenRouter, Gemini) go in the homelab's docker/ai/.env, never here.
LITELLM_BASE_URL=http://homelab:4000
# PASTE: the yeti-dev virtual key you generate on the K8 Plus (setup step 3)
LITELLM_API_KEY=

# --- Sign-in (Authentik), for later -------------------------------------------
# Leave empty while YETI_DEV_LOGIN=true
OIDC_ISSUER_URL=
OIDC_CLIENT_ID=
OIDC_CLIENT_SECRET=

# --- Approvals (passkeys in the web app) --------------------------------------
WEBAUTHN_RP_ID=localhost
WEBAUTHN_RP_NAME=YETI
WEBAUTHN_ORIGIN=http://localhost:3000

# --- Discord: the YETI bot (separate process, optional for now) ---------------
# Shared secret between core and the bot. PASTE: run  openssl rand -hex 32
YETI_DISCORD_SERVICE_TOKEN=
# The bot reaches core here
YETI_CORE_URL=http://127.0.0.1:8000
# PASTE: YETI application -> Bot -> Reset Token
DISCORD_BOT_TOKEN=
# PASTE: right-click Base Camp -> Copy Server ID
DISCORD_GUILD_ID=
# PASTE: right-click yourself -> Copy User ID
DISCORD_OWNER_ID=
# PASTE: comma-separated channel IDs the bot may read at all (for example #yeti,#homelab,#requests)
DISCORD_ALLOWED_CHANNEL_IDS=
# PASTE: the subset where it answers every message without being mentioned (#yeti,#homelab)
DISCORD_ALWAYS_ANSWER_CHANNEL_IDS=
DISCORD_ALLOW_DMS=true

# --- Home Assistant (token of a non-admin "yeti" user in HA) ------------------
HOME_ASSISTANT_URL=http://homelab:8123
# PASTE: log in to HA as the yeti user -> Profile -> Security -> Long-lived access tokens
HOME_ASSISTANT_TOKEN=
MUSIC_ASSISTANT_URL=http://homelab:8095
# Check the real entity ID in HA once the Dreame integration is added
HA_VACUUM_ENTITY_ID=vacuum.dreame_x50_ultra

# --- Media (Sherpa) -----------------------------------------------------------
SHERPA_API_URL=http://homelab:8320
# PASTE: SHERPA_API_TOKEN from docker/sherpa/.env on the K8 Plus
SHERPA_API_TOKEN=

# --- Web research -------------------------------------------------------------
SEARXNG_URL=http://homelab:8089

# --- Transport (TFI GTFS-Realtime) --------------------------------------------
# PASTE: the Primary key from developer.nationaltransport.ie (keep Secondary as the spare)
TFI_API_KEY=
# Comma-separated stop IDs you use; check each one on transportforireland.ie
TFI_STOP_IDS=8220DB000785

# --- Weather (Met Eireann forecast, no key) -----------------------------------
MET_EIREANN_FORECAST_URL=http://openaccess.pf.api.met.ie/metno-wdb2ts/locationforecast
# Dublin city centre; change to your area if you like
HOME_LAT=53.3498
HOME_LON=-6.2603

# --- News ---------------------------------------------------------------------
MINIFLUX_URL=http://homelab:8085
# Optional. Miniflux -> Settings -> API Keys
MINIFLUX_API_KEY=

# --- Memory -------------------------------------------------------------------
# Development uses the fake vault in the repo, never your real vault
OBSIDIAN_VAULT_PATH=./dev-data/vault

# --- Not used yet (leave empty) -----------------------------------------------
# Firefly, Fitbit, Paperless: private data, only once yeti-private runs locally
FIREFLY_URL=
FIREFLY_TOKEN=
PAPERLESS_URL=
# Voice (P1) and coding sandbox (waits for the AI box)
YETI_STT_URL=
GITHUB_TOKEN=
```
