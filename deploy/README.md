# YETI on the box

GitHub Actions builds five images on every push and publishes them to GHCR only from `main`, tagged
with the commit. Deploying is by hand, on the box, from a copy of this folder.

The full steps, with what to do when something goes wrong, are in [the runbook](../docs/RUNBOOK.md).

## Once

1. Make the homelab changes in [HOMELAB-CHANGES.md](HOMELAB-CHANGES.md).
2. `cp .env.example .env && chmod 600 .env`, and fill it in.
3. Run `db-logins.sql` (HOMELAB-CHANGES section 4).
4. After the first sign-in, bring the memory notes into Hindsight (safe to repeat):
   `docker compose exec yeti python -m yeti.memory_import`

## Deploy and upgrade

    # put the commit's SHA in YETI_IMAGE_TAG in .env, then
    docker compose pull && docker compose up -d
    docker compose ps          # everything healthy; yeti-migrate exited 0
    docker compose logs yeti   # the connector table, and any setting core refused

`yeti-migrate` runs first; core, the worker and the bot wait for it.

## Roll back

    # put the previous SHA back in YETI_IMAGE_TAG, then
    docker compose pull && docker compose up -d

Migrations are not undone. An older core starts against a newer schema; if a migration removed
something the old release reads, restore the dump taken before the upgrade instead.

## Backups

The `yeti-backup` job writes one folder a night into `YETI_BACKUP_DIR`, named for its time in UTC:
both database dumps, the vault, the running timers and `manifest.json` (time, migration version,
size and checksum of each file). It keeps 7. A failed or missing backup sends one notice to the
owner naming the step. To make one now:

    docker compose exec yeti-backup python -m yeti.backup now

## Restore

Into empty databases and an empty vault folder only: it refuses anything else.

    docker compose stop yeti yeti-worker yeti-hindsight yeti-backup
    # empty them: drop the `yeti` and `hindsight` databases, run db-logins.sql again,
    # and move the old vault folder aside and make an empty one
    ./restore.sh 20270105T023000Z
    docker compose up -d

`./restore.sh <folder> --drill` puts it into `yeti_drill` and `hindsight_drill` instead and touches
nothing else; HOME-TESTS has the drill. A reminder that was delivered after the backup was made is
delivered once more after a real restore.

The cached credentials are not in the backup, so core starts only once it can reach Vaultwarden. If a
restore stops half way it says so: drop both databases, run `db-logins.sql` again, empty the vault
folder and run it again.

## Trying the images away from the box

    deploy/smoke.sh <registry> <tag>

Runs these images as production against a throwaway Postgres, a stand-in model gateway, the tests'
sign-in server, the real Hindsight and the real Caddy block, then backs up, wipes and restores. It needs Docker and port 8000, and creates and removes its
own networks and volumes, all named `yeti-smoke…` and labelled `yeti.agent=1` (the database and proxy
images also make unnamed volumes; `down -v` takes them). It has no
Vaultwarden (a made-up credential is put in the encrypted cache) and does not start the Discord bot.
