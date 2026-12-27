# YETI runbook

For Arnav, at the box. Set up once, upgrade, roll back, restore, and what to do when something is
wrong. `docs/HOME-TESTS.md` is the test run that follows the first set-up.

**Every box command runs as root** (`sudo -i`), from `/opt/yeti/deploy`, so that one user holds the
checkout, `.env` and the GHCR login. `<domain>` is the house's domain. `PG` is the name of the
shared Postgres container: set it once per shell with `PG=<its name>`.

## First-time setup

### 1. The code

    git clone https://github.com/KaalaAadmi/yeti-assistant /opt/yeti    # a read-only token
    cd /opt/yeti/deploy

Choose the commit of `main` to run: its `images` run on GitHub Actions is green in every job. Then
`git -C /opt/yeti checkout <that commit>`. The compose file and the scripts must be the same commit
as the images.

*Worked:* `git -C /opt/yeti log -1 --oneline` shows that commit.

### 2. HomeLab changes

In the homelab's own repo, do `deploy/HOMELAB-CHANGES.md` sections 1 to 3: the fixed addresses, the
`yeti-memory` network with Postgres and LiteLLM on it, `cap_drop: [NET_RAW]` on their neighbours, the
Caddy block, and the tunnel hostname (through Caddy).

*Worked:* `docker network inspect yeti-memory --format '{{.Internal}} {{range .Containers}}{{.Name}} {{end}}'`
says `true` and names Postgres and LiteLLM.

### 3. Postgres logins and pgvector

Four new passwords, letters and digits (`openssl rand -hex 24`); keep them for `.env`.

    docker cp db-logins.sql $PG:/tmp/
    docker cp db-database.sql $PG:/tmp/
    docker exec $PG psql -U postgres -d postgres -v owner_password=... -v app_password=... \
        -v hindsight_password=... -v backup_password=... -f /tmp/db-logins.sql

*Worked:* it ends with no `ERROR`; `docker exec $PG psql -U postgres -c "\l"` lists `yeti` and
`hindsight`. An error naming `vector` means the Postgres image lacks pgvector (HOMELAB-CHANGES
section 4).

### 4. LiteLLM: roles and Hindsight's key

Map every role in `deploy/litellm.yaml`. `yeti-private`, `yeti-stt`, `yeti-tts`, `yeti-vision` and
`yeti-embed` are local, with no fallback and no `default_fallbacks`. Then make Hindsight's own key:

    curl -s http://<litellm address>:4000/key/generate -H "Authorization: Bearer $LITELLM_MASTER_KEY" \
        -H 'Content-Type: application/json' -d '{"models": ["yeti-private"], "key_alias": "hindsight"}'

*Worked:* the answer has a `key`; it goes in `.env` as `YETI_HINDSIGHT_LITELLM_KEY`.

### 5. Authentik

Do HOME-TESTS step 1.4.

*Worked:* the provider page shows the issuer and the client id, and the two redirect addresses.

### 6. Vaultwarden items

YETI's collection holds the items in `docs/YETI – service access setup.md`. `litellm` is required: core
does not start without it. The Discord bot's token is not an item; it goes in `.env`.

*Worked:* step 10 lists them.

### 7. The backup user and Backrest

    useradd --system --no-create-home yeti-backup
    install -d -m 700 -o yeti-backup -g yeti-backup /srv/yeti-backups
    chmod -R g+rX <vault folder>

In Backrest, add `/srv/yeti-backups` to a plan that runs after 02:30, skipping `.partial-*`. Keep its
repository password outside the box.

*Worked:* `ls -ld /srv/yeti-backups` shows `drwx------ yeti-backup yeti-backup`.

### 8. `.env`

    cp .env.example .env && chmod 600 .env

Fill it in; the file says what each line is. Secrets marked `openssl rand -hex 32` are new ones.
`YETI_IMAGE_TAG` is the commit from step 1. Put a copy of `YETI_SECRET_KEY` in your password manager.

*Worked:* step 9 is all `ok`.

### 9. Preflight

    docker login ghcr.io          # a classic token with read:packages only
    ./preflight.sh

It only reads. Each line is `ok`, or `FAIL` with the fix.

*Worked:* every line says `ok` and it exits 0.

### 10. Pull and start

    docker compose pull
    docker compose run --rm --no-deps yeti python -m yeti.credentials --check
    docker compose up -d
    docker compose ps -a

*Worked:* `--check` lists your items with masked secrets; `yeti-migrate` has exited 0 and every other
service says healthy (give Hindsight a few minutes); `docker compose logs yeti` shows the connector
table and no error; `https://yeti.<domain>` over Tailscale shows Sign in.

### 11. After the first sign-in

    docker compose exec yeti python -m yeti.memory_import    # safe to repeat

*Worked:* it says how many notes it brought in. Then run `docs/HOME-TESTS.md`, from 1.1.

