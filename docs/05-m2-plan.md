> Superseded in part by Q18 to Q20 (see `docs/QUESTIONS.md` and `docs/06-close-m2-start-m3.md`): grants are five areas, locks and alarms split by service, and approvals have `area`, `outcome` and `result`.

# Milestone 2 plan: permissions, approvals and the command log

Branch `m2-permissions`. Spec wins. Where it is silent I chose the smallest thing and put the question in `QUESTIONS.md` (Q18, Q19).

## 1. The one gate

Every tool call in a chat turn goes through `Gate.run` (`core/yeti/gate.py`). Nothing calls a connector around it.

1. `policy.risk_of(call)` gives the base risk. `forbidden` comes from a fixed table (Tesla unlock, frunk, trunk, Sentry, Valet, speed limit, navigation). Everything else is `read` or `write`.
2. `policy.decide(user, call, risk)` is the single check. Inputs are person, role, risk and data owner (the category the server's data belongs to). Output is `allow`, `ask(category)` or `deny(reason)`.
3. `deny` is logged and the model is told no. `forbidden` is always `deny`.
4. `allow` calls the connector. A connector can still raise `NeedsApproval` (Home Assistant lock words, email while `email.require_approval` is on). The gate then runs `decide` again with risk `sensitive`, creates the approval and ends the turn.
5. Every outcome writes a `tool_calls` row: `ok`, `denied`, `error` or `pending_approval`.

Role rules (deny by default):

| Server | owner | partner | flatmate | guest |
| --- | --- | --- | --- | --- |
| `home-assistant` | yes | yes | yes | no |
| `email` | yes | yes | yes | no |
| anything else (homelab, unknown) | yes | no | no | no |

`policy.may_use(role, server)` also decides which tools the model is offered, so the ponytail "guest gets no tools" rule in `main.py` goes away.

Data owner to approver:

| Category | Servers today | Approver |
| --- | --- | --- |
| `own` | none yet | the asker, on their own device |
| `arnav`, `people` | none yet | Arnav only, never grantable |
| `shared_house` | `home-assistant` | Arnav, or anyone granted `shared_house` |
| `homelab` | `email` (YETI's own mailbox) | Arnav, or anyone granted `homelab` |

`approval_grants` only accepts `shared_house` and `homelab`.

## 2. Approvals

`approvals` row: exact `{server, tool, input}`, summary, `requested_by`, `approver_id`, `category`, `expires_at` (10 minutes), `status`, `decided_by`, `decided_at`, `decided_device`, `outcome`.

Exactly once:

- The decision is one SQL statement: `UPDATE approvals SET status = $new … WHERE id = $1 AND status = 'pending' AND expires_at > now() RETURNING *`. Only the call that wins gets a row, so only it runs the action. A double tap, a retry or a restart loses the race.
- The winner re-runs `policy.decide` on the stored action (so `forbidden` still never runs and a person demoted since asking is refused), runs it with `approval_id`, stores `outcome` on the row and writes a `tool_calls` row.
- A repeat of the decision returns the stored first result and does nothing. This is the TRD `Idempotency-Key` rule for this endpoint, keyed by the approval id. `POST /v1/people` uses a `Idempotency-Key` table (`idempotency_keys`, 24 hours, in Postgres, so no Valkey client is added).
- Known gap: a crash between the claim and the end of the action runs it zero times, never twice. `ponytail:` comment in the code. The startup sweep is not built.

Who may decide: the row's `approver_id`, or anyone holding a grant for the row's category. The decision endpoint takes a signed-in web user only. Discord's service token, chat and voice have no route to it.

## 3. The device-key seam

`POST /v1/approvals/{id}/decision` body: `{"decision": "approve" | "reject", "proof": {"kind": "passkey", "credential": {…}}}`.

- `approvals.Verifier` is a protocol: `verify(approval, decider, decision, proof) -> device id`. `PasskeyVerifier` is the only one. Milestone 12 adds a `DeviceKeyVerifier` (Secure Enclave or StrongBox signature over the approval id) under `kind: "device_key"`. An unknown `kind` is a 400.
- The WebAuthn challenge is `HMAC(YETI_SECRET_KEY, "<approval id>:<decision>")`. It is stateless, so a restart cannot lose it, and it binds the assertion to one approval and one decision.
- `GET /v1/approvals/{id}/challenge?decision=approve` returns the request options for the decider's registered passkeys.
- Passkey registration: `POST /v1/passkeys/options`, `POST /v1/passkeys` (verifies, stores a `devices` row, platform `web`, `approval_pubkey` = JSON of credential id, public key and sign count), `GET /v1/passkeys` (count). The registration challenge is kept in memory for 5 minutes.
- User verification is required. Sign count must rise (when the authenticator reports one).

## 4. Command log

- `turns` already stores every turn. `tool_calls` stores every tool call, with `approval_id` for pending ones.
- `GET /v1/history?status=&user=&limit=` returns turns with their tool calls, newest first, and each pending call shows the approval's current status. A person sees only their own. Arnav sees everyone's and may filter by person. Anyone else passing `user=` another person gets 403.
- `PgChatStore.conversation_owned_by` stops being "own only": Arnav may open any conversation. Everyone else is still own only. (The old test for this still passes.)

## 5. People

Arnav only (`require_owner`): `GET/POST/PATCH/DELETE /v1/people`. Roles `partner`, `flatmate`, `guest` only (one owner, never changed or removed). `PATCH` takes `role`, `email` and `grants` (the full list). `DELETE` is soft: `removed_at`, devices and grants dropped, Discord link and email cleared, name anonymised. Removed people can no longer sign in. Not built, and listed in the report: the Authentik invite and disable, and the 7-day deletion of memories.

## 6. Migration `20250101000004_permissions.sql`

`users.removed_at`, `devices` (with `approval_pubkey`), `approvals` (with `approver_id`, `category`, `decided_device`, `outcome`), `approval_grants`, `tool_calls`, `house_settings` (seeded `email.require_approval = true`), `idempotency_keys`, and the foreign key `email_log.approval_id → approvals`.

`house_settings`: the email connector reads `email.require_approval` from it on every turn. There is no write route yet, because changing a setting must itself need an approval (Q19).

## 7. Web

- `Approvals` screen (everyone): waiting approvals with Approve and Reject. A banner when this browser has no passkey, with a "Register this browser" button. Approving calls the challenge route, `navigator.credentials.get`, then the decision route.
- `People` screen (Arnav only): list, add, change role, grant and withdraw `shared_house` and `homelab`, remove.
- `History` screen (everyone): the log, as a table.
- Types are regenerated from core's OpenAPI (`npm run api`).

## 8. Tests

Core, with in-memory stores and a software authenticator that signs real WebAuthn assertions:

- a flatmate can't do an owner-only action (policy, and `/v1/people` returns 403);
- a guest gets no tools and a denied call is logged;
- a sensitive call waits for the right person, then runs once after approval;
- a second approval, a repeated key and a concurrent double tap run it once;
- a rejected or expired approval never runs;
- a forbidden call never runs, even with a stored approval;
- Discord's token can't approve; a web user without a valid passkey proof can't approve; a non-approver can't approve; a granted person can;
- every step shows in the log; one person can't see another's history; Arnav sees all;
- people add, change, grant, remove; a removed person is signed out;
- passkey registration and assertion verify, and a bad signature is refused.

Web: People, Approvals and History screens with `fetch` mocked, and the passkey helper.

Checked by hand against the dev Postgres: the claim SQL run twice.
