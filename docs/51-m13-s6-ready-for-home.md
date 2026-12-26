# Session prompt: milestone 13 session 6, ready for the home run

## Start

1. `git pull` on `m13-production`. Record the starting commit.
2. **CI was red on `f23de44`,** and fixing it comes before anything else. The core job failed in
   `test_compose_itself_accepts_the_file`, with this error:

   ```
   service "yeti-backup" refers to undefined volume 1
   ```

   The test sets every variable to `"1"`, so the new `YETI_BACKUP_DIR` bind source reads as a volume
   name. Fix it so the test can't be caught out by a new mount again: give every variable used as a
   bind-mount source a path, worked out from the compose file, not from a hand-kept list.
   - **Python version.** The same run used **CPython 3.15.3**, but the images use 3.13. Pin 3.13
     for `uv` in CI and in the repo (`.python-version` and `requires-python`), and add a test that
     fails if CI's Python and the images' Python differ.
   - **The other jobs probably never ran,** so the images, Hindsight, the backup image,
     `restore.sh` and `smoke.sh` have still never run in containers. Expect more failures once
     they do.
3. **`gh` is installed now. Use it to read CI, and nothing else.** Add this to `AGENTS.md`
   "Safety":
   - allowed: `gh run list`, `gh run view` (including `--log-failed`), `gh run watch`, and
     `gh run rerun` for a run that failed for a reason outside the code;
   - never: `gh pr merge`, `gh pr create`, `gh release`, `gh secret`, `gh variable`, `gh repo`,
     `gh workflow run`, `gh auth`, or `gh api` with any method but GET.

   After each push that should pass, run `gh run watch` on its run. Nothing counts as done until
   that run is green, with every job.
4. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md` (Q105 to Q107);
   - the last entry of `docs/PROGRESS.md`;
   - `docs/m13-plan.md`: S6, "What only Arnav does" and "The end-to-end home run";
   - `docs/HOME-TESTS.md`, all of it;
   - `deploy/HOMELAB-CHANGES.md`, `deploy/README.md`, `docs/design/DESIGN.md` §7 and §8;
   - the TRD's "Decided for milestone 13". It now has what S5 built and the answers to Q105 to
     Q107.
5. Check the disk and Docker as `AGENTS.md` "Safety: Docker on the Mac" says. Tailscale is off.
   Never touch the homelab.

S5 was careful work. The restore that refuses changed and planted files, the read-only backup
login, and checking that restored tables keep their exact rights were all right.

## Answers (mark them ANSWERED)

- **Q105: A.** Keep `yeti-memory`.
- **Q106: B.** Hindsight's key allows `yeti-private` only. Update `HOMELAB-CHANGES.md` and HOME-TESTS
  1.14.
- **Q107: A.**

## Part A: S5's leftovers

1. **Memory Defense must be on explicitly.** The plan says "Memory Defense on". The compose file
   doesn't set it, so it rests on Hindsight's default, which a version bump can change. Set it in
   the compose file, and add it to the outward-options test as a value that must be on.
2. **CI must never push half a release.** My instruction to cancel older runs on every branch was
   wrong for `main`:
   - cancel older runs on other branches only, never on `main`;
   - push to GHCR in one final job, only after every image has built, the scan has passed and the
     smoke run has passed. Either all images of a commit are pushed, or none;
   - extend the workflow test to hold both.
3. **A commit went in with failing tests.** Add to `AGENTS.md` section 4:
   - run each test suite as its own command, and read that command's exit code;
   - lint is a separate command;
   - never decide a commit on a chained command's final status.
4. **HOME-TESTS numbering.** S5 added "3.14 Monthly restore drill", but 3.14 is already "What core
   answers from where".
   - Renumber.
   - Add a check, run by the core suite, that fails on a duplicate step number, or on a step
     missing from the results log, or listed there twice.
5. **The failed-backup step uses a real note.** HOME-TESTS 1.15.4 runs `chmod 000` on a vault file.
   Make it create a throwaway `YETI/_backup-test.md`, lock that file, then delete it.
6. **Hindsight's models.** On `yeti-memory`, with `HF_HUB_OFFLINE=1`, Hindsight can't download
   anything. Confirm that the pinned image already holds its embedder and reranker.
   - If it does, say where.
   - If it doesn't, build a small `yeti-hindsight` image on top of the pinned one, with the models
     baked in by digest or revision, and add it to CI's build, scan and push.

   The smoke run must start Hindsight as the compose file does.
7. **The access setup doc** still lists a `discord` Vaultwarden item. Remove it, and find any other
   place that does the same.

## Part B: S6, ready for the home run

1. **Rewrite HOME-TESTS for production (Q86).** Every step must name a command or a screen that
   exists in production:
   - `docker compose exec yeti python -m …` instead of `cd core && uv run …`;
   - `deploy/.env`, not the dev `.env`;
   - no `localhost`, no dev login, no `/v1/dev/`.
   - Put Part 1 in the order of the plan's "end-to-end home run" table, with 1.11 to 1.15 where
     their dependencies put them.
   - Check that Part 3 has the sign-in from outside the tailnet and the restore drill the plan
     asks for.
   - A test scans the production steps and fails on `uv run`, `localhost`, `YETI_DEV_LOGIN`,
     `/v1/dev/` or `dev_seed`.
2. **`docs/RUNBOOK.md`** (and link it from `README.md`). Write it for Arnav, at the box, in order.
   Each step has its command and how to tell it worked.
   - **First-time setup:**
     - the HomeLab changes (fixed addresses, networks, `NET_RAW`, Caddy, the tunnel);
     - Postgres: the logins and `pgvector`;
     - LiteLLM: roles, no fallbacks, Hindsight's key;
     - Authentik (HOME-TESTS 1.10);
     - the Vaultwarden items;
     - the backup user and folder, and Backrest;
     - `deploy/.env`;
     - `preflight.sh` (item 3);
     - `pull` and `up`;
     - then HOME-TESTS.
   - **Upgrade:** the CI run is green and the images are pushed; then `pull` and `up`; then what to
     watch.
   - **Roll back:** the previous `YETI_IMAGE_TAG`. Also when a rollback is **not** safe (a
     migration that changed data), and what to do then.
   - **Restore after losing the box,** in order: Vaultwarden first, then Postgres and its logins,
     then `restore.sh`, then `up`. Say what is lost (since last night) and what repeats (Q107).
   - **When something is wrong:**
     - core won't start: read its start-up message, with each message the checks can print and its
       fix;
     - a backup-failed notice;
     - an owner screen gives 404;
     - the bot is offline;
     - Hindsight is unhealthy.
   - **Secrets:**
     - what each one is;
     - where its copy lives (`YETI_SECRET_KEY` in Arnav's password manager);
     - which ones can be rotated, and how;
     - what happens if `YETI_SECRET_KEY` is lost.

   Update the plan's "What only Arnav does" list to match what S1 to S5 really built: the bot's
   token in `.env`, four logins, `yeti-memory`, the backup user, `NET_RAW`, and the fixed addresses.
3. **`deploy/preflight.sh`,** which Arnav runs on the box before the first `up` and before each
   upgrade. It is **read-only**:
   - it changes nothing;
   - it never prints a secret, only "set" or "missing";
   - each check is one line, ok or failed, with the fix;
   - it exits non-zero on any failure.

   It checks:
   - **`.env`:** it's complete against `.env.example`;
   - **addresses:** none of the fixed addresses collide, and each is inside its network's subnet
     and outside Docker's range;
   - **networks:** `yeti-memory` exists, is internal, and has Postgres and LiteLLM on it;
   - **Postgres:** version 17 or older, and `pgvector` available;
   - **folders:** the backup folder's owner and mode, and the vault group-readable;
   - **images:** the images for `YETI_IMAGE_TAG` exist on GHCR;
   - **disk:** free space on the box.

   Test it in the smoke run: green on the smoke setup, and red with the right line for each fault
   you plant.
4. **The owner off Tailscale.** Through the tunnel, the owner screens answer 404 and the "reach"
   screens show only Arnav's own things (Q100). Today the apps show that as a failure or a bare
   list.
   - `GET /v1/me` gains `via_tailscale`, for everyone. It says nothing about anyone else.
   - For the owner without Tailscale:
     - the House screens show one line, "Turn on Tailscale to open this", instead of an error;
     - History and the other reach screens show "Only yours. Turn on Tailscale to see everyone's."
       above the list.
   - The offline bar no longer says "Is Tailscale on?", since household members don't need
     Tailscale now. It says "Can't reach YETI. Check your connection."
   - Update DESIGN.md §7 (phone "Offline", plus the new owner state) and add tests in both apps.
5. **System shows real backups.** DESIGN.md's System screen has a backups row. It should show the
   last backup's time and result (ok, or the step that failed) from what the backup job already
   reports. If that isn't cheap, write a question instead of building it.
6. **The merge.** Don't merge. In the report, give Arnav the exact steps to merge `m13-production`
   into `main`:
   - only after CI is green on the last commit;
   - through a pull request, with no force-push;
   - what CI then does on `main`;
   - which commit's images the home run should use.

Done when it matches S6's "done when" in the plan, plus Part A. That means all of this:
- every suite passes;
- the CI run on the final commit is green in every job, including the image builds, the scan
  and the smoke run, and you have seen it with `gh run watch`;
- the HOME-TESTS check and the production-steps scan pass;
- preflight is tested.

## How to work

`AGENTS.md` section 4 applies:
- plan;
- test-driven-development;
- a reviewer per part.

For Part B, run two reviewers:
- **Arnav at home.** Follows `RUNBOOK.md` and HOME-TESTS literally, as if on a fresh box. Lists
  every step that is missing, out of order, unclear, or names a command, file, setting or screen
  that doesn't exist.
- **An attacker.** Looks at `via_tailscale` and `preflight.sh` for anything that leaks or changes
  something.

Then:
- Ponytail per part;
- `set -o pipefail`, and suites run alone (Part A, item 3);
- no AI attribution.

Consult the advisor:
- after the plan;
- before the runbook;
- on a repeated failure;
- before the report.

The advisor switches off on 5 January. If this session starts on or after that date, Arnav starts
it with `claude --model opus`; skip the advisor steps, and run one extra fresh reviewer before the
report instead.

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:
- the free disk space at the start and at the end, and what you created and removed in Docker;
- every suite, run alone, with its result;
- the final commit's CI run: its link, each job's result and the total time;
- what the first CI runs with containers found, and how each was fixed;
- Part A, with test names;
- the S6 table: each item, with its tests;
- `RUNBOOK.md`'s headings, and preflight's checks;
- each HOME-TESTS step that changed, old number to new number;
- what both reviewers found;
- the Ponytail result;
- the attribution check;
- the merge steps for Arnav;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md docs/m13-plan.md docs/RUNBOOK.md deploy/HOMELAB-CHANGES.md deploy/compose.yaml .github/workflows/`,
  pasted in full.
