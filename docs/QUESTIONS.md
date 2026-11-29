# Questions

Open questions for Arnav. Newest last.

## Prompt 2 (credentials)

1. **Prompt 1 code is missing.** ANSWERED (03-foundations): prompt 2's skeleton stands. Part B builds the rest of prompt 1 on it.
2. **Spec paths.** ANSWERED: `AGENTS.md` now names the flat files in `docs/`. No renaming.
3. **Email approval setting.** ANSWERED: `email.require_approval` stays a constructor argument, default true. Milestone 2 adds the owner-only `house_settings` table and the setting moves there. List the table under "Spec changes to make" when it's built.
4. **Approval mechanism.** ANSWERED: yes. `NeedsApproval` carries the exact server, tool and inputs. In milestone 2 it becomes an `approvals` row and the stored action runs exactly once after approval.
5. **Foreign keys.** ANSWERED: add `email_log.turn_id → turns` in the migration that creates `turns` (Part B). Add `email_log.approval_id → approvals` in milestone 2's migration.
6. **Catalogue.** ANSWERED: the catalogue holds the 12 service items plus `searxng`, `weather`, `scrutiny` and `prometheus`. `litellm` and `discord` stay out. `firefly-proxy`, `authentik-oidc`, `google-oauth` and `github` join with their features. The code already matched, so no change was needed.
7. **Live Vaultwarden.** ANSWERED as a task: Arnav runs `cd core && uv run python -m yeti.credentials --check` and reports back. Open until he does.

## Prompt 3 (foundations, Part B)

8. **Discord bot on the work laptop.** ANSWERED: it runs for real as a separate "YETI Dev" bot in Arnav's test server. Its token is the `discord` item in a local test Vaultwarden (`dev/vaultwarden/`, `localhost:8222` only, data git-ignored, Podman or Colima). No token in `.env`. The real YETI bot and Base Camp are home-only.
9. **Gateway models.** ANSWERED: `yeti-fast` is `groq/openai/gpt-oss-20b` and `yeti-deep` is `groq/openai/gpt-oss-120b`. No preview models. This affects only the work laptop's gateway.
10. **Chat reply shape.** ANSWERED: follow the spec. `POST /v1/chat` streams server-sent events: text chunks, a final event with the turn id and data class, and an error event. Milestone 3 adds step-by-step status events. The web app and the bot consume the stream from the start.
11. **Postgres.** ANSWERED: install `postgresql@17` on port 5433 and leave Postgres 18 untouched.
12. **Agent library.** ANSWERED: `pydantic-ai-slim[openai]`, with a one-line reason in the report.
13. **Dev seed.** ANSWERED, changes 03-foundations item 3: no `core/migrations_dev`. The four fake users are seeded from code at start-up, only when `YETI_ENV=development` and only if missing. A test proves it never runs outside development.
14. **Test vault over HTTPS.** ANSWERED: `https://localhost:8222` with Vaultwarden's `ROCKET_TLS` and an mkcert certificate; `BW_CA_CERT` goes to `bw` as `NODE_EXTRA_CA_CERTS`; `BW_SERVER` must be https; TLS checks are never turned off. The web vault and `bw` 2025.11+ refuse http.
15. **One test vault.** ANSWERED: `yeti-test-vault` (`dev/vaultwarden/data/`) is the only one. YETI's test account gets "Can view" on the `YETI` collection, not "except passwords".
16. **Gateway key.** ANSWERED: `master_key: os.environ/LITELLM_MASTER_KEY` (starts with `sk-`), the same value as `LITELLM_API_KEY` in the work `.env`. Still bound to 127.0.0.1.
17. **Production settings.** ANSWERED: `LITELLM_API_KEY` is required only when `YETI_ENV=development`. In production, `CONNECTORS_LIVE`, `DEV_EMAIL_TO` and `YETI_DEV_LOGIN` are ignored, with one start-up warning if any is set. The production compose comes later and needs its own `yeti-valkey`, the `homelab` and `db` networks, and `extra_hosts` for `host.docker.internal:host-gateway` and `vault.home.arnavbhattacharya.com:host-gateway`.

## Milestone 2 (permissions)

18. **Locks and alarms: approve or refuse?** Open. The spec disagrees. The PRD "Who approves what" table lists "unlocking doors or the car, disarming alarms" under Never, and `01-dev-setup.md` calls locks and alarms forbidden tools. But the PRD rules ("unlocking anything … always need a tap"), `App flows.md` (unlock is `sensitive`), `AGENTS.md` and the milestone 0 code and tests make them sensitive. Options: (a) sensitive, Arnav approves (what runs today); (b) forbidden, YETI refuses. Recommendation: (a) until you say otherwise. Switching is one line in `policy.FORBIDDEN`.
19. **Which category does each tool belong to, and which can be granted?** Open. The data model's grants use examples like `shared_calendar` while approvals use `own, arnav, shared_house, homelab, people`. I used the approvals list for both, with only `shared_house` and `homelab` grantable (`arnav` and `people` are Arnav only by the PRD). Home Assistant is `shared_house`. YETI's own mailbox is `homelab` ("YETI itself"). Options for email: `homelab` (Arnav approves) or `own` (the sender approves their own email). Recommendation: `homelab`. Also open: there is no route to change `house_settings` yet, because changing a setting should itself need an approval. Recommendation: add `PUT /v1/house-settings/{key}` in a later milestone as a `sensitive` tool call.
20. **Idempotency keys in Postgres, not Valkey.** Open. The Data model tab says `idem:<key>` in Valkey for 24 hours. Core has no Valkey client and its tests run without one, so keys live in an `idempotency_keys` table (24 hours, swept on use). Options: (a) Postgres now, move to Valkey when core gets a Valkey client for another reason; (b) add the `valkey` package now. Recommendation: (a). It is a spec difference, listed under "Spec changes to make".
