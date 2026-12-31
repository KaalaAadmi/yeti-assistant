# What has to change in the homelab's own repo

For Arnav. YETI's repo never edits the homelab's compose files; these are the changes to make there
before `deploy/compose.yaml` can run.

**YETI is `https://yeti.arnavbhattacharya.com`**, for your own devices and the tunnel alike, and **Authentik's public
name is `auth.arnavbhattacharya.com`**. Neither is under `home.`: Cloudflare's free certificate covers only
first-level names.

## 1. Fixed addresses on the `homelab` network

YETI trusts three containers by address, so each needs one that Docker will never hand to another.

1. `homelab` must be a network with a configured subnet: Docker refuses a fixed address otherwise.
   Check with `docker network inspect homelab --format '{{json .IPAM.Config}}'`.
2. Keep the fixed addresses outside the range Docker hands out. For example, with subnet
   `172.20.0.0/24`, create it with `--ip-range 172.20.0.128/25` and pick fixed ones below `.128`.
   Changing a network means taking its containers down and recreating it; if it already has a subnet
   and no range, pick high fixed addresses nothing has yet, and check again after a reboot.
3. Give these a fixed `ipv4_address` on `homelab`:

| Container | Address | Why | Goes into YETI's `.env` as |
|---|---|---|---|
| `caddy` | `172.20.0.2` | the only source of `X-Forwarded-For` core believes | `YETI_TRUSTED_PROXY` |
| `cloudflared` | `172.20.0.3` | tells tunnel visitors from everyone else | `YETI_TUNNEL_ADDRESS`, and Caddy's own environment |

The Discord bot's address is `172.20.0.4` (`YETI_BOT_ADDRESS`), which YETI's compose file sets.

## 2. Caddy

1. Copy the block in `deploy/caddy/yeti.caddy` into the Caddyfile (or `import` it).
2. Give the Caddy container `YETI_DOMAIN=arnavbhattacharya.com`, `YETI_TUNNEL_ADDRESS=172.20.0.3` and
   `CLOUDFLARE_API_TOKEN` (Zone Read and DNS Edit on that zone only; keep it out of git). Its build needs
   the `caddy-dns/cloudflare` module: `docker exec caddy caddy list-modules` lists
   `dns.providers.cloudflare`.
   If the tunnel address is wrong, tunnel visitors are served the web app's other pages (core still refuses
   them the data). HOME-TESTS checks it.
3. No `trusted_proxies` for this site or globally, and no `header_up X-Forwarded-For`.
4. No access log for this site: a log would keep the sign-in code and the live-stream ticket from
   the query string. If the Caddyfile turns access logs on for every site, filter the query out or
   turn them off for this one.
5. Error logs keep the query string even with no access log: a sign-in that reaches Caddy while
   the web app is restarting would log its code. Add to the Caddyfile's global options (tried against
   the pinned image):

       log default {
           format filter {
               request>uri query {
                   delete code
                   delete state
                   delete ticket
               }
           }
       }

6. Caddy must be on `homelab`; it reaches core as `yeti-box:8000` and the web app as `yeti-web:3000`.

Caddy talks to core and the web app in plain HTTP on `homelab`.

**Core needs Caddy's aliases** (`homelab-new`, `docker/caddy/compose.yaml`: every `<app>.home.<domain>` name
as an alias on `homelab`). Core reaches the vault at `https://vault.home.<domain>` through them; YETI's
compose file no longer maps that name to the host, where ufw drops the call. Deploy the aliases first
(`docker compose up -d` in `docker/caddy`), then this compose file. `YETI_VAULT_HOST` is no longer read:
delete its line from `.env`.

**Hindsight's network.** Make it once, with no way out, and put Postgres and LiteLLM on it too (in
their own compose files, as an external network, beside the ones they have):

    docker network create --internal yeti-memory

On it, Postgres must answer to `postgres` and LiteLLM to `litellm` (the host part of
`LITELLM_BASE_URL`, which Hindsight uses as well). Check after a restart:
`docker network inspect yeti-memory --format '{{.Internal}} {{range .Containers}}{{.Name}} {{end}}'`
says `true`, and lists Postgres, LiteLLM, core, the worker, Hindsight and the backup job.

**Give every other container on `homelab`, `db` and `yeti-memory` `cap_drop: [NET_RAW]`.** The reason: core
trusts some callers by their address alone (Caddy, the bot, and `db`'s gateway, which is what callers
on the host arrive as). A container with `NET_RAW` can pose as one of those addresses.

## 3. Cloudflare Tunnel

Add two public hostnames:

1. `yeti.arnavbhattacharya.com`, whose service is **Caddy, never core**: `https://caddy:443`, with *Origin Server Name*
   (`originServerName`) `yeti.arnavbhattacharya.com`. A rule that points at `yeti:8000` or `yeti-box:8000` would skip Caddy
   and count as neither Tailscale nor the tunnel.
2. `auth.arnavbhattacharya.com`, whose service is `http://authentik-server:9000`. This puts Authentik's sign-in and admin
   pages on the internet: give your Authentik account a second factor.

