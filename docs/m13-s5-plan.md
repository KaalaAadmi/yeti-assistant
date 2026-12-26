# Milestone 13 session 5: Hindsight, backups, and S4's leftovers

Prompt: `docs/50-m13-s5-hindsight-and-backups.md`. From `7e84d4a`. CI for `afd9211` was green.
Test first; one commit per step.

## Start
- [ ] `AGENTS.md` section 5: a "Safety" part with the Docker rules.
- [ ] `QUESTIONS.md`: Q101 to Q104 answered. `HOMELAB-CHANGES.md`: `cap_drop: [NET_RAW]` on every other
  container on `homelab` and `db` (Q101); Prometheus out until after m13 (Q102, also HOME-TESTS 1.13).
- [ ] Q104: the limiter counts an expired, signed token as its person for 10 minutes. Test at 9 and 11.

## Part A
- [ ] A1 bot: `yeti_discord/settings.py` (its own, only what it reads), token from
  `YETI_DISCORD_BOT_TOKEN`, no database, vault, Valkey or `bw`; `discord` out of core's `ITEM_NAMES`;
  compose: `homelab` only, no `depends_on`, no `extra_hosts`, smaller `mem_limit`; `bw` out of its image.
  Compose test fails on `DATABASE`, `YETI_SECRET_KEY`, `BW_*`, `VALKEY` or `db`.
- [ ] A2 worker heartbeat from its own task in `worker.py`; test with four busy jobs.
- [ ] A3 `/join`, `/auth`, `/connect/google`, `/export` end on a page the tunnel serves: no link or
  redirect to `/`, a "Done, open the YETI app" state. Web tests; smoke tunnel checks.
- [ ] A4 CI `concurrency` per branch; report one run's length from GitHub.

## Part B
- [ ] B1 Hindsight: `ghcr.io/vectorize-io/hindsight-api:1.3.0` by digest (API only, no web UI, not the
  vendor's `images.hindsight.ai` gateway). Networks: `yeti-memory` only, an external **internal** network
  that also holds core, the worker, LiteLLM and Postgres, so Hindsight has no route out. API-key auth.
  Its own `hindsight` database, login and LiteLLM key. Local embedder and reranker (TRD). Every
  outward option off, held by a test: LLM trace, OTel traces, audit log, webhook, MCP, control plane,
  Hugging Face (offline, telemetry), LiteLLM's price-list download, FastMCP's update check.
- [ ] B2 test: Hindsight's settings name no role but `yeti-private`.
- [ ] B3 `yeti/backup.py` in a `yeti-backup` container (core image plus `postgresql-client`), nightly on
  its own timer: two `pg_dump`s through `yeti_backup` (SELECT and BYPASSRLS, explicit grants, not
  `pg_read_all_data`), **without `credential_cache`'s rows** (Vaultwarden data), the vault (links not
  followed), Valkey's timers, a manifest; written aside then renamed; 0700/0600; 7 kept. It writes a
  status file the worker reads, and the worker sends Arnav one notice on a failure or no backup in 26
  hours, naming the step only.
- [ ] B4 `yeti.backup restore` and `deploy/restore.sh`: checksums first; refuses a database with tables
  or a vault with files; timers already due are dropped. Drill into scratch names, changing no password.
- [ ] B5 the memory import: `python -m yeti.memory_import`, repeatable (m13-plan S5).
- [ ] B6 smoke: Hindsight runs with no route out; contract test against it; a stub model answers its
  calls; seed, back up, wipe, restore, start; same rows, a reminder fires once.
- [ ] B7 HOMELAB-CHANGES, HOME-TESTS, README, PROGRESS. Attacking reviewer, Ponytail review.

## After the advisor's review of the plan
- Smoke first: networks, volumes and containers named `yeti-smoke-*` and labelled `yeti.agent=1`, before any
  run. Part A's run comes before the Hindsight phase, which runs only Postgres, the gateway, Hindsight and
  core, natively (arm64), after a fresh disk check. Docker's VM (4 GB) is not resized.
- Backup status goes in one Valkey key (time, and a step from a fixed list), not a shared folder. The
  worker sends the notice with `day.once` and `day.notify`. A first start backs up at once.
- The backup container never calls `load_settings`; its environment, networks and mounts are held by test.
- Restore runs before `yeti-migrate` and before Hindsight starts; only an empty `schema_migrations` is
  allowed (and dropped). The smoke seeds the gateway credential again afterwards: it is not backed up.
- Memory Defense stays on (bank config API left enabled) and is proved against real Hindsight.
- Import: backend and `PgLinks` directly, `ensure_bank` first, id = uuid5 of the path, no tag means private.
- Heartbeat: check the timetable parse doesn't block the loop. Join/auth: a different person signing in keeps
  `to` only. Smoke follows Google's callback to its page, within the 10 unsigned calls a minute.
- Every caller of `db-logins.sql` gets the new passwords; CI builds, scans and pushes any new image.
