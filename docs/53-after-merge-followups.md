# Session prompt: three follow-ups after the milestone 13 merge

A short session. `m13-production` has been merged into `main`.

## Start

1. `git checkout main && git pull`, then make a branch `m13-followups`. Record the starting commit.
2. Read `AGENTS.md`, the last entry of `docs/PROGRESS.md`, `docs/RUNBOOK.md` and
   `.github/workflows/`.
3. Check the disk as `AGENTS.md` says. Use `gh` for CI only. Tailscale is off. Never touch the
   homelab.
4. `docs/YETI – service access setup.md` has been re-exported from Arnav's source doc. Its
   Scrutiny, Prometheus, Discord and master-password lines are now right. Don't edit it.

## Fixes

1. **CI doesn't run the web, phone or API client suites,** so a merge can break the apps without
   anything going red.
   - Add them to the `test` job, or to jobs of their own: web `vitest` and `tsc --noEmit`, phone
     `jest` and `tsc --noEmit`, the API client's tests.
   - Images are pushed only when these pass too.
   - Extend the workflow test so it fails if any suite is missing.
   - Say how much time it adds to a run.
2. **Bus and Luas times are estimates for up to a week after the box first starts,** because the
   timetable only downloads on Mondays at 04:00.
   - When the worker starts and finds no timetable, or one more than 8 days old, it fetches one
     once, in the background. Starting must not wait for it, and a failure must not stop the
     worker.
   - The Monday job stays.
   - Test all four cases: none, fresh, stale, and a failed download.
   - Take the "wait for the first Monday" notes out of HOME-TESTS 1.9 and 2.1.
3. **The README's Home Assistant phone-signal automation sends no `person`,** so every call would be
   refused.
   - Put `person: "<YETI name>"` in its `data:`.
   - Remove the runbook's note that works around it.
   - A test that reads the README's YAML blocks and checks that each `rest_command` payload's
     fields are in its automation's `data:` would catch this kind of drift.

## How to work

`AGENTS.md` section 4 applies:
- test-driven-development for items 2 and 3;
- Ponytail on the whole diff;
- each suite run on its own;
- no AI attribution.

Push, then `gh run watch` until every job is green, including the new app jobs. Don't merge and
don't open the pull request.

Consult the advisor before the report. The advisor switches off on 5 January. If this session
starts on or after that date, Arnav starts it with `claude --model opus`; skip the advisor.

## The report

Short, in your final reply:
- the CI run's link, each job with its result and time;
- each fix, with its tests;
- the Ponytail result;
- the attribution check;
- "For Claude": `git diff <starting commit>..HEAD -- docs/HOME-TESTS.md docs/RUNBOOK.md README.md .github/workflows/`,
  pasted in full.
