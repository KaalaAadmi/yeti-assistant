# Milestone 12b, session 5: invites, Services, System, Usage

Scope: `31-m12b-plan.md` session 5. Designs: `design/web/`, `design/ios-source/`.

## Rules and where they come from
| Rule | Source |
|---|---|
| Only Arnav invites; approved on his device | TRD "People and access"; AGENTS.md §5 approvals |
| Link and QR, one use, 24 hours | PRD Core "People screen"; App flows "Someone moves in or out" |
| No account, password or token made; Authentik is milestone 13 | 31-plan session 5; prompt 40; Connectors (Authentik: invitations only) |
| Services, System, Usage are Arnav's; anyone else gets an unknown route's 404 | PRD permissions "Arnav only"; App flows screen table; prompt 40 |
| Credentials only from Vaultwarden, so no key is typed into YETI | AGENTS.md §5 (conflicts with TRD "Connecting services": question) |
| Health only from read-only sources; no restart without the ops proxy | AGENTS.md §5 (Docker socket, Portainer); prompt 40 |
| Usage is counts and money, never message text | prompt 40 |

## Invites
Name, role and grants live on the invite. The person row is made only when the link is redeemed, so an
invitee is not in the login picker, can't sign in and gets nothing before that.
- [ ] Migration 29 `invites(id, display_name, role, grants, token_hash, expires_at, used_at, cancelled_at, person_id, created_by, created_at)`. `role` is checked: never owner.
- [ ] `POST /v1/people/invites {display_name, role, grants}`: stores only an approval (server `people`, tool `create_invite`, sensitive). The executor adds the invite, 24 h from the approval.
- [ ] `DELETE /v1/people/invites/{id}`: also an approval (`cancel_invite`): Connectors and API says every `people` write is sensitive.
- [ ] `POST /v1/people/invites/{id}/link`: a new random token replaces the old one; SHA-256 kept; `expires_at` unchanged; refused when used, cancelled or expired. Returns the link `<YETI_WEB_URL>/join#<token>` and a QR (PNG data URI, `segno`). No token in an approval, a log or the database.
- [ ] `GET /v1/people/invites` (owner): the open ones, shown on People as "Invited".
- [ ] `POST /v1/join {token}` (no sign-in): one `UPDATE ... WHERE unused AND unexpired AND not cancelled RETURNING` and the person insert in one transaction. Every refusal is the same. Returns name and role; nothing to sign in with.
- [ ] No chat tool: the model can't make or cancel an invite (test).
- [ ] Web `/join`: redeems on a button tap, never on load, then clears the fragment.
- [ ] Both People screens: "Add someone", the invite list, Show link and QR, Cancel. The web's direct "Add person" form goes (`POST /v1/people` stays for the dev stack: question).

## Owner-only screens (`owner_only.PATHS`)
- [ ] `GET /v1/services`: each connector's state from the registry and the Vaultwarden item it reads; "Scan" lists apps found by a fake scanner (demo data); "Check again" is the existing credential reload.
- [ ] `GET /v1/system`: Postgres ping, Valkey ping, LiteLLM `/health/liveliness`, connector states. Read only. Uptime Kuma, Speedtest and Scrutiny are P1 and have no connector: not built.
- [ ] `GET /v1/usage`: this month's turns by role and data class (counts); spend and budget from LiteLLM `/key/info`, "not available" when it keeps none.
- [ ] All three prefixes in `owner_only.PATHS`; the "every route is listed" test covers them.
- [ ] Screens in both apps, owner only (nav, More and a direct URL), with tests, a mutation check and a screenshot each. The Connectors screen stays as it is.

## Not built (listed differences)
Key entry, real port scan, restart, box meters, disks, internet, backups, updates, budget raise, Jobs.
