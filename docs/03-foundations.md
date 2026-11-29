Done (milestone 0). Where this file and QUESTIONS.md disagree, QUESTIONS.md wins (Q10: chat streams SSE; Q13: the dev seed is code, not a migration).

# Prompt 3: foundations (milestone 0)

The repo was restarted from scratch, so prompt 2 was built on a minimal skeleton and prompt 1's
work doesn't exist. This prompt finishes prompt 2 and then builds what prompt 1 would have, on
top of prompt 2's rules. Don't re-run `01-dev-setup.md` as written: where it disagrees with
`02-credentials.md` or with this prompt, the later one wins. Read `AGENTS.md` (now in the repo
root, with corrected file names) first.

## Part A: prompt 2's loose ends

Prompt 2 is committed, ruff is clean and the review found nothing. What's left:

1. Delete `docs/YETI-dev-prompt-2-credentials.md`: it duplicates `docs/02-credentials.md`.
2. Fix the README's try-it step so it can be copied as is: `-H 'X-Dev-User: owner'` (whatever
   value the dev header really takes), and the flatmate example next to it.
3. Add a check command for Arnav's first run against the real vault:
   `uv run python -m yeti.credentials --check`. It runs the real `bw` flow and prints the item
   names found, each with username, masked secret and base URL host, then which known names are
   missing, then exits. No secret in readable form, ever. Test it with the fake `bw`.
4. Record the answers below in `docs/QUESTIONS.md` (mark each answered) and act on them: the
   catalogue change (answer 6) is code to change now.
5. Commit these, then create the branch `m0-foundations` for Part B.

### Answers to the open questions

1. **Prompt 1:** prompt 2's skeleton stands. Part B below builds the rest of prompt 1 on it.
2. **Spec paths:** `AGENTS.md` now names the flat files in `docs/` as they are. No renaming.
3. **`email.require_approval`:** keep it as a constructor argument, default true, for now. Milestone
   2 adds an owner-only house settings table (`house_settings`: `key text PRIMARY KEY`,
   `value jsonb NOT NULL`, `updated_by uuid REFERENCES users`, `updated_at timestamptz`) and the
   setting moves there. List the table under "Spec changes to make" when you build it.
4. **Approval mechanism:** yes. `NeedsApproval` carries the exact server, tool and inputs; in
   milestone 2 it becomes an `approvals` row (`action` jsonb, as in the data model), and once
   approved the stored action runs exactly once.
5. **Foreign keys:** yes. Add `email_log.turn_id → turns` in this prompt's migration that creates
   `turns`, and `email_log.approval_id → approvals` in milestone 2's.
6. **Catalogue:** the connectors are the Vaultwarden items that are services: `home-assistant`,
   `kan`, `mealie`, `jellyfin`, `music-assistant`, `miniflux`, `n8n`, `uptime-kuma`,
   `speedtest-tracker`, `sherpa`, `tfi`, `email`; plus the key-less ones: `searxng`, `weather`,
   `scrutiny`, `prometheus` (internal, no item; always fake from the Mac). `litellm` and `discord`
   use credentials but are infrastructure, not connectors: keep them out of the catalogue.
   `firefly-proxy`, `authentik-oidc`, `google-oauth` and `github` join with their features.
7. **Live Vaultwarden:** Arnav runs the check command from step 4 and reports back.

## Part B: the rest of the foundations

Use the spec for names and shapes: tables from `Data model.md`, endpoints from the YETI core API in
`Connectors and API.md`, screens from `App flows.md`, the stack from `Technical design (TRD).md`.

