# Milestone 13 plan: production on the box

Plan only, for review. No code, no `m13` branch yet.

**Done when** (AGENTS.md §3, Roadmap "Phase 0 build progress"): the `yeti` compose project runs on
the box (core, worker, `yeti-valkey`, Hindsight on `yeti-private`), Authentik sign-in replaces the
dev login, the web app is behind Caddy, the `yeti` and `hindsight` databases are backed up, and every
home test has passed.

"TRD" is `Technical design (TRD).md`; "API" is `Connectors and API.md`. Q75 to Q87 and Q89 are in
`QUESTIONS.md`. Each session below assumes the recommended answer; answer them before session 1.

## What the code has today

- No `deploy/` folder and no Dockerfile.
- `current_user` (`core/yeti/auth.py`) accepts only the dev login. Production answers 501.
- Production creates no people: dev users are seeded in development only (`dev_seed.py`).
- `YETI_DEV_LOGIN` is ignored in production, not refused (`settings.py`, `_environment_rules`; Q75).
- `users.authentik_sub` exists (migration 1) and nothing writes it.
- WebAuthn defaults to `localhost`.

## Sessions, in order

Each is one branch review. All of it is built and tested here against fakes.

### S1. Sign-in in core
- Verify Authentik access tokens against its JWKS: signature, `iss`, `aud`, `exp` (API "YETI core
  API"; TRD "Security model"). The person is `users.authentik_sub`. A removed person is refused everything
  but their export (Q89).
- Owner bootstrap (Q76; by email only if people can't change their own in Authentik). A join link binds a `sub` to the invited person (Q77).
- `auth_time` opens the 10-minute device registration window (API, `POST /v1/devices`), replacing
  `/v1/dev/sign-in`.
- Production refuses to start with the dev login on (Q75), without the issuer and client id, or with
  `webauthn_rp_id` or `webauthn_origin` still on localhost.
- **Test identity provider:** a small local issuer in `core/tests` with its own RSA key, discovery,
  JWKS, authorize and token with PKCE. The same one runs as a script for S2.
- One new dependency for JWT checking (PyJWT).
- A removed person's export link (TRD "People and access"; Q89) replaces the empty `export_link`.
- **Done when:** the role and permission tests pass with real tokens from the test issuer; a wrong
  issuer, wrong audience, expired or unsigned token gets 401; a removed person gets 401 everywhere except
  their export; the dev login still works in development.

### S2. Sign-in on the web and the phone
- Authorization code with PKCE; short-lived tokens refreshed in the background (TRD "Security
  model", "Sign-in"; lifetimes in Q87). Web: `oidc-client-ts`. Phone: `expo-auth-session`, refresh
  token in SecureStore. Both are new dependencies.
- Sign out clears tokens and the push token. A refused refresh shows "Signed out".
- After the first sign-in, both apps offer to register the passkey or the phone key.
- From S1: a way to remove a passkey (there is none). The web `/export` page (core's `GET /v1/export` and the logged link exist); the web join page
  signs in before `POST /v1/join`; registering a passkey or phone needs a sign-in under 10 minutes old by
  `auth_time`, which is Authentik's own login, so ask for `prompt=login` or `max_age` first.
- **Done when:** web and Jest tests sign in, refresh and sign out against the test issuer; the
  Maestro flow signs in on the Simulator; the dev picker appears only when core says dev login is on.
- **Done (prompt 47).** Also Part A of that prompt and Q92. Details in `docs/m13-s2-plan.md`.
- From S2, for S3 and S4: the tunnel paths (Q93); `yeti-web` needs `OIDC_ISSUER_URL` at run time and
  `NEXT_PUBLIC_YETI_CORE_URL` at build time; the provider needs the `yeti://auth` and web `/auth` redirects.

### S3. Network rules and start-up checks
- Owner and admin routes accept Tailscale addresses only (TRD "Security model"; API: people,
  services, budget, `/metrics`, `/healthz`). The list and the trusted proxy are Q81.
- The tunnel hostname serves only the household API, rate-limited (TRD; Q82).
- Start-up checks: `YETI_WEB_URL`, dev login off, `CONNECTORS_LIVE` ignored with every connector
  live (API "Settings per machine"), and every model role the code uses listed by LiteLLM.
  `yeti-private` missing is an error; `yeti-stt` and `yeti-tts` missing turns voice off. "No
  fallback" for local roles can't be read by core (Q85).
- **Done when:** tests show an owner route refused from a public or LAN address, including with a
  forged `X-Forwarded-For`, the rate limit answering 429, and each bad setting stopping start-up.
- **Done (prompt 48).** Also Part A of that prompt. Details in `docs/m13-s3-plan.md`.
- From S3, for S4: the compose file sets `YETI_ENV=production` (a test should assert it); fixed
  addresses for Caddy (`YETI_TRUSTED_PROXY`) and cloudflared (`YETI_TUNNEL_ADDRESS`); the tunnel
  hostname goes through Caddy; the bot and Home Assistant call core directly; core's port is never
  published on the LAN (the box's routes answer any caller that didn't come through Caddy); `/healthz`
  from the box is 404 (Q99).

### S4. Images and the compose project
- `deploy/compose.yaml`: `yeti` (core), `yeti-worker`, `yeti-valkey` (`appendonly`, TRD "Reminders
  and timers"), `yeti-web` (Next standalone, TRD "Tech stack"), `yeti-discord`, Hindsight.
- From S1: core runs `uvicorn ... --no-proxy-headers`, and Caddy has a fixed address for
  `YETI_TRUSTED_PROXY`.
- Core and worker join `homelab` and `db`, with `host.docker.internal:host-gateway` (API
  "Addresses"; Q66 for the Wardrobe Engine). Only the port in Q83 is published. No Docker socket.
- The vault and the APNs `.p8` file (read through `APNS_KEY_PATH`) are mounted; migrations run with
  dbmate at start (TRD "Dev environment and releases").
- A Caddy site block and a tunnel rule, as example files Arnav copies into HomeLab.
- **Done when:** images build on the Mac; the project starts with `YETI_ENV=production` against a
  local Postgres, the test vault and the test issuer; a reminder fires once across a restart; a test
  reads the compose file and fails on a published port or mount not on the list.
- **Done (prompt 49),** with two differences: Hindsight joins the compose file in S5, and the run here
  has no test Vaultwarden (a made-up credential in the encrypted cache; HOME-TESTS 1.5 and 1.6 prove the
  vault). `deploy/smoke.sh` is that run. Details in `docs/m13-s4-plan.md`.

### S5. Hindsight and backups
- Hindsight on its own `hindsight` database, `yeti-private` only with its own `hindsight` key, local
  embedder and reranker, no published port, control plane and MCP off, **Memory Defense on** (TRD
  "Conversations and memory"; the dev compose file does not set Memory Defense).
- Banks: one per person plus `house` (same section). `user_memories` was never created (migration
  9), so no database rows move. What exists is Arnav's `YETI/Memory/` notes, and the box's bank
  starts empty: a one-off, repeatable import retains each note once and records its link. The vault
  stays the record. Memories made in the dev Hindsight are test data and stay there.
- Backups: dumps of `yeti` and `hindsight` through Backrest, plus the vault folder and YETI's config
  (TRD "Security model", "Backups"). A restore script loads both into empty databases.
- **Done when:** the Hindsight contract test passes against the production compose settings; running
  the import twice adds nothing; a dump and restore here gives the same row counts.

### S6. Ready for the home run
- Rewrite the steps of `HOME-TESTS.md` that need the dev setup (Q86), and write the runbook below in
  `README.md`: deploy, upgrade, roll back, restore.
- **Done when:** every home step names a command or screen that exists in production.
- **Done (prompt 51).** The runbook is `docs/RUNBOOK.md`, linked from the README; `deploy/preflight.sh`
  checks the box. Details in `docs/m13-s6-plan.md`.

## What only Arnav does, at home

`docs/RUNBOOK.md` has each of these with its command and how to tell it worked.

1. Answer the open questions in `docs/QUESTIONS.md`.
2. HomeLab changes (`deploy/HOMELAB-CHANGES.md`): fixed addresses for Caddy and cloudflared, one for
   the bot, the `yeti-memory` network with Postgres and LiteLLM on it, `cap_drop: [NET_RAW]` on their
   neighbours, the Caddy block and the tunnel hostname through Caddy.
3. Postgres: `db-logins.sql`, which makes four logins (`yeti`, `yeti_app`, `hindsight`, `yeti_backup`)
   and two databases.
4. LiteLLM: every role mapped, local roles and speech with no fallback, and Hindsight's own virtual key
   limited to `yeti-private`.
5. Authentik: one OpenID Connect application, and an account with 2FA for each person.
6. Vaultwarden's YETI collection (`litellm` and each connector's item). The bot's token is no item: it is
   `YETI_DISCORD_BOT_TOKEN` in `deploy/.env`.
7. The `yeti-backup` user and folder, a group-readable vault, and a Backrest plan.
8. `deploy/.env`, a GHCR login, `deploy/preflight.sh`, then pull and up. The Wardrobe Engine's
   `yeti-routes` merged.
9. EAS: `eas device:create` for each iPhone, APNs key, internal build.
10. The home-test run.

None of this is run or checked by an agent: no `ssh`, no `tailscale`, no homelab calls.

## The end-to-end home run

Order of `HOME-TESTS.md`. "Deployed first" is what must be up before the step.

| Steps | Deployed first |
|---|---|
| 1.1 to 1.4 code, homelab, Postgres, gateway, Authentik | the homelab changes, images on GHCR |
| 1.5 settings, Vaultwarden, preflight | Vaultwarden items (item 6) |
| 1.6, 1.7 start, box addresses | S4: the compose project, migrations |
| 1.8 to 1.10 Hindsight, connectors, backups | S5; the services on the box |
| 1.11, 1.12 iPhone build, registration | S1 to S3, APNs, EAS build |
| 2.1 to 2.11 journeys | all of Part 1; second accounts for 2.3 to 2.5, 2.8, 2.9 |
| 2.12 to 2.14 Discord, guest, long answers | `yeti-discord`, a second Discord account |
| 2.15 to 2.21 the 12b screens | Wardrobe Engine merged (2.19), invites with Authentik (2.20) |
| 2.22 hold to talk | local `yeti-stt` and `yeti-tts` |
| Part 3 | Parts 1 and 2 done; 3.9 last but one, 3.11 last |

Part 3 has the sign-in from outside the tailnet (3.12, 3.14) and the restore drill (3.16).
