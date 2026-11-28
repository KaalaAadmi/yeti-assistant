# YETI

A self-hosted household assistant. Python core in `core/`, the Discord bot in `discord/`. The web
app (`apps/web/`) is not built yet. The spec lives in `docs/`; start with `AGENTS.md`.

## Two machines, one repo

Only `.env` differs. Code that works only with the homelab is a bug.

| | Work laptop | Home (personal laptop) |
|---|---|---|
| Homelab, Tailscale, real credentials | never | yes |
| `BW_*` | the local test Vaultwarden, or empty | the real `YETI` collection |
| `CONNECTORS_LIVE` | empty (everything fake) | as you like |
| `LITELLM_BASE_URL` | `http://localhost:4000` (`dev/litellm.yaml`) | `http://homelab:4000` |
| `LITELLM_API_KEY` | any placeholder, for example `local` | the `yeti-dev` key |
| Discord bot | "YETI Dev", in your test server | the real YETI bot, in Base Camp |

Start from `cp .env.example .env`. The example is the work-laptop setup: fill the lines marked PASTE
(`YETI_SECRET_KEY` and `YETI_DISCORD_SERVICE_TOKEN` with `openssl rand -hex 32`) and set
`LITELLM_API_KEY=local`. Leave `BW_CLIENTID`, `BW_CLIENTSECRET` and `BW_PASSWORD` empty and core
starts with every connector fake and one log line saying credentials are off.

At home change `BW_SERVER` to `https://vault.home.arnavbhattacharya.com`, fill the three `BW_` lines
from the real YETI account, set `LITELLM_BASE_URL=http://homelab:4000` and `LITELLM_API_KEY` to the
`yeti-dev` key, and choose `CONNECTORS_LIVE`. First check the real vault (prints names, masked
secrets and hosts, then exits):

```bash
cd core && uv run python -m yeti.credentials --check
```

## One-time setup (work laptop)

```bash
brew install bitwarden-cli dbmate gitleaks pre-commit
pre-commit install                       # gitleaks runs on every commit; fix a hit, never force it
```

Postgres and Valkey must be running on this Mac (see "Local services"). Then:

```bash
cd core && uv sync && uv run pytest                                   # no network, no keys
uv run uvicorn yeti.main:app --host 127.0.0.1 --port 8000 --reload   # migrates, loads credentials
cd ../discord && uv sync && uv run python -m yeti_discord             # token from the test vault
```

### The model gateway

Fake data only: this sends prompts to Groq. `yeti-fast` is `gpt-oss-20b`, `yeti-deep` is
`gpt-oss-120b`. `yeti-private` and `yeti-embed` are unmapped on purpose, so a private turn gets
YETI's "can't do that" reply.

```bash
export GROQ_API_KEY=...        # in your shell only, never in a file in this repo
uvx --from 'litellm[proxy]' litellm --config dev/litellm.yaml --host 127.0.0.1 --port 4000
```

### The test Vaultwarden

A throwaway vault on this laptop, `http://localhost:8222`, on 127.0.0.1 only, data in
`dev/vaultwarden/data/` (git-ignored). It holds test items only, never anything real. Needs Podman
(`brew install podman && podman machine init && podman machine start`) or Colima
(`brew install colima docker && colima start`). No Docker Desktop.

```bash
dev/vaultwarden/run.sh start      # also: stop, status
```

Then, once, in the browser at http://localhost:8222:

1. Create two accounts: yours (any email like `me@example.test`) and the bot's (`yeti@example.test`).
2. As yours: New organization "YETI Test" (free), and in it a collection named exactly `YETI`.
3. Invite `yeti@example.test` to the organization with access to the `YETI` collection, and **turn off
   "hide passwords"**. Log in as that account, accept the invitation, then confirm it as yourself
   under the organization's Members.
4. As `yeti@example.test`: Settings, Security, Keys, View API key. Those are `BW_CLIENTID` and
   `BW_CLIENTSECRET`; its master password is `BW_PASSWORD`. Put the three in `.env` with
   `BW_SERVER=http://localhost:8222` (plain http works for localhost only).
5. As yours, add Login items to the `YETI` collection, owned by the organization:
   - `discord`: password = the YETI Dev bot's token (see below).
   - `miniflux`, `sherpa`, `tfi`: any username, password `fake-test-token-1234567890`, URI
     `http://localhost:9`. These stay fake because `CONNECTORS_LIVE` is empty.
6. `cd core && uv run python -m yeti.credentials --check` should list the four items.

### The YETI Dev Discord bot

1. https://discord.com/developers/applications, New Application, "YETI Dev".
2. Bot, Reset Token, copy it into the `discord` item above. Turn on **Message Content Intent**.
3. OAuth2, URL Generator: scope `bot`; permissions View Channels, Send Messages, Read Message
   History, Add Reactions. Open the URL and add it to your test server (only you in it).
4. In Discord, Settings, Advanced, Developer Mode. Right-click the server, yourself and each channel
   to copy IDs into `DISCORD_GUILD_ID`, `DISCORD_OWNER_ID`, `DISCORD_ALLOWED_CHANNEL_IDS` and
   `DISCORD_ALWAYS_ANSWER_CHANNEL_IDS` in `.env`.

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

## Real or fake connectors

Development: a connector is live only if it is in `CONNECTORS_LIVE` and has an item in the Vaultwarden
`YETI` collection (or a URL, for `searxng` and `weather`). Everything else is fake and its answers
say "(demo data)". Live ones are read-only, except `home-assistant` and `email`. Start small:
`CONNECTORS_LIVE=searxng,weather,tfi,miniflux`.

## Credentials

Service secrets are never in `.env`. `yeti.credentials` reads them from Vaultwarden with `bw` (its
own data folder, `~/.cache/yeti/bw`), keeps an encrypted copy in Postgres, and refreshes every 6 hours
or on `POST /v1/admin/credentials/reload`.