0. **Two machines.** Read section 2 of `AGENTS.md`: you work on a laptop with no homelab access
   and no homelab credentials; Arnav tests end to end at home. Make core start cleanly with `BW_*`
   and `CONNECTORS_LIVE` empty: one log line saying credentials are off and every connector is fake,
   no errors, no retries against Vaultwarden. Question 7 (the real homelab vault) stays open until
   Arnav runs the check at home; don't ask for it again.
   - **A local test Vaultwarden** in `dev/vaultwarden/`: a way to run it on this laptop (a container
     with Podman or Colima, or Homebrew; no Docker Desktop, which needs a paid licence at large
     companies), listening on `https://localhost:8222` only, data in a git-ignored folder. It must be
     HTTPS even on localhost: the Bitwarden web vault and `bw` 2025.11+ refuse plain http ("Insecure
     URL not allowed"). Use Vaultwarden's built-in TLS (`ROCKET_TLS`) with a `localhost` certificate
     from mkcert, and have `yeti.credentials` pass `BW_CA_CERT` (a CA file path, empty at home) to
     the `bw` subprocess as `NODE_EXTRA_CA_CERTS`; never turn TLS checks off. README
     steps to create a test organisation, a `YETI` collection, a view-only test account with an API
     key, and the items: `discord` (the "YETI Dev" bot's token, which Arnav creates) and two or three
     fake service items. With `BW_*` pointing at it, `python -m yeti.credentials --check` and core's
     start-up use the real `bw` flow. Add a test-at-work list: check passes; the cache is used when
     the test Vaultwarden is stopped; reload works after it restarts.
   - **The YETI Dev bot:** the Discord bot runs for real on this laptop with that token, in Arnav's
     test server (its IDs go in the work `.env`). The real YETI bot and Base Camp are home-only.
   - **A local model gateway first:** `dev/litellm.yaml` and README steps to run LiteLLM on the
     laptop (`uvx --from 'litellm[proxy]' litellm --config dev/litellm.yaml --port 4000`).
     `yeti-fast` and `yeti-deep` go to Groq models through `GROQ_API_KEY` from the environment,
     never from a file in the repo; `yeti-private` and `yeti-embed` stay unmapped, so a private turn
     gets YETI's "can't do that" reply (test it). Only fake data may ever go through it.
   - **Two `.env` setups in the README:** "work laptop" (gateway at `http://localhost:4000`, any
     placeholder `LITELLM_API_KEY`, `BW_*` pointing at the local test Vaultwarden or empty, the YETI
     Dev bot's test server IDs) and "home" (`http://homelab:4000`, the `yeti-dev`
     key, `BW_*` filled, `CONNECTORS_LIVE` as wanted).
   - **gitleaks** as a pre-commit hook (and in CI when CI exists), with README setup.
1. **Local services on the Mac.** README steps for `brew install postgresql@17 pgvector valkey
   bitwarden-cli dbmate`, starting them, and creating the `yeti_dev` role and database with the
   `vector` and `pg_trgm` extensions (the same extensions the homelab's `yeti` database has, so
   production behaves the same). Leave any Postgres already on the machine untouched: on the work laptop, 17 runs on port
   5433 (`DATABASE_URL` in `.env.example`). `VALKEY_URL` stays as it is.
2. **Models through LiteLLM** (prompt 1, section 2, unchanged): one client, role names only
   (`yeti-fast` default, `yeti-deep`, `yeti-private`, `yeti-embed`, …), the data-class rule
   (`private` in a turn means `yeti-private` for the rest of it, no retry elsewhere), 30 s timeout,
   a short apology on failure and never a stack trace in chat. Key: `LITELLM_API_KEY` in
   development, the `litellm` item elsewhere (prompt 2 already does this).
3. **Dev login** (prompt 1, section 3, dev-login part only): `YETI_DEV_LOGIN=true` in development
   gives the web app a picker of four seeded fake users (owner, partner, flatmate, guest), seeded by
   a migration that runs only in development. Outside development the flag is ignored and sign-in
   is Authentik OIDC, which can stay unbuilt for now (a clear "not set up yet" error). Prompt 1's
   mock rules are replaced by prompt 2's modes.
4. **Conversations and chat.** The `conversations` and `turns` tables from the data model (and the
   `email_log.turn_id` foreign key), a chat endpoint as the core API in the spec names it: the
   signed-in person sends a message, YETI answers through LiteLLM with the connectors' tools the
   registry offers that person, and the turn is stored (input, reply, model role, data class,
   status, timings). Every tool call goes through the registry and its risk level; anything
   `sensitive` stops at `NeedsApproval` with a clear "this needs approval, coming in a later
   version" reply until milestone 2. A plain JSON reply is enough here; live status over
   `WS /v1/events` is milestone 3.
5. **The web app** (`apps/web`, Next.js, the TypeScript client generated from core's OpenAPI):
   - the dev login picker;
   - a chat page: conversation list, messages, "(demo data)" shown on fake answers, errors shown
     plainly;
   - an owner-only Connectors page showing `GET /v1/health/connectors` and a "Reload credentials"
     button;
   - follow `App flows.md` for these screens; keep the styling simple and consistent, ready for the
     request-status UI in milestone 3.
6. **The Discord bot** (prompt 1, section 5, all of it): its own package and process, token from the
   `discord` item through `yeti.credentials`, calling core's API with
   `YETI_DISCORD_SERVICE_TOKEN` and `X-Discord-User-Id`; the channel allowlist enforced in code
   before any processing or logging; always-answer channels; triage elsewhere with the rate limit;
   DMs only from linked users or the owner; other guilds ignored and left; "Not now, YETI" and the
   🤫 mute; private answers by DM only; Discord never approves. `/link` can wait for milestone 11.
7. **Tests**, all with no network and no keys: prompt 1's section 6 items that still apply
   (settings, LiteLLM role use and the private-turn rule, the Discord drop rules and rate limit),
   plus: the dev seed runs only in development; a chat turn is stored with its role and data class;
   a sensitive tool stops at `NeedsApproval`; an end-to-end test where a dev user asks "turn on the
   living room lights" through the chat endpoint and the fake house receives the MCP call; web app
   tests for the login picker and sending a message.

## Done when

On a fresh Mac, following the README: Postgres, Valkey and core start; the web app shows the
login picker; each of the four fake users can chat; the owner sees the Connectors page; the
Discord bot answers in an allowed channel and ignores the rest; `uv run pytest` and the web app's
tests pass; ruff is clean; everything is committed on `m0-foundations` with a `docs/PROGRESS.md`
entry. Then reply with the eight-part report from `AGENTS.md`, including what to test at home (the
vault check, the real Discord bot, a live connector such as `searxng`).