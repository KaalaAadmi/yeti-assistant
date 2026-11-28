# Progress

## Prompt 2: credentials, connector modes, Home Assistant, email

**Milestone.** Credentials come from the Vaultwarden `YETI` collection. Connectors are fake unless listed in `CONNECTORS_LIVE`.

**Done**
- Repo skeleton, settings, two dbmate migrations (`users`; `credential_cache`, `users.email`, `email_log`).
- `credentials.py`: `bw` runner, encrypted cache with fallback, masking, no secrets in logs.
- Connector registry with modes (live, fake, off) and per-risk tool offers.
- Home Assistant over the Device control URL only. Sensitive targets need approval.
- Email connector: 20 a day, approval needed, private data refused, dev redirect to `DEV_EMAIL_TO`.
- API: `/healthz`, owner-only `/v1/health/connectors` and `/v1/admin/credentials/reload`.
- Discord entry point loads its token (no bot yet).
- Tests: core 81 passed, discord 3 passed. Ruff clean.

**Left**
- Real Home Assistant, email and other connector clients beyond the fakes.
- Approval flow (milestone 2), real Discord bot, web app, dev login picker.
- A run against the real Vaultwarden.

**How to try it**
1. `brew install bitwarden-cli dbmate`, start Postgres and Valkey.
2. `cp .env.example .env` and fill it in.
3. `cd core && uv run uvicorn yeti.main:create_app --factory`.
4. `curl -H 'X-Dev-User: <owner>' localhost:8000/v1/health/connectors`.
5. Tests: `cd core && uv run pytest -q`.

## Milestone 0: foundations (branch `m0-foundations`), in progress

Each step adds its "test at work" and "test at home" lines here as it lands.

### Test at work
(none yet)

### Test at home
(none yet)
