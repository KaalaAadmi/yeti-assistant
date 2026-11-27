# YETI

A self-hosted household assistant. Python core in `core/`, the Discord bot in `discord/`. The web
app (`apps/web/`) is not in this repo yet. The spec lives in `docs/`; start with `AGENTS.md`.

## Run it on a Mac

One-time setup:

```bash
brew install bitwarden-cli dbmate        # credentials from Vaultwarden; migrations
cp .env.example .env                     # then fill in the lines marked PASTE
```

Postgres (database `yeti_dev`, user `yeti_dev`) and Valkey must be running on this Mac; see
`docs/01-dev-setup.md`. Without the four `BW_` lines every connector is fake, which is fine for a first run.

```bash
cd core && uv sync && uv run pytest                                   # no network, no keys
uv run uvicorn yeti.main:app --host 127.0.0.1 --port 8000 --reload   # migrates, loads credentials
cd ../discord && uv sync && uv run python -m yeti_discord             # token from Vaultwarden
```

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
