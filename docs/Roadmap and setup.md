# Roadmap and setup

## Roadmap

*Diagram: Each phase starts only when the one before passes its gate (Roadmap · 5 phases, 4 gates)*

Phases 0 and 1 need no new hardware. Phase 2 starts when the Voice PE and sensors arrive, Phase 3 when the AI box does; neither has a date yet, so the gates, not the calendar, decide when each phase starts. The side track needs no new hardware either and can be picked up any time after Gate 0. Phase 0 includes the YETI Discord bot, so core can be tried end to end before any app exists; media requests already work through Sherpa.

### Phase 0 build progress

The coding agent's milestones (`AGENTS.md` in the YETI repo), in order. Details of each session are in the repo's `docs/PROGRESS.md`. *Updated 19 Dec 2026: milestones 0 and 2 to 12 are built, merged and tested on the work laptop (7 also against a real Home Assistant demo; Google Calendar only against a fake Google). The AI box runs Qwen4, gpt-oss-120b and Mistral Small, and LiteLLM on the K8 Plus routes YETI's roles to it. Milestone 1 and the home tests are still to run. Milestones close on what the work laptop can prove. Every home test, milestone 1 and the iPhone checks included, runs once, end to end, with the local models, when the apps are complete (milestone 13).*

- [x] 0\. Foundations*⁠: LiteLLM roles; dev login with four fake users; chat API; the web app with text chat; the real Discord bot*
- [ ] 1\. Prompt 2 checked against the real Vaultwarden (`python -m yeti.credentials --check`)
- [x] 2\. Permissions, approvals and the command log; People screen
- [x] 3\. Live request status (`WS /v1/events`) in the web app and Discord
- [x] 4\. System prompts for every role, with evals
- [x] 5\. Memory and notes: the vault, proposals, personal and shared notes
- [x] 6\. Reminders, timers and shopping lists
- [x] 7\. Home control through Home Assistant's Device control URL
- [x] 8\. Media requests through Sherpa, who requested what
- [x] 9\. Web research (SearXNG and page reading)
- [x] 10\. Mornings and office days: morning brief, night-before check-in, Luas and bus times, office-day tracking
- [x] 11\. Discord finished, including `/link`
- [x] 12\. The phone app (Expo), iOS first, in two sessions. Session 1 (built): chat, request status, approvals on the device with Face ID. Session 2 (built): push with buttons, phone keys approved by an existing passkey or phone, the orb drawn natively, and the screens session 1 left short. The internal EAS build and every iPhone check are home tests. Android follows; real sign-in stays in 13
- [ ] 12b. Everything in both apps, so the terminal is only for maintenance: the rest of the phone screens, the web app restyled to the new design, lights with brightness, colour and white (the Tapo bulb), routines, the wardrobe through the Wardrobe Engine (outfits on request, on office days and before events), People invites (the Authentik part lands with 13), and the Services and System screens
- [ ] 13\. Production on the box: the `yeti` compose project (core, worker, `yeti-valkey`, Hindsight on `yeti-private`), Authentik sign-in replacing the dev login, the web app behind Caddy, backups of the `yeti` and `hindsight` databases, and every home test passed
- [ ] Gate 0: the end-to-end home test run in docs/HOME-TESTS.md passes, and Arnav decides Phase 0 is done

## Setup checklist

Nothing here blocks Phase 0 except the first three items under Accounts and keys.

**Accounts and keys**

- [ ] Make the HomeLab repo private and replace every secret that was in it
- [ ] Create the private `KaalaAadmi/yeti` repo
- [ ] Groq, Google AI Studio and OpenRouter API keys; set OpenRouter's spending limit to $0
- [ ] Cerebras, NVIDIA NIM and Cloudflare API keys for OmniRoute (test data only)
- [ ] Authentik: an OpenID Connect application for the YETI apps, and an account with 2FA for each person
- [ ] Google Cloud project with the Calendar and People APIs; OAuth consent screen set to In production (Testing mode tokens expire every 7 days)
- [ ] TFI real-time API key from the National Transport Authority developer portal
- [ ] Trakt API app, for Blockbusterr and YETI's suggestions
- [ ] Apple push key (.p8) and a Firebase project for Android push
- [ ] Discord: the Homelab server (roles Admin, Household, Bots) and two bot apps, Sherpa and YETI, each with its own new token; Message Content intent on YETI only
- [ ] Cloudflare: new tunnel token, an API token for Caddy (DNS edit, one zone), a Cloudflare Access app for previews
- [ ] GitHub fine-grained token for coding jobs
- [ ] Tailscale: tags and access rules for `k8plus` and `aibox`; key expiry off for both
- [ ] Vaultwarden: a Homelab organisation with a YETI collection and a view-only yeti account; then each service credential as its connector is built (steps in the YETI – service access setup doc)

