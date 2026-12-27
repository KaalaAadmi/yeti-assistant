# YETI – service access setup

26 Nov 2026 · @Arnav

## How YETI's access works

YETI never reads anyone's Vaultwarden vault, including your Homelab folder. Instead, every app gives YETI its own credential, which you or the person concerned can revoke alone.

- **Service credentials** are for things YETI does on the house's behalf: Home Assistant, Kan, Mealie, n8n, monitoring. You make these once, as a `yeti` user or a token, and keep them in a **YETI collection** in Vaultwarden that only the `yeti` Vaultwarden account can read (next section).
- **Per-person links** are for things YETI does *as* someone: marking their habit, logging their workout, saving their document. Each person makes their own token or app password and links it in their YETI app. YETI stores it encrypted in its own database (`connector_accounts`) and uses it only when that person asks.
- **Nobody's link is used for someone else.** "Mark Priya's habit" fails unless Priya asks herself; you can't mark it for her either.

| Kind | Who makes it | Where it lives | Example |
| --- | --- | --- | --- |
| Service credential | Arnav, once | Vaultwarden YETI collection, read by YETI at start | Kan API key of the `yeti` user |
| Per-person link | Each person, in their YETI app | YETI's `connector_accounts`, encrypted | Priya's Neohabit login |
| Internal only | Nobody | Scrutiny and Prometheus: an item each, with the password none (YETI looks every connector up by item name). SearXNG: nothing to store, its address is in .env | Scrutiny, Prometheus, SearXNG |

**In development** YETI reads the same `YETI` collection, but every connector is fake until you list it in `CONNECTORS_LIVE` in YETI's `.env`; live ones are read-only in development, except Home Assistant (only the devices you exposed) and email (always sent to you). So make each service credential when you want that connector live; household members link theirs once the apps ship.

## 1. Vaultwarden: a YETI collection, not your vault

YETI gets a Vaultwarden account of its own that can read one shared collection and nothing else. Your Homelab folder stays yours: folders can't be shared at all, only collections inside an organisation can.

1. **Pick an email for YETI.** It's only a unique login name: Vaultwarden has no mail set up and the apps here don't verify addresses, so it never has to receive anything. Best is an address on your own domain, such as `yeti@arnavbhattacharya.com`, forwarded to your inbox by Cloudflare Email Routing in case an app ever does send a reset link; a Gmail plus-address (`you+yeti@gmail.com`) also works. A new Gmail account isn't needed, and Nextcloud can't provide one: its Mail app only reads mailboxes you already have.
2. **Create the organisation.** In your vault at `https://vault.home.arnavbhattacharya.com`, Vaults page: in the **Filters** box on the left, under **All vaults**, click **+ New organisation**. Name `Homelab`, billing email your own (nothing is billed or sent), plan **Free** if it asks, then **Submit**.
3. **Create the collection.** Open the organisation's admin pages: the grid icon at the top right (next to **+ Add**) → **Admin Console**, or click `Homelab` in the Filters box. Then **Collections → + New collection**, name it `YETI`, **Save**. (A new organisation may already have a `Default collection`; leave it empty.)
4. **Invite YETI.** Admin Console → **Members → Invite member**: YETI's email, role **User**, and under **Collections** add `YETI` with permission **Can view**, nothing else. Vaultwarden has no mail set up, so no email goes out; the invite waits for the account in the next step.
5. **Register the account.** In a private window, open the vault page and **Create account** with YETI's email and a long random master password. Save that password in your own password manager, one that doesn’t run on the box (Apple Passwords works). Not in this Vaultwarden: losing the box would lose it too (Q108).
6. **Confirm it.** Back in **Homelab → Members**, confirm the new member.
7. **Get its API key.** Logged in as YETI: **Settings → Security → Keys → View API key**. Note the `client_id` and `client_secret`.
8. **Give YETI these four settings** in its `.env`:
   - `BW_SERVER=https://vault.home.arnavbhattacharya.com` everywhere it's real: on your Mac over Tailscale, and on the box too, where YETI's compose file adds `extra_hosts: vault.home.arnavbhattacharya.com:host-gateway` so the name reaches Caddy on the box itself. Never a plain `http://` address: the Bitwarden CLI refuses them
   - `BW_CLIENTID` and `BW_CLIENTSECRET`: from step 7
   - `BW_PASSWORD`: YETI's master password from step 5