**The tailnet's answer for the same name.** In AdGuard, add a DNS rewrite: `yeti.arnavbhattacharya.com` to the
box's Tailscale address, and set AdGuard as the tailnet's DNS for that name (Tailscale admin, DNS).
Public DNS keeps pointing at the tunnel (Q80). The rewrite and the
split-DNS entry are for `yeti.arnavbhattacharya.com` alone: `auth.arnavbhattacharya.com` stays on the tunnel. Without the rewrite, your own devices
come through the tunnel: only the join pages load, no first owner can be made and your screens answer 404. Caddy
gets the certificate for the name itself, through Cloudflare's DNS (section 2).

Check, from a device on Tailscale: `nslookup yeti.arnavbhattacharya.com` gives the box's `100.x` address. And from a
device on the home Wi-Fi with Tailscale off: it must **not**. A `100.x` address there means AdGuard is
also the house's DNS and the rewrite cuts those devices off. Then delete the rewrite and add this under
Filters, Custom filtering rules, which answers tailnet clients only:

    |yeti.arnavbhattacharya.com^$client=100.64.0.0/10,dnsrewrite=NOERROR;A;<box's 100.x address>

Run both checks again. It works only if AdGuard sees the clients' own `100.x` addresses (its query log
shows them), not a Docker address.

## 4. Postgres

1. The shared Postgres must have the `pgvector` extension available:
   `SELECT 1 FROM pg_available_extensions WHERE name = 'vector';`. If it returns nothing, use a
   `pgvector/pgvector` image of the same major version.
2. YETI has four logins (`deploy/db-logins.sql`, with `db-database.sql` beside it): `yeti` owns the
   `yeti` database and runs migrations, `yeti_app` reads and writes its rows, `hindsight` owns the
   `hindsight` database, and `yeti_backup` can only read those two. Run once, as the superuser, with
   passwords of letters and digits (`openssl rand -hex 24`):

       psql -d postgres -v owner_password=... -v app_password=... \
            -v hindsight_password=... -v backup_password=... -f db-logins.sql

   It changes the `yeti` login's password to the one you give. The same values go into `.env`
   (`YETI_MIGRATE_DB_PASSWORD`, `YETI_DATABASE_URL`, `YETI_HINDSIGHT_DB_PASSWORD`,
   `YETI_BACKUP_DB_PASSWORD`).
3. The backup job's `pg_dump` is version 17: the server must be 17 or older
   (`SHOW server_version;`).

## LiteLLM: Hindsight's own key

Create a virtual key limited to the model `yeti-private` and no other, and put it in `.env` as
`YETI_HINDSIGHT_LITELLM_KEY` (virtual keys need LiteLLM to have its database). `yeti-private` must
have no cloud fallback. Hindsight runs its own search models inside its container, so
`yeti-private` is the only model it calls (Q106).

## Backups

1. A user of its own for the job, and its folder:

       sudo useradd --system --no-create-home yeti-backup
       sudo install -d -m 700 -o yeti-backup -g yeti-backup /srv/yeti-backups

   `.env`: `YETI_BACKUP_DIR` is that folder, `YETI_BACKUP_UID` and `YETI_BACKUP_GID` are
   `id -u yeti-backup` and `id -g yeti-backup`.
2. The job reads the vault by group (`YETI_GID`): the vault's folders and files must be readable by
   that group (`chmod -R g+rX <vault>`), or the backup fails at the step `vault`.
3. **The dumps are private data**, in the clear: notes, messages, memories. They must reach Google
   Drive or the USB SSD only through Backrest's encryption, never by a plain copy or sync.
4. Backrest: add `/srv/yeti-backups` to a plan that runs after 02:30, and skip `.partial-*`. Backrest
   must be able to read the folder (it runs as root in most installs). Keep its repository password
   in a password manager that doesn't run on the box, and on the printed sheet (the runbook's
   "Secrets"). The job itself keeps the last 7 nights.
5. Two more Backrest plans, encrypted like the first, because YETI's backup holds neither and a lost box
   can't be restored without them:
   - **Vaultwarden**: its data folder (check where yours keeps it). Its database is live: back up a dump
     or `sqlite3 .backup` copy made just before the plan runs, not only the file in use.
   - **Authentik**: a dump of its Postgres database (make it before the plan runs) and its media and
     certificate folders (check where yours keeps them). Never the live database files.
6. Not in any of these, so keep them in the password manager: `.env`, the APNs `.p8`, Authentik's own
   `.env`, and the sign-in for Backrest's Google Drive.

## 5. Prometheus (later)

**Nothing to do in milestone 13.** Core's `/metrics` is not built (it is named by the spec and
listed, shut). Don't add Prometheus to `YETI_BOX_CALLERS` yet. When it is built, Prometheus gets a
fixed address on `homelab`, joins `YETI_BOX_CALLERS`, and the job is:

    - job_name: yeti          # later
      static_configs:
        - targets: ["yeti-box:8000"]

## 6. Home Assistant

Its `rest_command` calls core directly: `http://127.0.0.1:8000/v1/webhooks/ha` if Home Assistant
uses the host's network. The port is published on `127.0.0.1` only. The address core sees for that
call is not `127.0.0.1` but a Docker gateway (measured: the gateway of core's `db` network); it has
to be in `YETI_BOX_CALLERS`. HOME-TESTS says how to read it.

## 7. Pulling the images

The images are private on GHCR. On the box, log in once with a token that can only read packages:

    echo "$TOKEN" | docker login ghcr.io -u <github user> --password-stdin

(A classic token with `read:packages` only.) Nothing in GitHub holds a key to the house.
