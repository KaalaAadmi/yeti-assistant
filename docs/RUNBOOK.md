# YETI runbook

For Arnav, at the box. Set up once, upgrade, roll back, restore, and what to do when something is
wrong. `docs/HOME-TESTS.md` is the test run that follows the first set-up.

**Every box command runs as root** (`sudo -i`), from `/opt/yeti/deploy`, so that one user holds the
checkout, `.env` and the GHCR login. `PG` is the name of the
shared Postgres container: set it once per shell with `PG=<its name>`.

**YETI is `https://yeti.arnavbhattacharya.com`**, for your own devices and the tunnel alike, and **Authentik's public
name is `auth.arnavbhattacharya.com`**. Neither is under `home.`: Cloudflare's free certificate covers only
first-level names.

## First-time setup

### 1. The code

    git clone https://github.com/KaalaAadmi/yeti-assistant /opt/yeti    # a read-only token
    cd /opt/yeti/deploy

Choose the commit of `main` to run: its `images` run on GitHub Actions is green in every job. Then
`git -C /opt/yeti checkout <that commit>`. The compose file and the scripts must be the same commit
as the images.

    cp .env.example .env && chmod 600 .env    # filled in as you go; step 8 finishes it

*Worked:* `git -C /opt/yeti log -1 --oneline` shows that commit.

### 2. HomeLab changes

