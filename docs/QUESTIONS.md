# Questions

Open questions for Arnav. Newest last.

## Prompt 2 (credentials)

1. **Prompt 1 code is missing.** No dev login picker, LiteLLM roles, web app or real Discord bot existed. I built a minimal skeleton only. Should prompt 1 be run before prompt 3, or should prompt 2's skeleton stand in for it?
2. **Spec paths.** AGENTS.md names `docs/spec/*`, `docs/prompts/` and `docs/service-access.md`. The files in `docs/` are flat with other names. I treated the flat files as the spec. Do you want them renamed, or AGENTS.md updated?
3. **Email approval setting.** `email.require_approval` is a constructor argument. There is no settings table or UI yet. Which table should hold it?
4. **Approval mechanism.** The email connector raises `NeedsApproval`. Milestone 2 has to turn that into an approval row. Is that the shape you want?
5. **Foreign keys.** `email_log.turn_id` and `approval_id` are plain uuids because `turns` and `approvals` do not exist yet. Add the keys in the migration that creates those tables?
6. **Catalogue.** `CATALOGUE` includes `scrutiny` and `prometheus`, which are not Vaultwarden items in the setup doc. It omits `litellm`, `discord` and `firefly-proxy`. Which connectors belong in it?
7. **Live Vaultwarden.** `bw` is not installed here. Tests and the end-to-end run used a fake `bw`. Can you run once against the real vault and tell me what breaks?
