# Prompt 2: credentials from Vaultwarden, real or fake connectors, email

You are working in the YETI repository (Python core in `core/`, Next.js web app in `apps/web/`,
Discord bot in `discord/`). YETI is a self-hosted household assistant. The spec ("YETI – product
and technical spec") is the source of truth, and "YETI – service access setup" says how YETI gets
its credentials; the rules below are the parts this task touches. The first setup prompt's work
(settings module, LiteLLM roles, dev login, the thin Discord bot) is already in place: keep it,
and change only what this prompt says. Read the existing code first.

## Goal

With only the new `.env` below filled in, these must work on Arnav's Mac:

```bash
cd core && uv sync && uv run pytest          # no network, no keys
uv run uvicorn yeti.main:app --host 127.0.0.1 --port 8000 --reload
cd ../apps/web && npm install && npm run dev
cd ../../discord && uv sync && uv run python -m yeti_discord
```

At start-up YETI reads every service credential from Vaultwarden, logs one table of connectors,
and the web app chat works, with each connector either real or fake as `.env` says.

## 1. Settings

- Replace `.env.example` with the file at the end, unchanged. Remove every setting that is no
  longer in it: `HOME_ASSISTANT_URL`, `HOME_ASSISTANT_TOKEN`, `HA_VACUUM_ENTITY_ID`,
  `MUSIC_ASSISTANT_URL`, `SHERPA_API_URL`, `SHERPA_API_TOKEN`, `TFI_API_KEY`, `MINIFLUX_URL`,
  `MINIFLUX_API_KEY`, `DISCORD_BOT_TOKEN`, `OIDC_CLIENT_SECRET`, `FIREFLY_*`, `PAPERLESS_URL`,
  `YETI_STT_URL`, `GITHUB_TOKEN`.
- Required to start: `YETI_SECRET_KEY`, `DATABASE_URL`, `VALKEY_URL`, `LITELLM_BASE_URL`,
  `LITELLM_API_KEY`. The `BW_*` settings are optional: without them every connector is fake
  (development) or off (anywhere else).

## 2. Credentials: one loader, read from Vaultwarden

A module `yeti.credentials` that every connector (and the Discord bot) uses. Nothing else in the
code reads a token from the environment.

- **Source:** the Vaultwarden collection named `BW_COLLECTION` (`YETI`), read with the Bitwarden
  CLI (`bw`), which works with Vaultwarden. Run it as a subprocess with its own data folder
  (`BITWARDENCLI_APPDATA_DIR` set to `~/.cache/yeti/bw`), so it never touches Arnav's own `bw`
  login: `bw config server $BW_SERVER`, `bw login --apikey` (reads `BW_CLIENTID` and
  `BW_CLIENTSECRET` from the environment), `bw unlock --passwordenv BW_PASSWORD --raw` for the
  session, `bw sync`, then `bw list collections` to find the collection's id by name and
  `bw list items --collectionid <id>`. Pass secrets through the environment, never as arguments.
- **What an item gives:** one Login item per service. Key = the item's **name**, exactly.
  `username` = `login.username` (may be empty), `secret` = `login.password`, `base_url` = the
  first `login.uris[].uri`. Names in use: `home-assistant`, `kan`, `mealie`, `jellyfin`,
  `music-assistant`, `miniflux`, `n8n`, `uptime-kuma`, `speedtest-tracker`, `sherpa`, `litellm`,
  `discord`, `tfi`, `email`. Later: `firefly-proxy`, `authentik-oidc`, `google-oauth`, `github`.
  Unknown names are ignored; a missing name means that connector has no credential.
- **Cache:** after each successful read, store the items in the `credential_cache` table (Data
  model tab of the spec), each secret encrypted with a key derived from `YETI_SECRET_KEY`
  (Fernet or AES-GCM). If Vaultwarden can't be reached at start-up, use the
  cache and log one warning; with no cache either, connectors without credentials are fake
  (development) or off. Re-read every 6 hours and on `POST /v1/admin/credentials/reload` (owner
  only). YETI never writes to the vault.
- **Secrets never leave this module in readable form:** no secret in any log line, error message,
  exception text, API response or model prompt. Mask them (`sk-…a1b2`) wherever a value must be
  shown. `GET /v1/health/connectors` lists names and states, never values.
- **LiteLLM:** in development the key is `LITELLM_API_KEY` from `.env` (the `yeti-dev` key with a
  small budget). Outside development it is the `litellm` item's password.
- **Discord bot:** reads the `discord` item through the same module (it can import `yeti.credentials`
  or call core's loader); its token is never in `.env`.

## 3. Real or fake connectors

- **Development** (`YETI_ENV=development`): a connector is **live** only if its name is listed in
  `CONNECTORS_LIVE` and it has what it needs (an item, or a URL for `searxng` and `weather`).
  Every other connector runs **fake**. Anything else: a connector with credentials is live, one
  without is **off** and its tools are not offered to the model at all. Fakes never run outside
  development.
- **Live in development is read-only:** tools that change something are not offered for a live
  connector in development, with two exceptions: `home-assistant` (Home Assistant itself limits it
  to the devices Arnav exposed) and `email` (always redirected, see section 5). For example a live
  `sherpa` can search but not request, a live `kan` can read cards but not create them.
- Every answer built from fake data is marked "(demo data)" in the app and logged as fake, so fake
  bus times can never pass for real ones.
- Start-up logs one table: each connector with `live`, `live (read-only)`, `fake`,
  `off (no credential)` or `off (unreachable)`, and its base URL host (no secrets). Same at
  `GET /v1/health/connectors`.
- Base URLs come from the item's URI. From the Mac they are `http://homelab:<port>`; on the box
  they become container addresses (see "Addresses" under Connectors in the spec), so nothing in
  code may assume a host or port. Scrutiny and Prometheus have no port on the box: from the Mac
  they are always fake.

## 4. Home Assistant through its Device control URL only

- The `home-assistant` item's URI is Home Assistant's Model Context Protocol **Device control**
  URL (it ends in `/api/mcp/assist`); its password is the long-lived token of the non-admin `yeti`
  user. YETI is an MCP client of that URL (streamable HTTP, `Authorization: Bearer <token>`): it
  lists the tools Home Assistant offers there and calls them. That URL only sees entities exposed
  to voice assistants.
- Never call Home Assistant's REST (`/api/services`, `/api/states`) or WebSocket API with this
  token: Home Assistant has no per-user entity limits, so the same token there could reach every
  entity. Add a test that fails if the Home Assistant client builds any URL that isn't the item's
  URI.
- Drop the old lights/switches/vacuum allowlist and `HA_VACUUM_ENTITY_ID`; what's exposed in Home
  Assistant is the allowlist. Locks, alarms and cameras stay unexposed by Arnav, and YETI still
  refuses any tool whose name or target mentions lock, alarm, door or garage without an approval.
- The fake Home Assistant implements the same MCP tools (turn on/off, set brightness, get state)
  for a fake house.

## 5. Email: a new connector

- **What it is:** YETI's own mailbox (a Yahoo address), the `email` item: `username` = the
  address, `secret` = a Yahoo app password, URI `smtps://smtp.mail.yahoo.com:465`. Send with
  `aiosmtplib` over implicit TLS, plain text (HTML optional), `From:` the item's username.
- **Who it may email:** only people linked to YETI. The tool takes a person, never an address:
  `email.send(person, subject, body)`, where `person` is a household member with an email address
  in their YETI profile (`users.email`, set by that person). No free-form address, no CC/BCC, no
  attachments for now. Asking YETI to email anyone else gets a plain "I can only email people in
  the house".
- **Approval:** every send is a `sensitive` tool call at first: it creates an approval on the
  owner's device showing recipient, subject and body, and sends only once approved. Keep it behind
  a setting (`email.require_approval`, default true) so it can be relaxed later for messages to the
  owner only.
- **Data class:** email leaves the house through Yahoo, so a turn that has touched `private` data
  (health, finance, private notes) may not send email. Refuse and offer to send it in the app or
  by Discord DM instead.
- **Limits:** at most 20 emails a day in total, each logged in `email_log` (recipient, subject,
  time; never the body). `users.email` and `email_log` are in the spec's Data model tab.
- **Development:** every email goes to `DEV_EMAIL_TO` whoever it was meant for, with
  `[YETI dev] (for <name>)` prefixed to the subject. If `DEV_EMAIL_TO` is empty, email is fake.
- **Spec:** the Connectors tab of the spec has the email connector; follow it where it says more.

## 6. Tests (all must pass with no network and no keys)

- Credentials: parse `bw` JSON from a mocked subprocess; pick the collection by name; item name
  → username/secret/base_url; the CLI gets its own data folder and secrets only via environment;
  cache used when the CLI fails; no secret appears in captured logs (assert on every log record).
- Modes: listed + credential → live; unlisted → fake; production without credential → off and
  its tools absent; live in development offers no write tools except Home Assistant and email.
- Home Assistant: only the item's URI is ever requested.
- Email: refuses addresses and people without `users.email`; needs an approval; refused after
  private data in the turn; redirected to `DEV_EMAIL_TO` with the subject prefix in development;
  the daily limit holds.
- Keep every existing test passing.

## Rules

- Never commit `.env`, tokens, cache files or real personal data. Never print secrets.
- No Docker socket, Portainer, Authentik admin, Cloudflare or torrent access anywhere.
- Migrations stay plain SQL in `core/migrations/`, applied with dbmate on start-up.
- When done, reply with: what changed, the exact commands to run, anything you couldn't do and
  why, and any assumption you made.

## The `.env.example` to use

```dotenv
# =============================================================================
# YETI - local development .env
# Save as .env in the root of the yeti repo. Never commit it.
# Rules: one value per line, no spaces around "=", never a comment on the same
# line as a value. Lines marked PASTE are the only ones you fill in.
#
# Service tokens are NOT in this file. YETI reads them at start-up from the
# YETI collection in Vaultwarden (see "YETI - service access setup"). This file
# holds only YETI's own settings and the four BW_ lines that open the collection.
# =============================================================================

# --- Core ---------------------------------------------------------------------
YETI_ENV=development
YETI_HOST=127.0.0.1
YETI_PORT=8000
# PASTE: run  openssl rand -hex 32   (also encrypts YETI's cached copy of the credentials)
YETI_SECRET_KEY=
YETI_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
# Development only: lets the web app sign in as one of the seeded fake users
# (owner, partner, flatmate, guest) without Authentik. Ignored unless YETI_ENV=development.
YETI_DEV_LOGIN=true

# --- Database and cache (on this machine) -------------------------------------
DATABASE_URL=postgresql+asyncpg://yeti_dev:yeti_dev@localhost:5432/yeti_dev
# Database 1 is YETI dev's; 0 stays free for production later
VALKEY_URL=redis://localhost:6379/1

# --- Credentials: the YETI collection in Vaultwarden --------------------------
# Needs the Bitwarden CLI on this machine:  brew install bitwarden-cli
BW_SERVER=https://vault.home.arnavbhattacharya.com
# PASTE: logged in to Vaultwarden as YETI -> Settings -> Security -> Keys -> View API key
BW_CLIENTID=
# PASTE: same page
BW_CLIENTSECRET=
# PASTE: YETI's Vaultwarden master password
BW_PASSWORD=
BW_COLLECTION=YETI

# --- Real or fake connectors (development only) -------------------------------
# Connectors listed here talk to the real app; every other one uses fake data.
# Names are the Vaultwarden item names plus the key-less ones (searxng, weather).
# Live connectors are read-only in development, except home-assistant (only the
# devices you exposed) and email (only to DEV_EMAIL_TO). Start small, for example:
#   CONNECTORS_LIVE=searxng,weather,tfi,miniflux
CONNECTORS_LIVE=
# PASTE: your own email address. In development every email YETI sends goes here,
# whoever it was meant for, with "[YETI dev]" in the subject.
DEV_EMAIL_TO=

# --- Models: LiteLLM only -----------------------------------------------------
# YETI asks LiteLLM for roles (yeti-fast, yeti-deep, yeti-private, yeti-embed...).
# Provider keys (Groq, OpenRouter, Gemini) go in the homelab's docker/ai/.env, never here.
LITELLM_BASE_URL=http://homelab:4000
# PASTE: the yeti-dev virtual key (small budget). The "litellm" item in Vaultwarden
# holds the separate yeti key, used only once YETI runs on the box.
LITELLM_API_KEY=

# --- Sign-in (Authentik), for later -------------------------------------------
# Leave empty while YETI_DEV_LOGIN=true
OIDC_ISSUER_URL=
OIDC_CLIENT_ID=

# --- Approvals (passkeys in the web app) --------------------------------------
WEBAUTHN_RP_ID=localhost
WEBAUTHN_RP_NAME=YETI
WEBAUTHN_ORIGIN=http://localhost:3000

# --- Discord: the YETI bot (separate process) ---------------------------------
# The bot's token comes from the "discord" item in Vaultwarden.
# Shared secret between core and the bot. PASTE: run  openssl rand -hex 32
YETI_DISCORD_SERVICE_TOKEN=
# The bot reaches core here
YETI_CORE_URL=http://127.0.0.1:8000
# PASTE: right-click Base Camp -> Copy Server ID
DISCORD_GUILD_ID=
# PASTE: right-click yourself -> Copy User ID
DISCORD_OWNER_ID=
# PASTE: comma-separated channel IDs the bot may read at all (for example #yeti,#homelab,#requests)
DISCORD_ALLOWED_CHANNEL_IDS=
# PASTE: the subset where it answers every message without being mentioned (#yeti,#homelab)
DISCORD_ALWAYS_ANSWER_CHANNEL_IDS=
DISCORD_ALLOW_DMS=true

# --- Services with no credential ----------------------------------------------
# Web research
SEARXNG_URL=http://homelab:8089
# Weather: Met Eireann forecast, no key. Dublin city centre; change to your area if you like
MET_EIREANN_FORECAST_URL=http://openaccess.pf.api.met.ie/metno-wdb2ts/locationforecast
HOME_LAT=53.3498
HOME_LON=-6.2603
# Transport: the key is the "tfi" item; these are the stops you use (check on transportforireland.ie)
TFI_STOP_IDS=8220DB000785

# --- Memory -------------------------------------------------------------------
# Development uses the fake vault in the repo, never your real Obsidian vault
OBSIDIAN_VAULT_PATH=./dev-data/vault
```
