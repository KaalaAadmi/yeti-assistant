# Milestone 13 session 4: images and the compose project

Prompt: `docs/49-m13-s4-images-and-compose.md`. From `ae8c8a9`. Test first; one commit per step.

## Part A
- [x] A1. `Verifier.verify(..., expired_ok=True)` used by the limiter only: a validly signed expired token
  counts as its person, and auth still answers 401.
- [x] A2. `yeti/logs.py`: every log record's traceback keeps frames and exception type names, never
  messages; exception objects passed as arguments become their type name (YETI's own `BadSetting`,
  `MissingSetting`, `CredentialsUnavailable` keep their words); tokens and codes are redacted by pattern.
  Also `sys.excepthook` (worker and bot crashes), and start-up failures, which starlette passes to uvicorn as a
  finished string. Installed by core, worker and bot. Messages are dropped rather than pattern-matched
  because a line of a private note matches no pattern.
- [x] A3. Swift `deleteKey` and `createKey` check `SecItemDelete`'s status (`errSecItemNotFound` is fine).
  Jest: a failing wipe leaves no mark and nothing signs; a good one marks.
- [x] A4. `/v1/dev/*` registered only when `yeti_env` is development. Test walks the production route table.

## Network (Q96, Q97, Q99, Q100)
- [x] N1. `YETI_BOX_CALLERS` (list of single addresses). A box route, and the bot's `X-Discord-User-Id`,
  answer only loopback or those, straight. Tailscale no longer reaches box routes. Fourth list
  `TAILSCALE_OR_BOX`: `/healthz`, `/metrics`.
- [x] N2. Production refuses: no `YETI_TUNNEL_ADDRESS`; no `YETI_BOX_CALLERS`; callers holding the proxy, the
  tunnel or a Tailscale address; running as uid 0.
- [x] N3. `yeti/reach.py`: `reaches_others(user)` = owner and this request came from Tailscale (a context
  variable set by the network middleware; development sets it true; default false). Used by: request
  status, conversations, history, devices (list, push token, remove), passkey removal, room access,
  cancelling another's reminder, owner-only live events. A test reads the source for every comparison
  with `"owner"` and fails on one that is neither in `reach.py` nor on a short list of checks that give
  no reach over anyone else (each with its reason).

## Part B
- [x] B1. Web: in production, core is the page's own origin; CSP `connect-src 'self'` plus issuer,
  `img-src 'self' data: blob:`.
- [x] B2. Production: core and worker don't migrate; they stop if `schema_migrations` lacks a file.
- [x] B3. `deploy/python.Dockerfile` (targets `core`, `discord`), `web.Dockerfile`, `migrate.Dockerfile`,
  `.dockerignore` as an allow list. `tests/test_deploy_images.py` parses them.
- [x] B4. `deploy/compose.yaml`, `deploy/db-logins.sql`, `deploy/.env.example`; worker and bot heartbeat
  files for their healthchecks. `tests/test_deploy_compose.py`.
- [x] B5. Postgres tests run with the restricted login against a scratch database (and Procrastinate, pgvector).
- [x] B6. `deploy/compose.smoke.yaml` and `deploy/smoke.sh`, with the real Caddy block in front of stubs for
  cloudflared and box callers. On Docker Desktop here; in CI too.
- [x] B7. `deploy/caddy/yeti.caddy`, `deploy/HOMELAB-CHANGES.md`, `deploy/README.md`,
  `.github/workflows/images.yml` (build, scan, push from `main` only).
- [x] B8. HOME-TESTS, QUESTIONS (Q95 to Q100 answered), README, PROGRESS, m13-plan. Attacking reviewer,
  Ponytail review.

## Choices made here
- The host-caller address is measured, not assumed: inside a throwaway `docker:dind` container (stock Linux
  Docker), and again by the smoke run.
- Added while building: `psycopg[binary]`, because the slim images have no `libpq` (the smoke run found it).
- `bw` goes in the core and bot images (credentials come from the vault), from Bitwarden's release zip,
  checked by sha256.
- The only third-party GitHub Action is `actions/checkout`; scanners run as images pinned by digest.
