# YETI on the box

GitHub Actions builds four images on every push and publishes them to GHCR only from `main`, tagged
with the commit. Deploying is by hand, on the box, from a copy of this folder.

## Once

1. Make the homelab changes in [HOMELAB-CHANGES.md](HOMELAB-CHANGES.md).
2. `cp .env.example .env && chmod 600 .env`, and fill it in.
3. Run `db-logins.sql` (HOMELAB-CHANGES section 4).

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

## Trying the images away from the box

    deploy/smoke.sh <registry> <tag>

Runs these images as production against a throwaway Postgres, a stand-in model gateway, the tests'
sign-in server and the real Caddy block. It needs Docker and port 8000, and creates and removes its
own networks and volumes, all named `yeti-smoke…` and labelled `yeti.agent=1` (the database and proxy
images also make unnamed volumes; `down -v` takes them). It has no
Vaultwarden (a made-up credential is put in the encrypted cache) and does not start the Discord bot.
