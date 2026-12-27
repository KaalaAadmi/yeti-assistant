# M13 S6 plan: ready for the home run (session prompt 51)

Starting commit `a4e073a`. No image is built on the Mac (29 GiB free, Docker stopped); CI proves the
containers.

## Part 0: CI
- [x] The compose check gives every bind source a path, read from the compose file.
- [x] Python 3.13 pinned (`.python-version`, `requires-python`), and a test holding CI to the images'.
- [x] `gh` rules in AGENTS.md.
- [x] Watch the run: the first container run (52024129108) passed with nothing to fix.

## Part A
- [x] A1. Memory Defense. New banks get the block rule from `HINDSIGHT_API_DEFAULT_BANK_TEMPLATE`; the
      screener and `HINDSIGHT_API_ENABLE_BANK_CONFIG_API` are pinned too; all in the outward-options test.
      `HindsightBackend.retain` sets the policy before every write. (A first reading said no setting for
      the policy existed; the Part A review found the template.)
- [x] A2. CI: `main` gets a concurrency group per run and is never cancelled. Push is the last step of
      the last job: all five under `staging-<sha>` first, then tagged `<sha>`. A registry has no
      all-at-once push, so preflight also refuses a tag that lacks any image.
- [x] A3. Suites and lint each run alone (AGENTS.md §4).
- [x] A4 with B1. Renumber HOME-TESTS once; test for duplicate or unlogged steps.
- [x] A5. The failed-backup step locks a throwaway `YETI/_backup-test.md`.
- [x] A6. The pinned image already holds `BAAI/bge-small-en-v1.5` and `hindsight-ai/hs-rerank-1` in
      `/home/hindsight/.cache/huggingface/hub`, so no `yeti-hindsight` image. Smoke checks that the
      running container sees both.
- [x] A7. No `discord` Vaultwarden item in the access setup doc or anywhere else current.
- [x] Q105 to Q107 marked ANSWERED; Hindsight's key is `yeti-private` only.

## Part B
- [x] B4. `GET /v1/me` gains `via_tailscale` (the same flag the guards read). Both apps: House screens
      say "Turn on Tailscale to open this", reach screens say "Only yours…", the offline bar loses
      "Is Tailscale on?". DESIGN §7. API client regenerated.
- [x] B5. `GET /v1/system` gains `backup` from the job's status in Valkey; both System screens show it.
- [x] B3. `deploy/preflight.sh` (bash, docker, coreutils). Tests with a stand-in `docker` in the core
      suite; green and planted faults in `smoke.sh`.
- [x] B1. HOME-TESTS for production, and a scan test. The core image gets `evals/` so step "evals"
      runs on the box.
- [x] B2. `docs/RUNBOOK.md`, linked from README; the plan's "What only Arnav does" updated.
- [x] Reviewers (Arnav at home, attacker), Ponytail per part, PROGRESS; the final CI run is in the report.
