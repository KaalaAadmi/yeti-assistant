# Milestone 13 clean-up before the merge (prompt 52). Start: 58a34cc

- [ ] Q108 marked ANSWERED (A). Runbook "Secrets" and "Restore after losing the box"; HOMELAB-CHANGES
      Backups: Vaultwarden and Authentik plans in Backrest, folders "check where yours keeps it".
- [ ] 1. Failing test: every `item` connector in the registry is in `ITEM_NAMES`. Add `scrutiny`,
      `prometheus`. Access setup doc: both rows (a placeholder password: an item without one is
      skipped). HOME-TESTS 1.9.
- [ ] 2. No tunnel page can attempt the first owner, so the iPhone build moves into 1.6, before that
      check; 1.12 becomes 1.11. The "after step 1.6" checks of 1.3 and 1.4 move into 1.6.
- [ ] 3. HOME-TESTS 3.9 as separate steps.
- [ ] 4. Runbook Discord permissions = the TRD's list.
- [ ] 6. Tests: a database ahead is accepted (core); dbmate `migrate` exits 0 with versions its folder
      lacks (CI's throwaway Postgres).
- [ ] 5. Fresh reviewer over 67bad7d..ed074ab; fix what it finds.
- [ ] Ponytail review, suites one by one, push, CI green.
