# M13 S6 plan: ready for the home run (session prompt 51)

Starting commit `a4e073a`. No image is built on the Mac (29 GiB free, Docker stopped); CI proves the
containers.

## Part 0: CI
- [x] The compose check gives every bind source a path, read from the compose file.
- [x] Python 3.13 pinned (`.python-version`, `requires-python`), and a test holding CI to the images'.
- [x] `gh` rules in AGENTS.md.
- [ ] Watch the run; fix what the first container run finds.

## Part A
- [ ] A1. Memory Defense. Hindsight 1.3.0 has **no** setting for the policy (`memory_defense=None` is
      hard-coded; it is per bank, and core sets it). Compose pins what it can: the screener
      (`HINDSIGHT_API_MEMORY_DEFENSE_EXTENSION`) and `HINDSIGHT_API_ENABLE_BANK_CONFIG_API=true`; both
      in the outward-options test. `HindsightBackend.retain` calls `ensure_bank` itself, so
      `memory_sync` can't write to a bank with no policy.
- [ ] A2. CI: `main` gets a concurrency group per run and is never cancelled. Push is the last step of
      the last job: all five under `staging-<sha>` first, then tagged `<sha>`. A registry has no
      all-at-once push, so preflight also refuses a tag that lacks any image.
- [x] A3. Suites and lint each run alone (AGENTS.md §4).
- [ ] A4 with B1. Renumber HOME-TESTS once; test for duplicate or unlogged steps.
- [ ] A5. The failed-backup step locks a throwaway `YETI/_backup-test.md`.
- [ ] A6. The pinned image already holds `BAAI/bge-small-en-v1.5` and `hindsight-ai/hs-rerank-1` in
      `/home/hindsight/.cache/huggingface/hub`, so no `yeti-hindsight` image. Smoke checks that the
      running container sees both.
- [ ] A7. No `discord` Vaultwarden item in the access setup doc or anywhere else current.
- [ ] Q105 to Q107 marked ANSWERED; Hindsight's key is `yeti-private` only.

## Part B
- [ ] B4. `GET /v1/me` gains `via_tailscale` (the same flag the guards read). Both apps: House screens
      say "Turn on Tailscale to open this", reach screens say "Only yours…", the offline bar loses
      "Is Tailscale on?". DESIGN §7. API client regenerated.
- [ ] B5. `GET /v1/system` gains `backup` from the job's status in Valkey; both System screens show it.
- [ ] B3. `deploy/preflight.sh` (bash, docker, coreutils). Tests with a stand-in `docker` in the core
      suite; green and planted faults in `smoke.sh`.
- [ ] B1. HOME-TESTS for production, and a scan test. The core image gets `evals/` so step "evals"
      runs on the box.
- [ ] B2. `docs/RUNBOOK.md`, linked from README; the plan's "What only Arnav does" updated.
- [ ] Reviewers (Arnav at home, attacker), Ponytail per part, final CI run green, PROGRESS.
