# Connectors and API

## Connectors

Each outside system gets its own, narrowest credential, stored in YETI's `.env` or encrypted in `connector_accounts`.

Where YETI acts for the house it has its own credential, usually a non-admin `yeti` user, kept in a `YETI` collection in Vaultwarden that only a `yeti` Vaultwarden account can read. Where it acts *as* a person (their habits, workouts, documents) it uses that person's own token or app password, which they link in their YETI app; it is used only when that person asks. YETI never reads anyone's own vault. Setup steps: the YETI – service access setup doc.

| System | How YETI connects | Credential | YETI may | Data class |
| --- | --- | --- | --- | --- |
| Home Assistant | WebSocket API for events and service calls; HA's built-in MCP server | Long-lived token of a non-admin `yeti` HA user | Control and read only the entities exposed to Assist, through Home Assistant's Model Context Protocol **Device control** URL (`/api/mcp/assist`) with the non-admin `yeti` user's token. Never the plain REST/WebSocket API: Home Assistant has no per-user entity limits, so the same token there could reach every entity Measured on Home Assistant 2026.12: the tools carry prefixes (`intent__HassTurnOn`, `homeassistant__…`), `GetLiveContext` names areas but gives no ids, and `HassTurnOn`/`HassTurnOff` lock and unlock a lock. YETI classifies every target through `GetLiveContext` before acting and refuses on the worst one. Alarm panels have no Assist intent: arming would need an exposed script, and disarming is never possible. | Personal |
| Wardrobe Engine | Its HTTP API on the K8 Plus (docker/wardrobe in homelab-new, no published port; on YETI's network) | An API key made for YETI, in .env or added from the Services screen | Ask for outfits and verdicts, add an item, mark an outfit worn, read the catalogue; photos stay in Immich | Personal (Arnav) |
| Authentik | Its API, for invitations only | A service account that may only create and delete invitations | Make and cancel one-use invites from People; nothing else | Household |
| Voice (HA Assist) | `yeti_conversation` integration calls `/v1/converse`; `yeti-stt` over Wyoming | Shared secret between HA and YETI | – | Personal |
| Obsidian vault | The livesync-bridge folder on the K8 Plus | Filesystem permissions | Read everything; write `YETI/` only; proposals for the rest | Personal / private |
| Google Calendar | Calendar API | OAuth per person (Google app set to In production) | Read; create and change events on calendars the person owns or shares | Personal |
| Google Contacts | People API | OAuth, `contacts.readonly` | Read birthdays | Personal |
| Fitbit / Google Health | Arnav's Google Health MCP server | His existing OAuth | Read sleep, HRV, resting heart rate, workouts | Private |
| Firefly III | REST API through a proxy that only allows GET | Personal access token held by the proxy | Read transactions, bills, budgets | Private |
| Sherpa (in front of Seerr, Lidarr, Chaptarr, Mylar3, Suwayomi) | Sherpa's REST API on the K8 Plus | Sherpa's bearer token; the app keys stay in Sherpa | Search and request films, series, anime, albums, books, comics and manga for whoever asked; read requests, downloads and disk use per person. No delete | Personal |
| Jellyfin | REST API | API key of a non-admin user | Search the library, playback status | Personal |
| Music Assistant | Music Assistant's API (players, queue, now playing); Home Assistant for HA speakers | A Music Assistant token for a yeti user | Play, pause, skip, seek, volume, queue and move music between speakers; feed the apps' player | Personal |
| Immich | REST API | API key limited to reading, downloading and tagging assets | Read, download, tag; never delete | Personal |
| Paperless-ngx | REST API at http://paperless:8000/api | Each person's own API token (made in their Paperless profile), stored in connector\_accounts | Search and read that person's documents, add tags, upload a photo or PDF; never delete | Private |
| Mealie | REST API at http://mealie:9000/api | API token of a yeti user in the household group | Search recipes, read and add to the meal plan, import a recipe from a link, read ingredients; never delete | Personal |
| Miniflux | REST API | API token | Read feeds and entries | Public |
| SearXNG | JSON search API on the K8 Plus | None (internal only) | Search the web | Public |
| Met Éireann | Public forecast API (point forecast XML at openaccess.pf.api.met.ie, warnings JSON at met.ie/Open\_Data), cached 30 minutes, credited to Met Éireann | None | Read forecasts and warnings | Public |
| TFI real-time (GTFS-R) | NTA developer API: GTFS-R v2 TripUpdates (Dublin Bus, Go-Ahead, Bus Éireann, Luas, Irish Rail), polled at most once a minute and only around the commute; plus the static GTFS\_Realtime.zip timetable, downloaded weekly and filtered to the configured stops | API key | Read live Luas and bus times; work out the leave-by time (the tfi item in the YETI collection holds the key; the work laptop may use it live, since it is a public API) | Public |
| Google Maps travel time | Home Assistant integration | Google Maps key in HA | Read transit journey times | Personal |
| Discord | yeti-discord bot, a client of core's app API (separate from Sherpa) | Its own bot token; Message Content intent on; no Administrator | Read every channel it can see, reply, DM, react and open threads; never approves anything | Personal |
| GitHub | REST API and `gh` in the sandbox | Fine-grained token: create repos, write to repos it created; pull requests elsewhere | Coding jobs only | Personal |
| Homelab | `ops` MCP server through a Docker socket proxy that only allows listing and restarting | Proxy on an internal network; allowlist of container names in `ops` | List containers, read logs, restart allowlisted services | Personal |
| Prometheus, Grafana | Prometheus HTTP API; Grafana alert webhook to YETI | Read-only | Read metrics, receive alerts | Personal |
| Backrest | Its API | Read-only user | Check last backup and restore test | Personal |
| Dreame X50 | Through Home Assistant (HACS integration, Matter fallback) | – | Start, stop, clean rooms; camera entity never exposed | Personal |
| Tesla | Through Home Assistant (Teslemetry) once the car is bought; until then the tools answer "Not connected yet" | – | Climate, charging, status; no unlock, frunk, trunk, Sentry, Valet, speed limit or navigation | Personal |
| Model providers | Only through LiteLLM; OmniRoute is one more upstream behind it, API-key providers only | One LiteLLM key per caller; provider keys live in LiteLLM | – | – |
| Claude Code | Unmodified CLI in the sandbox | Arnav's own subscription login | Coding jobs, only after he taps hand-over | – |
| Push | Direct to APNs and FCM | Apple .p8 key, Firebase service account | Content-free notifications | – |
| Authentik | OpenID Connect | YETI is an OIDC client; tokens checked against Authentik's keys | Verify who's signed in | – |
| Downloads (Radarr, Sonarr, Lidarr, Chaptarr and Suwayomi queues) | Sherpa's /v1/downloads; arr-readonly (GET on queue endpoints only) stays as a fallback | API keys held by Sherpa and the proxy | Read what's downloading and how far along; no Deluge access | Personal |
| Trakt | Trakt API: the same lists Blockbusterr uses | Trakt API app, read-only | Read lists for suggestions; requests still go through Seerr | Public |
| SuggestArr | Not called by YETI; it requests from Jellyfin history through Seerr on its own | Its own LiteLLM key (suggestarr) with its own budget | – | Personal |
| ComfyUI (AI box) | Its API, through YETI's image job queue | Internal only, Tailscale access rule | Queue image and video jobs with fixed workflows | Personal |
| Neohabit | Its REST API, signed in the way its web app is (it has no API tokens) | Each person's own Neohabit login, linked in their YETI app, encrypted in connector\_accounts | Read that person's habits; mark a habit done or undone on a day, add a note; never delete | Personal |
| openGym | Its REST API (the one its phone app uses) | Each person's paired-device token (Settings → Pair the mobile app), valid 90 days; YETI reminds a week before | Read routines, workouts, body weight and PRs; log sets, workouts and body weight; never delete | Private |
| Kan | REST API at /api/v1 with an x-api-key header | API key of a yeti user who is a member of Arnav's workspace | Create a board per coding project, a card per ticket, move cards as the job's status changes, comment; never delete boards | Personal |
| Nextcloud | WebDAV for files, OCS API for shares | Each person's app password named YETI, encrypted in connector\_accounts | Save documents YETI writes to YETI/ in that person's Nextcloud, read files they point to; sharing needs their approval; never delete | Personal |
| n8n | Public API (X-N8N-API-KEY) and webhook URLs | API key of Arnav's n8n account | List workflows and runs; run workflows tagged yeti; anything else needs Arnav's approval; never edit workflows | Personal |
| Uptime Kuma | /metrics (Prometheus format); alerts by webhook | API key (Settings → API Keys) | Read which monitors are up or down and their response times | Personal |
| Speedtest Tracker | REST API | API token with read-only abilities | Read recent speed tests and averages | Personal |
| Scrutiny | REST API (/api/summary) on the internal network | None (internal only) | Read disk health and SMART warnings | Personal |
| Kavita | REST API | Each person's auth key | Search comics and manga, reading progress, what's new | Personal |
| Audiobookshelf | REST API | Each person's API key | Search the library, listening progress, what's next | Personal |
| Vaultwarden | Bitwarden CLI at start-up, against a YETI collection in a Homelab organisation | A yeti Vaultwarden account with view-only access to that one collection | Read its own service credentials; never sees any person's vault or folders | Private |
| Email | SMTP over implicit TLS to smtp.mail.yahoo.com:465, from YETI's own Yahoo address | A Yahoo app password: the email item in the YETI collection (username = the address) | Send plain-text email only to people linked to YETI who added an email in their profile (the tool takes a person, never an address; no CC, BCC or attachments). Every send approved at first: by the asker when they email only themselves (category own), by Arnav for anyone else (homelab); at most 20 a day; refused once private data is in the turn; logged without the body. In development every email goes to DEV\_EMAIL\_TO with \[YETI dev\] in the subject | Personal |

## Addresses

Where each connector sends its requests: the base URL of that app's API. YETI keeps it in the URL field of the app's item in the Vaultwarden `YETI` collection, beside the token, so moving YETI from the Mac to the box only means changing these. Two rules:

- **Never the `https://….home.arnavbhattacharya.com` names.** Fifteen tools sit behind Caddy's Authentik login (Glance, Prometheus, Tdarr, llama-swap, SearXNG, Komf, Bazarr, Mylar3, Boxarr, Blockbusterr, SuggestArr, Zigbee2MQTT, Dozzle, Scrutiny, ESPHome) and would answer an API call with a login page; the addresses below skip Caddy altogether.
- **Most of those fifteen have no port on the box** (only SearXNG and ESPHome keep one). They're reachable only by container name on the `homelab` network, so only YETI running on the box can use Scrutiny and Prometheus.

On the box, YETI's container joins the `homelab` and `db` networks and gets `extra_hosts: host.docker.internal:host-gateway`, the same as Caddy.

| Service | YETI on the box | Dev copy on the Mac |
| --- | --- | --- |
| YETI's own database | `postgres:5432` (`db` network) | the Mac's Postgres (`yeti_dev`) |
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
| Vaultwarden (`BW_SERVER`) | `https://vault.home.arnavbhattacharya.com`, via `extra_hosts: vault.home.arnavbhattacharya.com:host-gateway` (Caddy's real certificate; `bw` refuses plain http) | `https://vault.home.arnavbhattacharya.com` |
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

An app that refuses one of these with "untrusted domain" or "400 Bad Request" needs that host name added to its allowed list: Nextcloud's `trusted_domains`, Paperless's `PAPERLESS_ALLOWED_HOSTS`. Full setup steps, per app: the **YETI – service access setup** doc.

### Settings per machine

The same setting names in `.env` on all three; only the values change. Rows marked ⚠️ also change behaviour.

| Setting | Work laptop | Home laptop | Box (production) |
| --- | --- | --- | --- |
| `YETI_ENV` | `development` | `development` | `production` ⚠️ fakes off, read-only rule off, real recipients (with approval) |
| `DATABASE_URL` | `postgresql+asyncpg://yeti_dev:yeti_dev@localhost:5433/yeti_dev` | same (its own local Postgres 17) | `postgresql+asyncpg://yeti:<password>@postgres:5432/yeti` |
| `VALKEY_URL` | `redis://localhost:6379/1` | same | `redis://yeti-valkey:6379/0` (YETI's own container) |
| `BW_SERVER` | `https://localhost:8222` (test vault) | `https://vault.home.arnavbhattacharya.com` | same, via `extra_hosts` |
| `BW_CLIENTID`, `BW_CLIENTSECRET`, `BW_PASSWORD` | test vault's `yeti` user | real `yeti` user | real `yeti` user |
| `BW_COLLECTION` | `YETI` | `YETI` | `YETI` |
| `BW_CA_CERT` | `$(mkcert -CAROOT)/rootCA.pem` | empty | empty |
| `LITELLM_BASE_URL` | `http://localhost:4000` | `http://homelab:4000` (the box's LiteLLM) | `http://litellm:4000` |
| `LITELLM_API_KEY` | local gateway key | the box's `yeti-dev` key | empty ⚠️ read from the vault item `litellm` |
| `DISCORD_*` IDs | YETI Dev bot's server | Base Camp | Base Camp |
| `SEARXNG_URL` | not reachable: fake | `http://homelab:8089` | `http://searxng:8080` |
| `OBSIDIAN_VAULT_PATH` | `./dev-data/vault` | `./dev-data/vault` | the real vault, mounted |
| `CONNECTORS_LIVE` | your choice | your choice | ignored ⚠️ |
| `DEV_EMAIL_TO` | your address | your address | ignored ⚠️ |
| `YETI_DEV_LOGIN` | on | on | ignored ⚠️ |

The work laptop has no Tailscale, so the "Dev copy on the Mac" column above applies to the home laptop only; on the work laptop every homelab connector stays fake. The work laptop's own gateway (`dev/litellm.yaml`) leaves `yeti-private` unmapped, so private turns get "can't do that". The home laptop uses the box's gateway with the `yeti-dev` key, where `yeti-private` is the box's own choice and never a cloud model, because real connectors there can return private data.

## MCP tool servers YETI ships

Each server lives in `mcp/<name>/`, declares a risk level and data class per tool, and is reachable only by YETI core.

| Server | Example tools | Risk levels |
| --- | --- | --- |
| `home` | `list_rooms`, `get_state`, `lights_on`, `lights_off`, `light_set` (brightness, colour name or white temperature, through Home Assistant's light intent, which has no transition; a fade is YETI sending one brightness step a minute), `set_scene`, `vacuum_clean` | read, write |
| routines | list\_routines, propose\_routine, save\_routine (signed by the owner's device), pause\_routine, run\_routine, delete\_routine | read, write (sensitive when it touches shared rooms) |
| wardrobe | Chat tools: get\_outfit (the Engine’s POST /outfits; today, an occasion or an event, and “another option”), log\_worn (POST /wears), buy\_check (POST /buy-check from a link, or from a photo sent to YETI on Discord; then Bought or Skipped). Routes, Arnav only: /v1/wardrobe (items, item photos, retag, worn, verdicts, settings) and the outfit on /v1/today. YETI takes no photos: items and photos come from the Engine, which reads the Immich album “Clothes”. The adapter follows the Engine’s own API (docs/wardrobe-engine-api) | read, write (Arnav only) |
| people | list\_people, create\_invite, cancel\_invite, set\_role, set\_grants, remove\_person | read, write (Arnav only; every write sensitive) |
| services | scan, connect\_service(key), test\_service, list\_services, system\_status, restart\_allowlisted | read, write (Arnav only; connect and restart sensitive) |
| `vault` | `search`, `read_note`, `write_memory`, `propose_change` | read, write (YETI/ only) |
| `calendar` | `calendar_events` (read only: the person's ticked calendars, titles and times, built in milestone 10). `create_event` and `move_event` come later, with `calendar.events` added by incremental consent | read, write |
| `contacts` | `upcoming_birthdays` | read |
| `lists` | `add_item`, `list_items`, `mark_done` | read, write |
| reminders | set\_reminder, list\_reminders, cancel\_reminder, snooze\_reminder, start\_timer, cancel\_timer | read, write |
| documents | search\_documents, read\_document, file\_document, tag\_document | read, write (own documents only; private) |
| recipes | search\_recipes, get\_recipe, meal\_plan, add\_to\_meal\_plan, import\_recipe, ingredients\_to\_list | read, write |
| music | play, pause, next, previous, seek, volume, queue, transfer, now\_playing, play\_on\_device | read, write (speakers the person may use) |
| `media` | `search_media(kind, query)`, `request_media(kind, ref, format?, query?)`, `my_requests`, `play_music`, `suggest_titles`; `space_report` sits on its own owner-only server, `media-admin` | read, write (search and request only, through Sherpa; nothing deletes) |
| `finance` | `spend_summary`, `upcoming_bills` | read (private) |
| `health` | `sleep_last_night`, `readiness`, `recent_workouts` | read (private) |
| `transport` | `next_departures`, `journey_time`, `leave_by` | read |
| `office` | plan\_day(date, office\|home\|off), office\_week, leave\_by | read, write (own days only; no guests) |
| `weather` | `forecast`, `warnings` | read |
| `news` | `headlines`, `read_entry` | read |
| `web` | `web_search`, `web_fetch` (never in a private turn or for a guest; fetch refuses internal addresses and every arnavbhattacharya.com name; after either, any non-read call in the turn becomes a marked approval) | read |
| `homelab` | `service_status`, `recent_logs`, `restart_service`, `last_backup` | read, sensitive (restart) |
| `coding` | `start_job`, `job_status`, `handoff_to_claude_code` | sensitive |
| `notify` | `push`, `speak_in_room` | write |
| `skills` | `load_skill`, `propose_skill` | read, write |
| `browser` | Microsoft's Playwright MCP, wrapped so submit, send, book and post become approvals | read, sensitive |
| `notes` | `add_note, search_notes, list_shared` | read, write (own and shared notes only) |
| `downloads` | `queue_status` (all seven kinds, through Sherpa) | read |
| `tesla` | `car_status, climate_on, start_charging` | read, write; answers "not connected" until the car is added |
| `wardrobe` | `get_outfit, log_worn, buy_check (Arnav only)` | read, write |
| `image` | `generate_image, generate_video, job_status` | write (queued jobs, Arnav only) |
| habits | list\_habits, mark\_done, mark\_undone, add\_note, streak | read, write (the asker's own habits) |
| gym | todays\_workout, log\_set, log\_workout, log\_body\_weight, recent\_prs | read, write (the asker's own; private) |
| tickets | create\_board, add\_card, move\_card, comment, my\_cards | read, write (Kan, coding jobs and anything Arnav asks) |
| files | save\_document, list\_folder, read\_file, share\_link | read, write (the asker's own Nextcloud; sharing needs approval) |
| automations | list\_workflows, run\_workflow, recent\_runs | read, write (workflows tagged yeti; others need Arnav's approval) |
| status | services\_up, internet\_speed, disk\_health | read (Arnav only) |
| reading | search\_books, reading\_progress, whats\_new, continue\_listening | read |
| email | send\_email (to a household member) | sensitive |
| location | GetLocation (the asker's own, or someone who shares with them) | read (private); every role except guest |

## YETI core API

REST under `/v1`, described by an OpenAPI spec that generates the TypeScript client. Apps sign in with Authentik (OpenID Connect with PKCE) and send the access token on every request; YETI checks it against Authentik's keys and applies the person's permission level.

Service callers (`yeti-discord`, Home Assistant, the alert sources) each have their own token; `yeti-discord` also names the Discord user it acts for, and core checks that link before using that person's permissions. Every write request carries an `Idempotency-Key` (see Safe retries in the TRD).

| Method and path | Purpose | Who |
| --- | --- | --- |
| `POST /v1/chat` | Send a message; the reply streams back (server-sent events). The closing done event carries cut\_off: true when the reply stopped at the role’s output cap (set in LiteLLM, never by core); the apps keep the text, mark it “Cut off” and offer Continue, which sends “Continue” as a visible message in the same conversation | Everyone |
| `POST /v1/converse` | Voice turn from Home Assistant (text, area, pipeline run ID) | Home Assistant only (shared secret) |
| `GET /v1/conversations`, `GET /v1/conversations/{id}` | Conversation list and history | Own; Arnav all |
| `GET /v1/today` | Brief, leave-by time, office-week count, reminders | Everyone (own) |
| GET/PATCH /v1/routines, GET /v1/office-days, PUT /v1/office-days/{date}, POST /v1/today/brief | Mornings settings, office days, "brief me" (runs once a day, then returns the stored brief) | Own only |
| POST /v1/webhooks/ha/phone | Phone signals for the wake state: charging, Sleep Focus, home Wi-Fi yes/no (never the network's name) | Home Assistant only (HA\_WEBHOOK\_SECRET) |
| GET /v1/discord/outbox, POST /v1/discord/outbox/{id}/ack, POST /v1/discord/outbox/{id}/fail | DMs for the bot to send (long-poll: the request waits up to 25 s for a new message). A row handed out is claimed; a claim not acked within 2 minutes lapses and the row goes out again. A row past its expires\_at is never sent. fail means Discord refused the DM, and core sends the web notice instead | The Discord bot's service token |
| GET /v1/connect/google, GET /v1/connect/google/start, GET /v1/connect/google/callback, PATCH /v1/connect/google/calendars, DELETE /v1/connect/google | Connect a person's Google Calendar (OAuth with PKCE, read-only scopes), choose which calendars count, and disconnect (revokes the token at Google first) | The signed-in person, for their own account. The callback has no sign-in; its one-use state, kept 10 minutes, names the person |
| GET /v1/discord/members, POST /v1/discord/unlink, POST /v1/discord/origin, POST /v1/discord/office-day | Household names for /link (active members, no guests); /unlink; where a request that waits for approval was asked, so the outcome is posted there; a press on a night, evening or running-late DM button (same rules as the web Today screen) | yeti-discord only (service token), for the Discord user it names; a button press counts only from the person the DM was sent to |
| GET /v1/discord/link-requests, GET /v1/discord/link-requests/{id}/challenge, POST /v1/discord/link-requests/{id}/decision | A person's pending link requests, and approving or rejecting one with their passkey (the same flow as an approval). Requests expire after 1 hour; three rejections block the Discord account | The person the request names, on their own device; never the service token |
| DELETE /v1/me/discord, DELETE /v1/people/{id}/discord, GET and DELETE /v1/people/discord-blocks | Unlink your own Discord account; Arnav unlinks anyone; Arnav lists blocked Discord accounts and allows one again. Unlinking acts at once. PersonOut and MeOut carry discord\_linked. Arnav's own Discord id stays a setting (DISCORD\_OWNER\_ID) | The person, for their own account; Arnav for the rest |
| POST /v1/devices, POST /v1/devices/approval-key, GET /v1/devices, DELETE /v1/devices/{id} | Register a phone's approval key (P-256, made in the Secure Enclave or the Android Keystore), list your phones, remove one. Built in milestone 12 (migrations 22 and 23): the key is devices.approval\_pubkey with devices.status. A removed or replaced key stops verifying at once. A new or replacing key starts pending and becomes active only through an approval signed with the person's existing passkey or phone. A person's first approval method activates only within 10 minutes of a fresh sign-in. Every add and removal is announced on the person's other channels. With the dev login, POST /v1/dev/sign-in records the sign-in time that starts the window (development only; like every /v1/dev route it answers 404 when the dev login is off). | The person, for their own phones; Arnav can list and remove anyone's |
| PUT and DELETE /v1/devices/{id}/push-token, POST /v1/notices/{id}/actions/{action}, GET, PATCH and PUT /v1/notices/settings, POST /v1/notices/test | Built in milestone 12. The phone's APNs token. A push carries only the title “YETI”, one fixed line per kind, the badge, and notice\_id and kind under “body” beside aps; the app fetches the details after unlock. Each person picks phone, Discord or both per kind; approvals always go to the phones and the web app. A notification button: Done or In 1 hour on a reminder, Office, Home or Off on the night-before question, Go in or Work from home when running late. Buttons never approve anything; an approval notice has none and opens the sheet. | The person |
| POST /v1/dev/routines/{name}/run | Run a routine now, optionally as of a given time | Development only (404 in production) |
| `GET /v1/approvals`, `POST /v1/approvals/{id}/decision` | Waiting approvals for you; approve or reject from your registered device | Own; Arnav all |
| `GET /v1/proposals`, `POST /v1/proposals/{id}/decision` | Memory and skill proposals | Arnav |
| `GET /v1/home/rooms`, `POST /v1/home/actions` | Devices the person may control; run an action | Everyone (by level) |
| `GET /v1/lists`, `POST /v1/lists/{id}/items`, `PATCH /v1/lists/{id}/items/{item}` | Shopping and personal lists | Everyone (by list) |
| `GET /v1/history` | Command log with filters | Own; Arnav all |
| `POST /v1/jobs`, `GET /v1/jobs/{id}`, `GET /v1/jobs/{id}/events`, `POST /v1/jobs/{id}/handoff` | Start a coding or browsing job, follow it, hand over to Claude Code | Arnav |
| `POST /v1/voice/enrol` | Upload enrolment phrases; YETI keeps only the voiceprint | Everyone (own, after consent) |
| `GET /v1/me`, `PATCH /v1/me/settings` | Profile, quiet mode, notifications, skills on/off | Everyone (own) |
| `POST /v1/devices` | Register a push token | Everyone |
| `GET /v1/usage` | Spend per key, model roles used | Arnav |
| `POST /v1/openai/chat/completions` | OpenAI-compatible endpoint for Open WebUI | Arnav |
| `POST /v1/webhooks/ha`, `/alerts`, `/shortcuts` | Home Assistant events (including zone changes), alerts from Grafana, Uptime Kuma, Diun and Scrutiny at /alerts/{source}, iOS Shortcuts | Signed callers only. Home Assistant sends a bearer secret (`HA_WEBHOOK_SECRET`), because its `rest_command` can't compute a signature; the route is off (404) until the secret is set |
| `GET /metrics`, `GET /healthz` | Prometheus metrics, health check | Tailscale only |
| `GET /v1/requests/{id}` | A request's status and its sub-agents | Own; Arnav all |
| `GET /v1/notes, POST /v1/notes, GET /v1/notes/{id}, PATCH /v1/notes/{id}` (an empty title removes it) | Personal and shared house notes | Everyone (own personal notes; shared for all) |
| `POST /v1/usage/budget` | Raise this month's cap or change the monthly cap; needs a fresh Face ID check | Arnav, Tailscale only |
| `GET /v1/wardrobe, POST /v1/wardrobe/items` | Items, today's outfit, add a photographed item | Arnav |
| `GET /v1/tesla` | Car card data, or not\_connected | Arnav |
| GET /v1/voice, POST /v1/voice/transcribe (audio, 60 s, 2 MB, never stored), POST /v1/voice/speak (600 characters); the words go through POST /v1/chat with surface “voice” | Hold-to-talk from an app: audio in, text and spoken reply out | Everyone |
| GET /v1/reminders, POST /v1/reminders, PATCH /v1/reminders/{id}, DELETE /v1/reminders/{id}, POST /v1/timers, GET /v1/timers, DELETE /v1/timers/{id} (a person cancels only their own timers). Home routines: GET, POST, PATCH and DELETE /v1/home/routines, and POST /v1/home/routines/{id}/run; saving one is an approval signed on the person’s own device | Reminders and timers | Everyone (own; shared reminders for all) |
| GET /v1/memories, PATCH /v1/memories/{id}, DELETE /v1/memories/{id} | What YETI remembers about you | Everyone (own) |
| GET /v1/location/shares, POST /v1/location/shares, DELETE /v1/location/shares/{viewer\_id}, GET /v1/location/people | Who can see your location (grant: your own approval; withdraw: one tap, at once); the people who share with you, with their current zone and today's changes since the grant | Everyone except guests (own grants only) |
| POST /v1/approvals/{id}/decision body | The approval ID signed by the device key (phone apps) or a passkey assertion (web app); anything else is refused | The approver's registered device |
| POST /v1/discord/triage | Should YETI reply to this Discord message? Rules, then yeti-fast | yeti-discord only (service token) |
| POST /v1/discord/link | Start linking a Discord account to a person; the approval goes to that person's app | yeti-discord only (service token) |
| GET /v1/people, POST /v1/people, PATCH /v1/people/{id}, DELETE /v1/people/{id} | Add or remove people; roles and approval grants | Arnav, Tailscale only |
| GET /v1/services, PUT /v1/services/{app}, POST /v1/services/discover, POST /v1/services/{app}/test | Connected services, discovery and key checks | Arnav, Tailscale only |
| GET /v1/music/players, POST /v1/music/{player}/command, POST /v1/music/play | Home speakers, now playing, play/pause/skip/seek/volume/queue, start something; the app's player uses these | Everyone (speakers they may control) |
| GET /v1/home/vacuum, POST /v1/home/vacuum/clean, POST /v1/home/vacuum/{command}, GET/POST/DELETE /v1/home/vacuum/sets | Robot status and the rooms on its map; clean the whole home or chosen rooms (mode, passes); pause, stop, send home; saved room sets | Everyone (rooms they may clean) |
| `POST /v1/events/ticket` | One-use, 30-second ticket to open the live event stream | Everyone signed in; the Discord bot for a linked person (a guest gets 403) |

**Live events** go over `WS /v1/events`, one stream per signed-in person. An app first gets a one-use ticket from `POST /v1/events/ticket` (same sign-in as chat; 30 seconds) and opens `WS /v1/events?ticket=…`; the ticket never appears in logs. The stream sends `ready`, then the current state of requests still running (marked `snapshot: true`), then live events. `POST /v1/chat` takes an optional `request_id` (a UUID the client picks, used as the turn id) so a client can follow its own request:

| Event | Sent when |
| --- | --- |
| `reply.delta`, `reply.done` | A reply is streaming or finished |
| `approval.created`, `approval.decided` | An approval is waiting or was decided |
| `proposal.created` | A memory or skill proposal is ready |
| `job.progress`, `job.done` | A coding or browsing job moves on |
| `routine.notice` | A routine has something to say (leave-by reminder, brief ready) |
| `presence.changed` | Room presence changed (Arnav's app only) |
| `request.status` | A request changes state: queued, thinking, searching, using\_tools, waiting\_approval, writing, done, failed |
| `agent.status` | A sub-agent starts, changes state or finishes (with the model that answered) |
| `budget.changed` | The monthly cap was raised or changed (Arnav's app only) |
| reminder.due, timer.done | A reminder or timer is due (the push notification carries Snooze and Done) |
| alert.received | A homelab alert worth telling Arnav about (Arnav's app only) |
| link.requested | Someone asked to link a Discord account to you |
| music.state | A home speaker starts, stops or changes track, volume or queue |
| media.available | Something you requested through YETI is ready to watch, read or play (sent once, checked every 15 minutes) |
