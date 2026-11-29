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
Step 1 (two machines):
1. `cd core && uv run pytest -q` passes with no network and no keys.
2. Start core with `BW_CLIENTID`, `BW_CLIENTSECRET` and `BW_PASSWORD` empty. One INFO line says
   "Credentials are off (no BW_* settings): every connector is fake". No warnings.
3. `brew install mkcert && mkcert -install`, free port 8222, `dev/vaultwarden/run.sh start` (serves
   `https://localhost:8222`), then follow the README's "The test Vaultwarden" steps. Not run by me
   against a real account: the accounts and items are yours to create. `--check` should list the four items.
4. Stop the vault (`dev/vaultwarden/run.sh stop`) and reload credentials: the cache is used and the
   log says so. Start it again and reload: source goes back to `vaultwarden`.
5. With `GROQ_API_KEY` and `LITELLM_MASTER_KEY=sk-...` exported, start the gateway as in the README.
   `curl localhost:4000/v1/models -H "Authorization: Bearer $LITELLM_MASTER_KEY"` lists only
   yeti-fast and yeti-deep, and a wrong key gets 400.
6. `pre-commit install`, stage a file with a fake `gsk_...` key, `git commit` is blocked.

Step 2 (local services):
1. Follow README "Local services". `valkey-cli ping` prints `PONG`.
2. `psql -h 127.0.0.1 -p 5433 -U yeti_dev yeti_dev -c '\dx'` lists `vector` and `pg_trgm`.
3. Run the role/database block a second time. It exits 0 and changes nothing.
4. Start core (`uvicorn`). It applies the migrations, and `curl -H 'X-Dev-User: <owner>' localhost:8000/v1/health/connectors`
   lists 16 connectors, all `fake`. (Checked by me against Postgres 17.12 and real dbmate.)

Step 3 (model client):
1. `cd core && uv run pytest tests/test_models.py -q` passes with no network and no keys. It covers role-name-only
   calls, the private pin, "can't do that" with no retry on another role, the apology on timeout, and the 30 s limit.
2. With the gateway running (README "The model gateway") and `LITELLM_API_KEY` set in `.env`:
   `cd core && uv run python -c "import asyncio; from yeti.models import Gateway; from yeti.settings import load_settings as l; s=l(); print(asyncio.run(Gateway(s.litellm_base_url, s.litellm_api_key).ask('Say hi in five words.')))"`
   prints a short reply and `yeti-fast`.
3. Same, with `private=True` added to `ask(...)`: prints the "can't do that" line and `yeti-private`
   (the dev gateway has no such model).

Step 4 (dev login):
1. `cd core && uv run pytest tests/test_dev_login.py -q`. It proves the seed adds four users in development, is safe
   to repeat, never runs when `YETI_ENV=production`, and that production has no picker and answers "not set up yet".
2. Start core with `YETI_DEV_LOGIN=true`. `curl localhost:8000/v1/dev/users` lists Arnav, Priya, Marco and Jess with roles.
   (Checked by me against Postgres 17: seeded twice, four rows.)
3. `curl -H 'X-Dev-User: owner' localhost:8000/v1/health/connectors` returns 200. With `flatmate` it returns 403.
   With `YETI_DEV_LOGIN=false`, `/v1/dev/users` is 404 and sign-in is 501.

### Test at home
Step 1: `cd core && uv run python -m yeti.credentials --check` against the real vault (question 7).
Step 2: nothing. Postgres and Valkey on the box come with the production compose (not written yet).
Step 3: with the home `.env`, the same two commands as work step 3, pointing at the local gateway. No new home-only check.
Step 4: nothing new. The same four users appear on the home laptop's own `yeti_dev` database.
