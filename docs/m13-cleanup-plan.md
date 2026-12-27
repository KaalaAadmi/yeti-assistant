# Milestone 13 clean-up before the merge (prompt 52). Start: 58a34cc

- [x] Q108 marked ANSWERED (A). Runbook "Secrets" and "Restore after losing the box"; HOMELAB-CHANGES
      Backups: Vaultwarden and Authentik plans in Backrest, folders "check where yours keeps it".
- [x] 1. Failing test: every `item` connector in the registry is in `ITEM_NAMES`. Add `scrutiny`,
      `prometheus`. Access setup doc: both rows (a placeholder password: an item without one is
      skipped). HOME-TESTS 1.9.
- [x] 2. 1.6.3 uses Safari at `/connect/google#state=check&code=check`, a tunnel page whose call can
      make or refuse the first owner. No renumbering. The "after step 1.6" checks of 1.3 and 1.4 move
      into 1.6.
- [x] 3. HOME-TESTS 3.9 as separate steps.
- [x] 4. Runbook Discord permissions = the TRD's list.
- [x] 6. Tests: a database ahead is accepted (core); dbmate `migrate` exits 0 with versions its folder
      lacks (CI's throwaway Postgres).
- [x] 5. Fresh reviewer over 67bad7d..ed074ab; fix what it finds.
- [ ] Ponytail review, suites one by one, push, CI green.