**Homelab**

- [ ] Bring the K8 Plus to Dublin and reinstall it with Ubuntu Server 26.04 (Ansible playbook)
- [ ] Add the shared Postgres stack: a database and login per app; install Nextcloud and Firefly on Postgres instead of MariaDB; Immich keeps its own
- [ ] Bring up the HomeLab stacks; add Backrest and do a test restore (one dump per database)
- [ ] Turn on Home Assistant's Demo integration for testing
- [ ] Add the `ai` stack: LiteLLM, OmniRoute (API-key providers only), llama-swap with Qwen3-Embedding-0.6B and Qwen3 4B, SearXNG
- [ ] Media stack: add SuggestArr, Boxarr, Blockbusterr, Chaptarr + Audiobookshelf and Tdarr; try Tdarr on a copy of a few titles first
- [ ] Deluge: share-ratio limit with remove; Remove Completed on in Radarr, Sonarr, Lidarr and Chaptarr
- [ ] GET-only proxy for the \*arr queue APIs (YETI's download status)
- [ ] Sherpa stack: Discord requests for all seven media kinds; `/link` household members to their Seerr accounts; turn off Seerr's own "available" Discord post
- [ ] Register a passkey for YETI's web app, for approvals until the phone apps ship
- [ ] Music Assistant and ESPHome (homeassistant stack) and Open WebUI (ai stack); the firewall (firewalld while the box is on Fedora) allows port 8097 from the home network
- [ ] YETI dev on the Mac: its own Postgres 17 with pgvector (`yeti_dev`), Valkey database 1, the `yeti-dev` LiteLLM key. The box's `yeti` and `yeti_dev` databases already exist in the shared Postgres; `yeti` is for production
- [ ] Home Assistant Companion app on each phone that opts in; zones Home and Office, 150 m or more
- [ ] Register the household's iPhones in Expo (`eas device:create`) before the first iOS build
- [ ] Once YETI runs: point Uptime Kuma, Diun, Scrutiny, the container checker and the \*arr health warnings at its alerts webhook (they keep posting to Discord too)
- [ ] Paperless-ngx and Mealie stacks; an account for each person who wants one, and an API token each for YETI
- [ ] Music Assistant: add the YouTube Music provider (Premium login cookie, PO-token helper container) and the local library
- [x] Authentik login in front of the 15 tools without their own (forward auth, implicit consent; embedded outpost's `authentik_host` set to `https://auth.home.arnavbhattacharya.com/`); their ports closed except SearXNG's and ESPHome's, ESPHome with its own login too
- [ ] Discord `#alerts`: Uptime Kuma (service monitors, Postgres backup check-in, container checker heartbeat), Scrutiny, `container-check.sh` and the \*arr health warnings; mute `#updates`
- [ ] Devices in Dublin while the box is in India: a Tailscale subnet router there sharing each device's `/32` only, `--accept-routes` on the box
- [x] A login email for YETI's Vaultwarden and app accounts: an address on arnavbhattacharya.com, forwarded by Cloudflare Email Routing
- [ ] YETI's Yahoo mailbox for sending: an app password saved as the `email` item in the YETI collection; each person adds their email in their YETI profile
- [ ] Bitwarden CLI on the Mac (`brew install bitwarden-cli`) and the new `.env` from prompt 2 (credentials from Vaultwarden, `CONNECTORS_LIVE`, `DEV_EMAIL_TO`)

**Hardware (all available in Ireland)**

- [x] Minisforum MS-S1 Max, 128GB / 2TB (Minisforum EU store)
- [ ] Home Assistant Voice PE, a Marshall Acton III as the room speaker (about €229–269 in Ireland; buy from an Irish or EU seller to avoid UK import charges), a 3.5 mm to 3.5 mm cable, and a 5V 3A USB-C power supply with cable (the Voice PE comes without one)
- [ ] ZBT-2 Zigbee dongle, Aqara FP2 (or ESP32 + LD2450), IKEA VALLHORN motion sensor
- [ ] Bed load cells: 4 × 100–200 kg cells with an HX711 board and an ESP32

**People**

- [ ] Ask the girlfriend and each flatmate for consent to voice enrolment, and tell them commands are logged
- [ ] Record household voices saying "Hey Yeti" for wake-word testing
