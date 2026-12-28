# Session prompt: keep the bus and Luas timetable fresh

A short session, on a new branch `timetable-refresh` from `main`.

## Start

1. `git checkout main && git pull && git checkout -b timetable-refresh`. Record the starting commit.
2. Read `AGENTS.md`, the last entry of `docs/PROGRESS.md`, `core/yeti/connectors/tfi.py`,
   `core/tests/test_timetable_start.py`, and the worker's schedule.
3. Check the disk as `AGENTS.md` says. Use `gh` for CI only. Tailscale is off. Never touch the
   homelab, and never download the real timetable in a test.

## Why

The static timetable (GTFS) is downloaded only on Mondays at 04:00, plus once at start since
prompt 53. The NTA republishes it whenever a timetable changes, not on a fixed day, and the
realtime feed only lines up with the static file of the same version. Live delays and
cancellations still come from the realtime feed. So:

## What to build

1. **Check every day, at 03:30 Dublin time,** before any morning routine runs.
   - Ask with a conditional request (`If-None-Match` or `If-Modified-Since`, from the last
     download), so an unchanged file costs one small request. If the server answers 200 anyway,
     compare a checksum and skip the unpack when nothing changed.
   - The Monday-only job goes.
2. **Retry a failed download** hourly, up to six times, then wait for the next daily check. A
   failure never stops the worker, and the old timetable stays in use until a new one is unpacked
   whole. Swap them in one step, never half written.
3. **Check at once when someone changes their commute stops** (`TFI_STOP_IDS`, or stops in their
   Settings, whichever the code has), in the background, so new stops don't wait a day.
4. **A "Refresh timetable" button** for the owner, on the System screen in both apps.
   - It starts the same background check and says "Checking…". When it's done, it says "Up to
     date", "Updated" or "Couldn't download: try again later".
   - It belongs on the Tailscale-only list in `network.py` (it's owner maintenance), and the
     route-table test must still pass.
   - Rate-limit it to one run at a time. A second press while one runs just shows the running one.
5. **System shows the timetable's date** (the feed's own version or date, and when it was last
   checked), so a stale one is visible without the terminal.
6. **HOME-TESTS 2.1:** add one line. On System, the timetable date is today's or recent, and
   Refresh timetable says "Up to date".

## Tests

TDD for each:
- an unchanged file isn't unpacked;
- a changed file is swapped in whole;
- a failed download keeps the old one and retries;
- a stop change triggers a check;
- the button's route answers only the owner over Tailscale;
- two presses run once;
- the daily job is scheduled at 03:30 Dublin time, across a clock change.

Use a fake server. No test may reach the NTA.

## How to work

`AGENTS.md` section 4 applies:
- plan;
- test-driven-development;
- one reviewer;
- Ponytail;
- each suite run on its own;
- no AI attribution.

Push, then `gh run watch` until every job is green. Don't merge, and don't open the pull request.

From 5 January, Arnav starts sessions with `claude --model opus`. Before that, consult the advisor
after the plan and before the report.

## The report

Short, in your final reply:
- the CI link, with each job and its time;
- what you built, with its tests;
- the reviewer's and Ponytail's results;
- the attribution check;
- "For Claude": `git diff <starting commit>..HEAD -- docs/HOME-TESTS.md docs/PROGRESS.md core/yeti/network.py`,
  pasted in full.
