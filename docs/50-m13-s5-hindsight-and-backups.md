# Session prompt: milestone 13 session 5, Hindsight and backups

## Start

1. `git pull` on `m13-production`. Record the starting commit.
2. Arnav will say on the first line whether CI was green for `afd9211`. If it was red, he pastes the
   failing job's log, and you fix that first.
3. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md` (Q101 to Q104);
   - the last entry of `docs/PROGRESS.md`;
   - `docs/m13-plan.md`, session S5;
   - `docs/m13-s4-plan.md`;
   - the TRD's "Decided for milestone 13". It now has what S4 built, the answers to Q101 to Q104,
     and the Discord bot's least privilege.
4. Tailscale is off. Nothing answers on `localhost:4000` except the dev LiteLLM. Never touch the
   homelab.

S4 was solid. The attacking reviewer's body-cap and log findings were real and are fixed. Measuring
where host callers really arrive from, rather than guessing, was exactly right.

## First: Docker on the Mac (add this to `AGENTS.md`, section "Safety")

Last session the disk filled to 145 MB. Starting Docker Desktop also brought up Arnav's other
projects' containers, which then failed. From now on:

- **Check free space before any image build or smoke run** (`df -h /` and `docker system df`).
  Below 30 GB free, stop and say so. Never free space yourself outside the build cache your own
  builds made.
- **Never start, stop, restart or remove** a container, volume, network or VM you didn't create
  this session. That covers Colima, other projects' Compose stacks, and anything named `tbot_*`.
- **If starting Docker brings up other containers,** leave them running and tell Arnav. Don't work
  around them.
- **Label everything you create.** Use `--label yeti.agent=1` and a `yeti-smoke-` name prefix on
  images, networks and volumes. At the end of the session, remove only what carries that label,
  and list what you removed.
- **Smoke runs use their own Compose project name** (`yeti-smoke`), so their networks can never
  share a name with anyone else's.

## Answers (mark them ANSWERED)

- **Q101: A.** Core stays on `homelab`, `db` and `yeti-internal`. In `HOMELAB-CHANGES.md`, ask for
  `cap_drop: [NET_RAW]` on every other container on **both** `homelab` and `db`, because `db`'s
  gateway is now a trusted address. Say plainly that it's for this reason.
- **Q102: B.** `/metrics` comes after milestone 13.
  - Remove Prometheus from the box-callers steps in `HOMELAB-CHANGES.md` and HOME-TESTS 1.13. Keep
    the scrape job, marked "later".
  - `/metrics` stays on its list and keeps answering 404.
- **Q103: A.** Your reading is right.
- **Q104: B, but 10 minutes, not a day.** The grace only exists so an app whose token just expired
  gets a 401 and refreshes. Past 10 minutes after expiry, the token counts as unsigned. Test at 9
  and at 11 minutes.

## Part A: S4's leftovers

1. **The Discord bot has far too much** (TRD, "least privilege"). It reads every message in every
   channel it can see, so it is the part most exposed to outside text. Today it gets
   `YETI_SECRET_KEY`, the database login, the Vaultwarden login, `extra_hosts` for the vault host,
   and the `db` network.
   - Give it only `YETI_CORE_URL`, its service token, its Discord token, its channel settings, `TZ`
     and `YETI_ENV`.
   - Its Discord token comes from `.env`, as `YETI_DISCORD_BOT_TOKEN`. The bot doesn't run `bw` at
     all.
   - Take it off `db`. It needs no `depends_on` on `yeti-migrate` and no Valkey.
   - If the bot's code imports core's settings and needs those values to start, split its settings
     out. Don't hand it fake values.
   - Set its memory to what it really needs without `bw`.
   - The compose test fails if the bot ever gets a database login, `YETI_SECRET_KEY`, a `BW_*`
     setting, or `db`.
   - Core no longer passes Discord's token anywhere. Move it out of the Vaultwarden items core
     reads, if it's there.
2. **The worker's healthcheck must not depend on free job slots.** Write the heartbeat from its own
   thread or task, which a busy worker doesn't block. Some homelabs restart "unhealthy" containers,
   which would kill a running job. Test it with all four slots busy.
3. **Each tunnel flow must end on a page the tunnel serves.** Through the tunnel, Caddy serves only
   `/join`, `/auth`, `/connect/google` and `/export`, and `/` gives 404. So:
   - joining, signing in for an export, and connecting Google must each end on one of those pages,
     with a clear "done, open the YETI app" state, never a redirect to `/`;
   - check any sub-paths and query strings these flows use (`/join/<code>`, say) against the
     Caddy block;
   - add each flow to the smoke run's tunnel checks.
4. **CI.**
   - Add `concurrency` with `cancel-in-progress` per branch, so a stack of pushes doesn't build
     images several times over.
   - Keep the smoke run on every push.
   - Say how long one run takes, so Arnav can watch his Actions minutes.
5. **Rerun the smoke run on the final code,** after the disk check above. Last time's pass was from
   before the final fixes.

## Part B: S5, Hindsight and backups

Build S5 as `docs/m13-plan.md` describes, with these rules.

1. **Hindsight joins `deploy/compose.yaml`.** Give it:
   - its own `hindsight` database and login;
   - its own LiteLLM key. In `HOMELAB-CHANGES.md`, have Arnav create it as a virtual key limited to
     `yeti-private` and `yeti-embed`, with no other model;
   - the same locked settings as every other service;
   - no published port. Core is its only caller;
   - only the networks it needs, with Valkey off-limits unless it really uses it.

   Find **every** telemetry, analytics or update-check option in Hindsight's code or docs, and turn
   each off in the compose file. A test holds them off. Its config points only at LiteLLM, never at
   a cloud provider. Pin the image by digest.
2. **What goes into memory stays local.** The local-roles test from S3 already covers `yeti-embed`
   and `yeti-private`. Add a test that Hindsight's settings name no other role.
3. **Backups.** A `yeti-backup` job in the compose file (scheduled by the worker, or a small
   container with a timer, as you judge best). Each night it writes, into one folder on the box that
   Backrest (the homelab's restic) picks up:
   - a `pg_dump` of `yeti` and one of `hindsight`, each through a **read-only backup login**;
   - a copy of the vault folder;
   - whatever in Valkey can't be rebuilt from Postgres. Find out what that is and say so. If
     nothing, back none of it up;
   - a small manifest: the time, the migration version, sizes and checksums.

   The rules:
   - Never put `.env`, `YETI_SECRET_KEY` or any Vaultwarden data in the backup. Arnav keeps
     `YETI_SECRET_KEY` in his password manager.
   - The folder is readable only by the backup user.
   - The dumps are private data (health, money, notes). In `HOMELAB-CHANGES.md`, say they must
     reach Google Drive or the USB SSD only through Backrest's encryption, never synced as they
     are.
   - Keep 7 nightly copies on the box.
   - A failed backup sends one notice to Arnav, through the usual notices, naming only the step
     that failed.
4. **Restores.** A `deploy/restore.sh` that takes a backup folder and restores it into an empty
   Postgres and an empty vault folder, and into Valkey if it holds anything. The smoke run proves
   it:
   - seed data;
   - back up;
   - wipe;
   - restore;
   - start core;
   - the same notes, reminders, memories and people are there, and a reminder still fires once.

   Add a monthly restore drill to HOME-TESTS. It restores into a scratch database on the box, never
   over the real one.
5. **HOME-TESTS:**
   - Hindsight's key really refuses a cloud model;
   - the backup folder's permissions;
   - Backrest picks the folder up encrypted;
   - one real restore drill.

Done when it matches S5's "done when" in the plan, plus Part A.

## How to work

`AGENTS.md` section 4 applies:
- plan;
- test-driven-development;
- a reviewer per part. For Part B, the reviewer's job is to get private data out:
  - from Hindsight to anywhere but LiteLLM's local roles;
  - from a backup to anything readable without the restic key;
  - from the bot to a database or a secret.
- Ponytail per part;
- `set -o pipefail`;
- no AI attribution.

Consult the advisor:
- after the plan;
- before the bot change and the backup job;
- on a repeated failure;
- before the report.

The advisor switches off on 5 January. If this session starts on or after that date, Arnav starts
it with `claude --model opus`; skip the advisor steps, and run one extra fresh reviewer before the
report instead.

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:
- the free disk space at the start and at the end;
- what you created in Docker, and what you removed;
- the checks, including the smoke run on the final code;
- Part A, with test names;
- the S5 table: each rule, with its tests;
- Hindsight's telemetry options, and how each is turned off;
- what Valkey holds that a backup must keep;
- one CI run's length;
- what the reviewers tried, and what they found;
- the Ponytail result;
- the attribution check;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md docs/m13-plan.md deploy/HOMELAB-CHANGES.md deploy/compose.yaml`,
  pasted in full.