**How YETI uses it:** at start-up it reads the `YETI` collection with the Bitwarden CLI, which works with Vaultwarden, and keeps an encrypted copy in its database. If Vaultwarden is down, YETI starts from that copy.

**What goes in the collection:** one item per service credential in section 2, added from your own account with **+ Add → Login**. **Item name**: the name in section 2's table, exactly (`kan`, `mealie`, `home-assistant`); YETI looks items up by that name. **Username**: the app's `yeti` user, or empty for apps that only take a key. **Password**: the token, API key or app password. **Website (URI)**: the address from "Addresses YETI uses" (end of section 2). Under **Ownership**, pick the `Homelab` organisation and tick the `YETI` collection: an item left in your own vault is invisible to YETI. These are **new** credentials made for YETI. Never move or copy your own Homelab passwords there.

## 2. Service credentials (you, once)

Make each one when its connector is built, and save it as a Login item in the `YETI` collection under the item name shown. Where an app has users, YETI gets its own non-admin `yeti` user, so everything it does shows under its name.

| App | What to create | Where | Item name |
| --- | --- | --- | --- |
| Home Assistant | A non-admin `yeti` user and a long-lived token | 1. In **your** admin account: Settings → People → Users → Add user `yeti`, Administrator off. 2) In a private window, log in as `yeti` → Profile → Security → Long-lived access tokens → Create. 3) Back in **your** account: Settings → Voice assistants → **Expose** tab, tick only what YETI may control (a house-wide setting; `yeti` can't see Settings). 4) Settings → System → AI → Model Context Protocol card: **Enable** if shown, then copy the **Device control** URL (`/api/mcp/assist`). It's the one URL a non-admin can use, and it sees only exposed entities. YETI controls the house only through it: the same token on Home Assistant's plain API could reach every entity, so YETI's code never calls that. | `home-assistant` |
| Kan | A `yeti` account in your workspace and its API key | Sign up `yeti` with YETI's email. From your account, invite it to your workspace as a member. Log in as `yeti` → Settings → API keys → Create | `kan` |
| Mealie | A `yeti` user in your household and an API token | Admin → Users → Create, not admin, your household. Log in as `yeti` → Profile → API Tokens → Generate | `mealie` |
| Jellyfin | A non-admin `yeti` user | Dashboard → Users → Add, all libraries, no admin, no deleting. YETI signs in as this user: Jellyfin's own API keys work as admin, so don't use them | `jellyfin` |
| Music Assistant | A `yeti` user and token, if your version has logins | Settings → Users. If there are no users in your version, it needs nothing: it's reachable only inside the homelab | `music-assistant` |
| Miniflux | An API key | Settings → API Keys → Create, description `yeti` | `miniflux` |
| n8n | An API key, and a `yeti` tag on workflows YETI may run | Settings → n8n API → Create an API key. Tag each allowed workflow `yeti`; YETI asks your approval for anything untagged | `n8n` |
| Uptime Kuma | An API key | Settings → API Keys → Add. YETI reads the `/metrics` page with it | `uptime-kuma` |
| Speedtest Tracker | An API token with read-only abilities | Your user menu → API Tokens → Create | `speedtest-tracker` |
| Firefly III | A personal access token, for the GET-only proxy, not YETI | Options → Profile → OAuth → Personal access tokens → Create | `firefly-proxy` |
| Sherpa | Nothing new | `SHERPA_API_TOKEN` from `docker/sherpa/.env` | `sherpa` |
| Scrutiny | Nothing new: it has no login | Password none, URI http://scrutiny:8080 | `scrutiny` |
| Prometheus | Nothing new: it has no login | Password none, URI http://prometheus:9090 | `prometheus` |
| LiteLLM | A `yeti` virtual key, separate from `yeti-dev` | The same `key/generate` command as the dev key, with `key_alias` `yeti` | `litellm` |
| Discord | The YETI bot's token | Not an item: from the Discord developer portal into YETI\_DISCORD\_BOT\_TOKEN in the box’s deploy/.env (docs/RUNBOOK.md, step 6) | none (delete any `discord` item) |
| Email (Yahoo) | YETI's own Yahoo mailbox and an app password for it | Create the mailbox, then Yahoo Account Security → Generate app password, name it YETI. Username = the Yahoo address, password = the app password, URI smtps://smtp.mail.yahoo.com:465. YETI only emails people linked to it, after approval | `email` |
| Authentik | An OpenID Connect app for the YETI apps | Applications → Create with provider, type OAuth2/OpenID, public client | `authentik-oidc` |
| Google | An OAuth client for Calendar and Contacts | Google Cloud console, consent screen set to In production | `google-oauth` |
| TFI | Your Primary key | developer.nationaltransport.ie | `tfi` |
| GitHub | A fine-grained token for coding jobs | Later, with the coding sandbox on the AI box | `github` |

**Nothing to create, just reach:** the Obsidian vault (YETI's container gets read access to `~/vault` and write access to `~/vault/YETI`, the same way as the bridge), ops (YETI joins the `ops` network; restarts stay limited to the allowlist), and the internal-only services: Scrutiny, Prometheus and SearXNG. Scrutiny and Prometheus no longer have a port on the box (they sit behind the Authentik login), so only YETI running on the box reaches them, over the `homelab` network. YETI's dev copy on your Mac uses fake data for those two. SearXNG keeps port 8089 so the dev copy can search. Scrutiny and Prometheus still need an item each in the collection (section 2’s table, password none), because YETI looks every connector up by its item name.

**Once YETI runs:** point the Uptime Kuma, Diun, Scrutiny, container checker (`container-check.sh`) and Grafana alerts at its webhook as well as Discord, so it can explain them in `#homelab`.

### Addresses YETI uses

Put these in each item's URL field. Never use the `https://….home.arnavbhattacharya.com` names: apps behind the Authentik login answer YETI with a login page, and these addresses skip Caddy altogether. On the box, YETI's container joins the `homelab` and `db` networks and gets `extra_hosts: host.docker.internal:host-gateway`, the same as Caddy.

| Service | YETI on the box | Dev copy on your Mac |
| --- | --- | --- |
| YETI's own database | `postgres:5432` (`db` network) | your Mac's Postgres (`yeti_dev`) |
| Home Assistant | `http://host.docker.internal:8123` | `http://homelab:8123` |
| Music Assistant | `http://host.docker.internal:8095` | `http://homelab:8095` |
| Kan | `http://host.docker.internal:3005` | `http://homelab:3005` |
| Mealie | `http://mealie:9000` | `http://homelab:9925` |
| Jellyfin | `http://host.docker.internal:8096` | `http://homelab:8096` |
| Miniflux | `http://miniflux:8080` | `http://homelab:8085` |
| n8n | `http://n8n:5678` | `http://homelab:5678` |
| Uptime Kuma | `http://uptime-kuma:3001` | `http://homelab:3001` |
| Speedtest Tracker | `http://host.docker.internal:8070` | `http://homelab:8070` |
| Sherpa | `http://host.docker.internal:8320` | `http://homelab:8320` |
| LiteLLM | `http://litellm:4000` | `http://homelab:4000` |
| Vaultwarden | `https://vault.home.arnavbhattacharya.com`, via `extra_hosts: vault.home.arnavbhattacharya.com:host-gateway` | `https://vault.home.arnavbhattacharya.com` |
| Neohabit | `http://host.docker.internal:8284` | `http://homelab:8284` |
| openGym | `http://host.docker.internal:8283` | `http://homelab:8283` |
| Nextcloud | `http://nextcloud` | `http://homelab:9875` |
| Paperless-ngx | `http://paperless:8000` | `http://homelab:8010` |
| Kavita | `http://host.docker.internal:5001` | `http://homelab:5001` |
| Audiobookshelf | `http://host.docker.internal:13378` | `http://homelab:13378` |
| Immich | `http://host.docker.internal:2283` | `http://homelab:2283` |
| Scrutiny | `http://scrutiny:8080` | not reachable: fake data |
| Prometheus | `http://prometheus:9090` | not reachable: fake data |
| SearXNG | `http://searxng:8080` | `http://homelab:8089` |

If an app refuses one of these with "untrusted domain" or "400 Bad Request", add that host name to its allowed list: Nextcloud's `trusted_domains` (`docker exec -u www-data nextcloud php occ config:system:set trusted_domains 5 --value=nextcloud`, and `6` for `homelab`), Paperless's `PAPERLESS_ALLOWED_HOSTS`.

## 3. Per-person links (each person, in their YETI app)

Everyone who wants YETI to act for them in an app does this once for that app, you included. They paste the result into their YETI app under **Services → My accounts**, and YETI only ever uses it when that same person asks.

| App | What each person makes | Where | What YETI can then do for them |
| --- | --- | --- | --- |
| Neohabit | Their Neohabit username and password | Typed into their YETI app. Neohabit has no API tokens, so YETI signs in the way the web app does | Mark a habit done or undone on any day, add a note, answer "what's my streak?"; never delete a habit |
| openGym | A one-time pairing code | openGym → Settings → Pair the mobile app, then type the code into YETI within 5 minutes. The token lasts 90 days; YETI reminds them a week before | Log sets, workouts and body weight, read today's workout and PRs; never delete. Health data: local models only |
| Nextcloud | An app password named `YETI` | Personal settings → Security → Devices & sessions → app name `YETI` → Create new app password | Save documents YETI writes into `YETI/` in their Nextcloud, read files they point it to; sharing needs their approval |
| Paperless-ngx | An API token | User menu → My Profile → API Auth Token → generate | Search, read, file and tag their own documents; never delete |
| Kavita | An auth key named `yeti` | Settings → Auth Keys / OPDS → + New | Search comics and manga, reading progress, what's new |
| Audiobookshelf | An API key | Settings → Users → their user → API token (newer versions: Settings → API Keys) | Search the library, listening progress, what's next |
| Immich | An API key with limited permissions | Account Settings → API Keys → New API Key; tick only asset read and download, tags and album read | Find and tag their photos; never delete |
| Google Calendar and Contacts | A Google sign-in | The "Connect Google" button in their YETI app | Read and change their calendar events, birthdays |

**Yours only:** Firefly (through the proxy), Fitbit through your Google Health MCP, and Miniflux. Household members don't link these.

**Kan needs no per-person link:** YETI works there as its own `yeti` user. To let it move cards on a board of yours, add `yeti` to that board.

**Private answers come by DM:** each person turns on Base Camp → Privacy Settings → **Allow direct messages from server members**. YETI only ever sends health, money and private-note answers by DM, and without this setting Discord refuses the DM. Everything said in `#yeti` is visible to the whole house.

## 4. Never connected

These stay out of YETI's reach on purpose, because one mistake or one injected instruction there could take over the homelab or expose every secret.

| Service | Why not |
| --- | --- |
| Your own Vaultwarden vault and Homelab folder | Holds every password you have; YETI gets only the `YETI` collection |
| Portainer, the Docker socket | Full control of every container. YETI's restarts go through the ops proxy's allowlist instead |
| Authentik admin | Could create accounts or change who gets in. YETI only checks sign-ins |
| Cloudflare | Could open the homelab to the internet |
| Deluge, Prowlarr and the \*arr apps directly | Torrent control; media goes through Sherpa, which can't delete |
| AdGuard Home | Its API needs the admin login, with no read-only option |
| Postgres as superuser, Caddy, cloudflared, code-server, Glance | YETI only needs its own database; the rest have nothing it needs |

## 5. Checking, rotating and revoking

- **Check each one** in YETI's Services screen: it tests every credential and shows connected, failed or expiring. Until that screen exists, the coding agent's start-up table shows the same.
- **Rotate a service credential:** make a new token in the app, replace it in the `YETI` collection, and restart YETI. Then delete the old token in the app.
- **Revoke at once:** delete the token or app password in the app itself. That cuts YETI off from that one app, and nothing else changes.
- **Someone moves out:** removing them on YETI's People screen deletes their links. Also delete the `YETI` app password or token in each of their apps, or delete their accounts.
- **Expiring links:** openGym tokens last 90 days; YETI reminds the person a week before. The others last until revoked.

* [ ] Vaultwarden: organisation, `YETI` collection and `yeti` account
* [ ] Service credentials, as each connector is built
* [ ] Your own per-person links once the YETI app has its Services screen
* [ ] Household members link theirs after the Android and iOS apps ship
