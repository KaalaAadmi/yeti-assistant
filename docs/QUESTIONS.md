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