## Upgrade

1. The new commit is on `main` and its `images` run is green in every job: the five images are pushed.
2. Back up, and note the folder's name and the commit you run now:

       docker compose exec yeti-backup python -m yeti.backup now
       ls /srv/yeti-backups | tail -1
       git -C /opt/yeti log -1 --format=%H

3. Get the new code and images:

       git -C /opt/yeti fetch && git -C /opt/yeti checkout <new commit>
       # put <new commit> in YETI_IMAGE_TAG in .env; add any new lines from .env.example
       ./preflight.sh
       docker compose pull && docker compose up -d

4. Watch: `docker compose ps -a` (`yeti-migrate` exited 0, the rest healthy, still so after five
   minutes), `docker compose logs -f yeti`, and one message in chat.

## Roll back

First see whether the new release changed the database:

    git -C /opt/yeti diff --stat <old commit> <new commit> -- core/migrations

**Nothing listed, or migrations that only add** tables or columns: go back.

    git -C /opt/yeti checkout <old commit>
    # put <old commit> back in YETI_IMAGE_TAG in .env
    docker compose pull && docker compose up -d

An older core starts against a newer schema. Migrations are not undone.

**Not safe** when a listed migration drops, renames or rewrites something (read it: `DROP`, `RENAME`,
`UPDATE`, `DELETE`, `ALTER ... TYPE`): the old release would read data that changed under it. Go back
to the backup you made before the upgrade: set the old commit and tag as above, then
"Put a backup back over a running box". Everything since that backup is lost.

## Put a backup back over a running box

`restore.sh` goes only into empty databases and an empty vault folder, so empty them first. Stop
whatever else writes the vault (sync, Obsidian).

    docker compose stop yeti yeti-worker yeti-discord yeti-hindsight yeti-backup
    docker exec $PG psql -U postgres -c "DROP DATABASE yeti WITH (FORCE)" -c "DROP DATABASE hindsight WITH (FORCE)"
    # run db-logins.sql again, with the passwords in .env (step 3 of the set-up)
    mv <vault> <vault>.before-restore        # keep it until you have checked the restore
    install -d -m 750 -o <YETI_UID> -g <YETI_GID> <vault>
    docker compose exec yeti-valkey sh -c 'REDISCLI_AUTH="$VALKEY_PASSWORD" valkey-cli flushall'
    ./restore.sh <backup folder>
    docker compose up -d

*Worked:* `restore.sh` prints `ok` for `yeti`, `hindsight` and `vault` and the timers; the app shows
your notes and reminders. Lost: everything since that backup. A reminder delivered after it is
delivered once more (Q107). If it stops half way it says so: drop both databases, run `db-logins.sql`,
empty the vault folder and run it again.

## Restore after losing the box

You need, from outside the box: Vaultwarden's own backup, the Backrest repository and its password,
`.env` (above all `YETI_SECRET_KEY`), the APNs `.p8` file, and Authentik's backup.

1. **Vaultwarden first**, from its own backup: core gets its credentials from it, and the backup of
   YETI holds none.
2. The homelab (Postgres with pgvector, LiteLLM, Caddy, the tunnel), and **Authentik from its own
   backup**. A new Authentik gives everyone a new id, and then nobody can sign in to their own account.
3. Set-up steps 1 to 4 and 6 to 8, with the same commit and `.env` as before. Postgres gets its
   logins and empty databases from `db-logins.sql`. LiteLLM needs a new Hindsight key.
4. In Backrest, restore the newest `/srv/yeti-backups/<time>` folder to the same place, then
   `chown -R yeti-backup:yeti-backup /srv/yeti-backups`.
5. Make the vault folder, empty (`install -d -m 750 -o <YETI_UID> -g <YETI_GID> <vault>`).
6. `docker compose pull`, then `./restore.sh <folder>`, then `docker compose up -d`.

**Lost:** everything since last night's backup. **Repeats:** reminders delivered after it are
delivered once more (Q107). Core starts only once it can reach Vaultwarden.

## When something is wrong

Start with `docker compose ps -a` and `docker compose logs --tail 50 <service>`. After changing
`.env`: `docker compose up -d`.

### Core will not start

`docker compose logs yeti` ends with one of these:

