# What has to change in the homelab's own repo

For Arnav. YETI's repo never edits the homelab's compose files; these are the changes to make there
before `deploy/compose.yaml` can run. `<domain>` is the house's domain.

## 1. Fixed addresses on the `homelab` network

YETI trusts three containers by address, so each needs one that Docker will never hand to another.

1. `homelab` must be a network with a configured subnet: Docker refuses a fixed address otherwise.
   Check with `docker network inspect homelab --format '{{json .IPAM.Config}}'`.
2. Keep the fixed addresses outside the range Docker hands out. For example, with subnet
   `172.20.0.0/24`, create it with `--ip-range 172.20.0.128/25` and pick fixed ones below `.128`.
   Changing a network means taking its containers down and recreating it; if it already has a subnet
   and no range, pick high fixed addresses nothing has yet, and check again after a reboot.
3. Give these a fixed `ipv4_address` on `homelab`:

| Container | Why | Goes into YETI's `.env` as |
|---|---|---|
| `caddy` | the only source of `X-Forwarded-For` core believes | `YETI_TRUSTED_PROXY` |
| `cloudflared` | tells tunnel visitors from everyone else | `YETI_TUNNEL_ADDRESS`, and Caddy's own environment |

The Discord bot's address (`YETI_BOT_ADDRESS`) is set by YETI's compose file; choose one in the same
fixed part.

## 2. Caddy

1. Copy the block in `deploy/caddy/yeti.caddy` into the Caddyfile (or `import` it).
2. Give the Caddy container `YETI_DOMAIN=<domain>` and `YETI_TUNNEL_ADDRESS=<cloudflared's address>`.
   If that address is wrong, tunnel visitors are served the web app's other pages (core still refuses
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

**Give every other container on `homelab` and on `db` `cap_drop: [NET_RAW]`.** The reason: core
trusts some callers by their address alone (Caddy, the bot, and `db`'s gateway, which is what callers
on the host arrive as). A container with `NET_RAW` can pose as one of those addresses.

## 3. Cloudflare Tunnel

Add a public hostname `yeti.<domain>` whose service is **Caddy, never core**: `https://caddy:443`,
with *Origin Server Name* (`originServerName`) `yeti.<domain>`. A rule that points at `yeti:8000` or
`yeti-box:8000` would skip Caddy and count as neither Tailscale nor the tunnel.

## 4. Postgres

1. The shared Postgres must have the `pgvector` extension available:
   `SELECT 1 FROM pg_available_extensions WHERE name = 'vector';`. If it returns nothing, use a
   `pgvector/pgvector` image of the same major version.
2. YETI's database has two logins (`deploy/db-logins.sql`): `yeti` owns it and runs migrations,
   `yeti_app` reads and writes rows and can't change the schema. Run once, as the superuser:

       psql -d yeti -v owner_password=... -v app_password=... -f db-logins.sql

   It changes the `yeti` login's password to the one you give.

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