In the homelab's own repo, do `deploy/HOMELAB-CHANGES.md` sections 1 to 3: the fixed addresses, the
`yeti-memory` network with Postgres and LiteLLM on it, `cap_drop: [NET_RAW]` on their neighbours, the
Caddy block and its `CLOUDFLARE_API_TOKEN`, the two tunnel hostnames (YETI's through Caddy,
Authentik's to `http://authentik-server:9000`), and the AdGuard rewrite and split-DNS entry for
YETI's name alone, for your own devices.

*Worked:* `docker network inspect yeti-memory --format '{{.Internal}} {{range .Containers}}{{.Name}} {{end}}'`
says `true` and names Postgres and LiteLLM; from a device on Tailscale, `nslookup yeti.arnavbhattacharya.com`
gives the box's `100.x` address.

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
`yeti-embed` are local: each may fall back only to another local model (such as `yeti-private` to
`yeti-private-local`), never to the cloud, and there is no `default_fallbacks`. Then make two virtual keys:
core's own, for every role, and Hindsight's. `<litellm address>` is where LiteLLM answers from the
box, and `LITELLM_MASTER_KEY` is in its own compose file.

    curl -s http://<litellm address>:4000/key/generate -H "Authorization: Bearer $LITELLM_MASTER_KEY" \
        -H 'Content-Type: application/json' -d '{"key_alias": "yeti"}'

    curl -s http://<litellm address>:4000/key/generate -H "Authorization: Bearer $LITELLM_MASTER_KEY" \
        -H 'Content-Type: application/json' -d '{"models": ["yeti-private"], "key_alias": "hindsight"}'

*Worked:* each answer has a `key`. The `yeti` one is the `litellm` item's password in Vaultwarden (step 6);
Hindsight's goes in `.env` as `YETI_HINDSIGHT_LITELLM_KEY`.

### 5. Authentik

Do HOME-TESTS step 1.4, putting the values straight into `.env`.

*Worked:* the provider page shows the issuer and the client id, and the two redirect addresses.

### 6. Vaultwarden items

YETI's collection holds the items in `docs/YETI – service access setup.md`. `litellm` is required: core
does not start without it. The Discord bot's token is not an item; it goes in `.env`.

Two things to make outside the box:

- **Google**, for Calendar: an OAuth client of type Web application, with the redirect
  `https://yeti.arnavbhattacharya.com/v1/connect/google/callback` (the same in `GOOGLE_REDIRECT_URI`), saved as the
  `google-oauth` item. The README, "Google Calendar", has the scopes.
- **Discord:** a new application "YETI". Bot, Reset Token, into `YETI_DISCORD_BOT_TOKEN`; turn on
  **Message Content Intent**. OAuth2, URL Generator: scopes `bot` and `applications.commands`,
  permissions View Channels, Read Message History, Send Messages, Send Messages in Threads, Create
  Public Threads, Embed Links, Attach Files and Add Reactions. Never Administrator, Manage Server, Manage
  Roles, Kick or Ban. Open the URL and add it to the house server. With Developer Mode on, copy the ids into `DISCORD_GUILD_ID`,
  `DISCORD_OWNER_ID`, `DISCORD_ALLOWED_CHANNEL_IDS` and `DISCORD_ALWAYS_ANSWER_CHANNEL_IDS`.

*Worked:* step 10 lists them.

### 7. The backup user and Backrest

    useradd --system --no-create-home yeti-backup
    install -d -m 700 -o yeti-backup -g yeti-backup /srv/yeti-backups
    chmod -R g+rX <vault folder>

In Backrest, add `/srv/yeti-backups` to a plan that runs after 02:30, skipping `.partial-*`. Keep its
repository password outside the box ("Secrets" below). Add the Vaultwarden and Authentik plans too
(HOMELAB-CHANGES, "Backups"). Print the sheet now ("Secrets" below) and keep it at home.

*Worked:* `ls -ld /srv/yeti-backups` shows `drwx------ yeti-backup yeti-backup`.

### 8. `.env`

Fill in the rest of `.env`; the file says what each line is. Secrets marked `openssl rand -hex 32` are new ones.
`YETI_IMAGE_TAG` is the commit from step 1. Put a copy of this `.env` in your password manager ("Secrets" below).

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
table and no error; `https://yeti.arnavbhattacharya.com` over Tailscale shows Sign in.

### 11. Home Assistant

In its `secrets.yaml`: `yeti_authorization: "Bearer <HA_WEBHOOK_SECRET>"` (the whole value, the word
`Bearer` included: `!secret` inside a longer string is sent as written). In `configuration.yaml`:

    rest_command:
      yeti_zone_event:
        url: "http://127.0.0.1:8000/v1/webhooks/ha"
        method: POST
        content_type: "application/json"
        headers:
          Authorization: !secret yeti_authorization
        payload: '{"person": "{{ person }}", "zone": "{{ zone }}", "event": "{{ event }}"}'
      yeti_phone_signal:
        url: "http://127.0.0.1:8000/v1/webhooks/ha/phone"
        method: POST
        content_type: "application/json"
        headers:
          Authorization: !secret yeti_authorization
        payload: '{"person": "{{ person }}", "signal": "{{ signal }}", "wifi_home": {{ wifi_home }} }'

Restart Home Assistant after editing its YAML. Add the `automation:` blocks from the README (under "Reminders, timers and lists" and "Mornings and
office days") that call them. Also make a zone named
`Dunnes`. `person` is the person's YETI name, or what "Call me" says in their Settings.

*Worked:* HOME-TESTS 1.7.

### 12. The tests

Run `docs/HOME-TESTS.md`, from 1.1. It has the first sign-in at 1.6.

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
       # save the changed .env to your password manager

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
to the backup you made before the upgrade: check out the old commit and put it in `YETI_IMAGE_TAG`,
but do not `up` yet; then "Put a backup back over a running box". Everything since that backup is lost.

## Put a backup back over a running box

`restore.sh` goes only into empty databases and an empty vault folder, so empty them first. Stop
whatever else writes the vault (sync, Obsidian).

    docker compose stop yeti yeti-worker yeti-discord yeti-hindsight yeti-backup
    docker exec $PG psql -U postgres -c "DROP DATABASE yeti WITH (FORCE)" -c "DROP DATABASE hindsight WITH (FORCE)"
    # run db-logins.sql again, with the passwords in .env (set-up step 3, both `docker cp` lines too)
    mv <vault> <vault>.before-restore        # keep it until you have checked the restore
    install -d -m 750 -o <YETI_UID> -g <YETI_GID> <vault>
    docker compose exec yeti-valkey sh -c 'REDISCLI_AUTH="$VALKEY_PASSWORD" valkey-cli flushall'
    ./restore.sh <backup folder>
    docker compose up -d

*Worked:* `restore.sh` prints `ok` for `yeti`, `hindsight` and `vault` and the timers; the app shows
your notes and reminders. Start the vault's sync again. Lost: everything since that backup. A reminder delivered after it is
delivered once more (Q107). If it stops half way it says so: drop both databases, run `db-logins.sql`,
empty the vault folder and run it again.

## Restore after losing the box

You need, from outside the box: your password manager (not the box's Vaultwarden) with `.env`, the APNs
`.p8` and the other "Secrets", the printed sheet, the Backrest repository (Google Drive or the USB SSD),
and for Google Drive the sign-in that opens it.

1. The homelab's base: Docker, Postgres with pgvector, LiteLLM, Caddy, the tunnel. Then **Backrest**:
   connect it to the existing repository with the password from the printed sheet. For Drive, sign in to
   that Google account again (its password is in your password manager).
2. **Vaultwarden first**: restore its plan's data, put the database copy in place as `db.sqlite3` (delete
   any `-wal` and `-shm` files beside it), and start it. Core gets its credentials from it, and
   YETI's own backup holds none.
3. **Authentik**: restore its plan (the database dump and its folders) and start it with its old `.env`,
   `AUTHENTIK_SECRET_KEY` included. A new, empty Authentik gives
   everyone a new id, and then nobody can sign in to their own account.
4. Set-up steps 1 to 4, and from step 7 only the `useradd` and `install` lines, with the same commit and
   your saved `.env`. In step 3 use the passwords already in `.env`, not new ones. LiteLLM needs new keys.
   Then check what a new box can change: `YETI_UID`, `YETI_GID`, `YETI_BACKUP_UID`, `YETI_BACKUP_GID`,
   the three fixed addresses and the `db` gateway in `YETI_BOX_CALLERS`. Put the `.p8` back at
   `YETI_APNS_KEY_FILE`, readable by `YETI_UID`. Put the new `yeti` key into the Vaultwarden `litellm`
   item and Hindsight's new one into `.env`.
5. In Backrest, restore the newest `/srv/yeti-backups/<time>` folder to the same place, then
   `chown -R yeti-backup:yeti-backup /srv/yeti-backups`.
6. Make the vault folder, empty (`install -d -m 750 -o <YETI_UID> -g <YETI_GID> <vault>`).
7. `docker login ghcr.io`, `./preflight.sh`, `docker compose pull`, then `./restore.sh <folder>`,
   then `docker compose up -d`.

**Lost:** everything since last night's backup. **Repeats:** reminders delivered after it are
delivered once more (Q107). Core starts only once it can reach Vaultwarden.

## When something is wrong

Start with `docker compose ps -a` and `docker compose logs --tail 50 <service>`. After changing
`.env`: `docker compose up -d`.

### Core will not start

If `docker compose ps -a` shows `yeti-migrate` exited with anything but 0, core was never started:
read `docker compose logs yeti-migrate` (usually `YETI_MIGRATE_DB_PASSWORD`). Otherwise
`docker compose logs yeti` ends with one of these:

| It says | Fix |
|---|---|
| `required variable X is missing a value` (from `docker compose` itself) | fill `X` in `.env` |
| `Missing required setting: X` | fill `X` in `.env` |
| `MissingSetting: YETI_OWNER_EMAIL (YETI has no owner yet)` | set it to your Authentik email |
| `Invalid setting: X` | `X` is in the wrong form; `.env.example` says what it is |
| `core must not run as root: YETI_UID is the vault owner's number` | `YETI_UID` is the vault owner's number, never 0 |
| `YETI_BOX_CALLERS holds the proxy, the tunnel or a Tailscale address` | only the bot's address and the host's gateway belong there |
| `OIDC_ISSUER_URL must be an https address in production` | `https://auth.arnavbhattacharya.com/application/o/yeti/` |
| `WEBAUTHN_RP_ID must be the house's own name in production` | `yeti.arnavbhattacharya.com` |
| `WEBAUTHN_ORIGIN must be https on WEBAUTHN_RP_ID in production` | `https://yeti.arnavbhattacharya.com` |
| `the database is N migration(s) behind: run yeti-migrate` | `docker compose up -d`, so `yeti-migrate` runs |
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

Turn Tailscale on. If it stays, work down this list (core's log shows Caddy's address for every
request that came through Caddy, so it cannot tell you who called):

1. `nslookup yeti.arnavbhattacharya.com` on that device must give the box's `100.x` address. A public address means
   you came through the tunnel: fix the AdGuard rewrite (HOMELAB-CHANGES section 3).
2. `YETI_TRUSTED_PROXY` must be Caddy's address on `homelab` (`./preflight.sh` checks it).
3. Caddy must see real addresses: if its published ports hand it a Docker address for every visitor,
   every owner request is refused. Fix how Caddy's ports are published, not YETI.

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

**Every secret below lives in a password manager that doesn't run on the box** (Q108), such as Apple
Passwords on your iPhone and Mac. The box's own Vaultwarden doesn't count, and neither does anything that
needs the box to open. **A printed sheet, kept at home,** holds the few that unlock the rest: the Backrest
repository password and the password manager's recovery (for Apple Passwords, your Apple Account's). After
changing one in `.env`: `docker compose up -d`, and update the password manager.

| Secret | What it is | Copy lives (besides the password manager) | Rotate |
|---|---|---|---|
| `YETI_SECRET_KEY` | encrypts the cached credentials and Google sign-ins; signs passkey challenges | `.env` | yes, with the losses below |
| the four database passwords | `yeti`, `yeti_app`, `hindsight`, `yeti_backup` | `.env` | run `db-logins.sql` with new ones, update `.env` |
| `YETI_VALKEY_PASSWORD` | Valkey | `.env` | new value |
| `YETI_DISCORD_SERVICE_TOKEN` | the bot proving itself to core | `.env` | new value |
| `YETI_DISCORD_BOT_TOKEN` | the bot's Discord login | `.env` | reset in the Discord developer portal |
| `CLOUDFLARE_API_TOKEN` | Caddy's certificate for YETI's name | Caddy's environment on the box, never a repo | a new token at Cloudflare, then restart Caddy |
| `HA_WEBHOOK_SECRET` | Home Assistant's webhook | `.env`, Home Assistant | change both |
| `HINDSIGHT_API_KEY` | core proving itself to Hindsight | `.env` | new value |
| `YETI_HINDSIGHT_LITELLM_KEY` | Hindsight's model key | `.env` | delete it in LiteLLM and make a new one (step 4) |
| `BW_CLIENTID`, `BW_CLIENTSECRET`, `BW_PASSWORD` | YETI's Vaultwarden account | `.env` | in Vaultwarden |
| vault items | each service's credential | Vaultwarden (backed up through Backrest) | in the service, then the item; core re-reads within 6 hours |
| APNs `.p8` | iPhone pushes | the box (Apple lets you download it once) | a new key at Apple |
| GHCR token | pulling images | root's Docker login | a new token, `docker login` again |
| Backrest repository password | the backups off the box | Backrest, the printed sheet | in Backrest |
| the Google sign-in Backrest's Drive repository uses | reaching the backups | Backrest | at Google, then in Backrest |
| Authentik's `.env` (`AUTHENTIK_SECRET_KEY`) | Authentik's own secrets | the homelab's repo or box | as Authentik's docs say |

**If `YETI_SECRET_KEY` is lost:** set a new one. Nothing in the database is destroyed. Cached
credentials are fetched again from Vaultwarden (which must be reachable), everyone who connected
Google Calendar connects it again, and an approval waiting at that moment is asked again.