| It says | Fix |
|---|---|
| `required variable X is missing a value` (from `docker compose` itself) | fill `X` in `.env` |
| `Missing required setting: X` | fill `X` in `.env` |
| `Missing required setting: YETI_OWNER_EMAIL (YETI has no owner yet)` | set it to your Authentik email |
| `Invalid setting: X` | `X` is in the wrong form; `.env.example` says what it is |
| `core must not run as root: YETI_UID is the vault owner's number` | `YETI_UID` is the vault owner's number, never 0 |
| `BW_SERVER must be https` | the vault's own https address |
| `YETI_BOX_CALLERS holds the proxy, the tunnel or a Tailscale address` | only the bot's address and the host's gateway belong there |
| `OIDC_ISSUER_URL must be an https address in production` | copy it from the provider page |
| `WEBAUTHN_RP_ID must be the house's own name in production` | `yeti.<domain>` |
| `WEBAUTHN_ORIGIN must be https on WEBAUTHN_RP_ID in production` | `https://yeti.<domain>` |
| `the database is N migration(s) behind: run yeti-migrate` | `docker compose logs yeti-migrate`; a wrong `YETI_MIGRATE_DB_PASSWORD` shows there |
| `there is no `litellm` credential, so no model can be asked` | add the `litellm` item; check `BW_*` |
| `LITELLM_BASE_URL: the gateway can't be asked` | is LiteLLM up and on `yeti-memory`? is the key right? |
| `LiteLLM does not list X` | map the role `X` in LiteLLM |

These only warn: `Voice is off` (no speech roles), `Vaultwarden unavailable` (cached credentials are
used), `Cached credential X unreadable` (`YETI_SECRET_KEY` changed).

### "The backup failed at: X"

`docker compose logs --tail 50 yeti-backup`, fix, then `docker compose exec yeti-backup python -m yeti.backup now`.

| Step | Usual cause |
|---|---|
| `database yeti`, `database hindsight` | Postgres down, or the `yeti_backup` password |
| `vault` | a file the group can't read: `chmod -R g+rX <vault>` |
| `timers` | Valkey down |
| `manifest` | the disk is full |
| `schedule` | no good backup for 26 hours: is `yeti-backup` running? |

### An owner screen says it is not there (404), or "Turn on Tailscale to open this"

Turn Tailscale on. If it stays: `docker compose logs yeti` shows the address before each request. It
should be your `100.x` one. A Docker address means Caddy is not seeing real addresses (its port
publishing); cloudflared's means you came through the tunnel; if every request shows Caddy's own,
`YETI_TRUSTED_PROXY` is wrong.

### The Discord bot is offline

`docker compose logs yeti-discord`. `Missing required setting` or `Invalid setting`: fix `.env`.
A login failure: reset the token in the Discord developer portal and put it in
`YETI_DISCORD_BOT_TOKEN`. `PrivilegedIntentsRequired`: turn on the intents there. It answers nobody:
check `DISCORD_GUILD_ID` and the channel lists, and that `YETI_BOX_CALLERS` holds `YETI_BOT_ADDRESS`.

### Hindsight is unhealthy

`docker compose logs yeti-hindsight`. Password errors: `YETI_HINDSIGHT_DB_PASSWORD` against step 3.
Model errors: its LiteLLM key (`yeti-private` only) and LiteLLM on `yeti-memory`. Killed for memory:
`docker stats` (its limit is 4 GB). Chat still works meanwhile; memory does not.

## Secrets

Keep every one in a password manager that survives the box (Q108). After changing one in `.env`:
`docker compose up -d`.

| Secret | What it is | Copy lives | Rotate |
|---|---|---|---|
| `YETI_SECRET_KEY` | encrypts the cached credentials and Google sign-ins; signs passkey challenges | password manager | yes, with the losses below |
| the four database passwords | `yeti`, `yeti_app`, `hindsight`, `yeti_backup` | `.env`, password manager | run `db-logins.sql` with new ones, update `.env` |
| `YETI_VALKEY_PASSWORD` | Valkey | `.env` | new value |
| `YETI_DISCORD_SERVICE_TOKEN` | the bot proving itself to core | `.env` | new value |
| `YETI_DISCORD_BOT_TOKEN` | the bot's Discord login | Discord developer portal | reset there |
| `HA_WEBHOOK_SECRET` | Home Assistant's webhook | `.env`, Home Assistant | change both |
| `HINDSIGHT_API_KEY` | core proving itself to Hindsight | `.env` | new value |
| `YETI_HINDSIGHT_LITELLM_KEY` | Hindsight's model key | LiteLLM | delete and make a new one (step 4) |
| `BW_CLIENTID`, `BW_CLIENTSECRET`, `BW_PASSWORD` | YETI's Vaultwarden account | password manager | in Vaultwarden |
| vault items | each service's credential | Vaultwarden | in the service, then the item; core re-reads within 6 hours |
| APNs `.p8` | iPhone pushes | password manager (Apple lets you download it once) | a new key at Apple |
| GHCR token | pulling images | root's Docker login | a new token, `docker login` again |
| Backrest repository password | the backups off the box | password manager | in Backrest |

**If `YETI_SECRET_KEY` is lost:** set a new one. Nothing in the database is destroyed. Cached
credentials are fetched again from Vaultwarden (which must be reachable), everyone who connected
Google Calendar connects it again, and an approval waiting at that moment is asked again.
