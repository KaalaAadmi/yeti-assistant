# YETI – product and technical spec

Nov 18, 2026 · @Arnav

YETI (Your Extremely Tired Intelligence) is a self-hosted home assistant for Arnav's Dublin flat. It listens in his room, runs his home, routines, homelab and coding jobs, and keeps a long-term memory in an Obsidian vault. Everything runs on two boxes at home, with free cloud models until the AI box arrives. This doc is the build spec: this tab covers what YETI does and why, and the other tabs cover how it's built, the flows, the data model, connectors and the roadmap.

## Vision and principles

YETI should feel like a composed butler who knows the house and Arnav's life, does the work quietly, and never oversteps.

- **Local first.** Models, memory and data live on boxes at home. Cloud models are a capped fallback (€20/month, alert at 80%). Health, money and private notes never leave the house.
- **Swap models, not code.** YETI asks for a role (`yeti-fast`, `yeti-deep`, `yeti-embed`, `yeti-private`, `yeti-vision` and the others in the TRD), never a model. Free cloud models now. Once the AI box arrives, every agent runs on local models first and uses cloud models only when local fails, with no code changes.
- **Permission by person, approval by the data's owner.** What YETI may do depends on who asked. Risky actions need approval in the app, on the approver's own device, because a voice match or a chat message is not proof of identity. Each person approves risky actions on their own data; only Arnav approves anything touching his data, the shared house or the homelab, unless he grants someone that right.
- **Everything logged.** Every command records who asked, what YETI understood, what it did and the result. Text is kept 90 days; audio is never stored.
- **The user owns the memory.** YETI writes freely only in its own `YETI/` folder in the vault. Changes to Arnav's notes go in as proposals he approves.
- **Fail soft.** If the AI box is down, the house still works: Home Assistant automations keep running, and YETI falls back to cloud models within budget.
- **Apps for everything.** Anything a person does with YETI, they can do in the phone app and the web app, or by asking in Chat: adding and removing people, connecting services, choosing devices, lights and routines, outfits, budgets, restarting a stuck service. The terminal is only for maintenance: installing and upgrading, changing models or compose files, rotating secrets, restoring backups. A feature isn't done until it has its screens in both apps.

**Personality.** Two styles, chosen per person in the app or for everyone in core's config. **Composed** (the default): a calm, precise, quietly witty British butler who sees what you'll need next, in the manner of the film butler-AIs but in its own words. **Tired**: the original weary deadpan ("Lights off, sir. Like my enthusiasm."). Each person also picks how YETI addresses them ("sir" for Arnav). Short spoken replies by default; details go to the app. Each style is one prompt file that can be tuned without touching code.

## Users and permissions

Everyone in the flat can use YETI by voice and through the apps. Each person signs in to the apps with their own Authentik account, and each voice is matched to a person by voiceprint. The permission level comes from the person, whichever way they ask.

| Level | Who | Can do | Can't do |
| --- | --- | --- | --- |
| Owner | Arnav | Everything, including coding jobs, homelab, money, health, the vault, the browser and settings | Read other people's personal notes |
| Partner | Girlfriend | Home control, media, the shared calendar, her own reminders and lists, the shared shopping list, recipes and meal plans, her own documents | Arnav's private data, homelab, coding, money, health, the vault |
| Flatmate | Each flatmate | Shared lights and plugs, the vacuum, media requests, the shared shopping list, their own reminders, recipes, their own documents | Anything personal to others, bedroom devices, homelab, coding |
| Guest | Unknown voice | Lights in the room they're in | Everything else |

**Rules that apply to everyone:**

- **Voice ID is a convenience, not security.** Sensitive actions (unlocking anything, spending money, deleting data, sending messages, changing settings) always need a tap in the app from the right person.
- **Consent first.** Nobody's voice is enrolled without their agreement, and every user is told that commands are logged.
- **Private replies stay private.** YETI only speaks Arnav's private information aloud when the room sensors say he's alone. Otherwise it says "Sent to your phone, sir." And sends the data to the app and the app shows a notification which when opened shows the details.
- **Quiet mode** when Arnav's girlfriend stays over: no morning brief out loud, and alerts go to the app only.
- **Each person sees only their own command history.** Arnav, as owner, can see everyone's.

**Who approves what.** Approval goes to whoever owns what the action touches, never automatically to the person who asked.

| What the action touches | Examples | Who approves |
| --- | --- | --- |
| Your own things | Delete your notes, reminders or memories; change or delete your calendar events; share your location or notes with someone; link your Discord account | You, in your app |
| Arnav's things | His calendar, vault, money, health; anything sent or posted in his name; changes to his notes | Arnav only |
| The shared house | Deleting shared notes or lists, shared-calendar events with guests, routines that affect everyone, locking doors, closing the garage, arming the alarm | Arnav, or someone he has granted it |
| The homelab and YETI | Restarting services, coding jobs, browser submissions, new skills, budgets, model settings, connecting services | Arnav only |
| People and access | Adding or removing people, roles, approval grants | Arnav only, from his app over Tailscale |
| Never | Paying, unlocking doors or the car, opening the garage, disarming alarms, Docker or admin access, deleting media | Nobody: YETI refuses |

Arnav can grant a person the right to approve one area of the shared house: the shared calendar, shared lists, shared notes, house routines or house devices (for example, his girlfriend approves shared-calendar changes). His own things, the homelab and people are never granted. He grants and withdraws areas from the People screen. Media requests need no approval. Approvals never happen by voice, in Discord or in chat.

**Notes for everyone.** Anyone can add notes by voice ("Hey Yeti, note that...") or in the app. Personal notes can be read only by the person who wrote them, Arnav included. Shared house notes (bin day, the boiler manual) can be read by everyone. These notes live apart from Arnav's Obsidian vault.

## Features and priorities

P0 is the first usable release: text chat, permissions and approvals, memory, reminders and timers, notes for everyone, home control and the daily routines, all on free cloud models. P1 adds voice, room sensors, parallel agents and the bigger skills. Several P1 items need no new hardware and can be built at any time: the browser, wardrobe, Tesla's YETI side, ShotListed code and the system prompts for every role. P2 waits for the AI box, and the laptop app comes last.

| Area | Feature | Priority |
| --- | --- | --- |
| Talking to YETI | Text chat in the iOS app, web app and the YETI Discord bot | P0 – first release |
| Talking to YETI | YETI Discord bot: reads the whole homelab server, answers when mentioned or when it can clearly help, and does what the app can. Used to test YETI before the apps exist, then kept as a fallback | P0 – first release |
| Talking to YETI | Live request status in the apps: a thinking orb per request and per sub-agent | P0 – first release |
| Talking to YETI | Voice in everyone's app: hold to talk, the reply is spoken back; works away from home through the Cloudflare Tunnel | P1 – next |
| Talking to YETI | Conversation list per person; continue any conversation where it left off, on any device | P2 – later |
| Talking to YETI | Laptop app, built last and never on the IBM work laptop: menu-bar chat, approvals, quick capture to the vault | P2 – later |
| Talking to YETI | Voice in Arnav's room with a custom "Hey Yeti" wake word ("Yeti" works too); interrupt it mid-reply; "Yeti, stay with me" for a back-and-forth, "Yeti, stay away" and "Yeti, come back" to mute and unmute it | P1 – next |
| Talking to YETI | Voice ID for each person in the flat | P1 – next |
| Talking to YETI | Android app for the girlfriend and flatmates | P1 – next |
| Talking to YETI | Laptop screen awareness: built now, tested only on screens with nothing private until vision runs locally | P2 – later |
| Talking to YETI | Laptop assistant (Clicky-style): a face in the notch, Control+Option to talk, sees the screen, opens apps, types for you, runs commands like "update node" with approval | P2 – later |
| Core | Permissions by person; risky actions approved on the data owner's own device (Arnav can grant approval rights) | P0 – first release |
| Core | People screen, on the phone and the web: only Arnav adds or removes people, changes roles and approval grants; adding someone makes a one-use invite link and QR code that lasts 24 hours; moving out deletes that person's data | P0 – first release |
| Core | Command log and per-person suggestions | P0 – first release |
| Core | Long-term memory in the Obsidian vault, with change proposals | P0 – first release |
| Core | Notes for everyone: personal notes only their owner can read, plus shared house notes | P0 – first release |
| Core | Memory for everyone: when a conversation closes, YETI summarises it and keeps new facts for that person (Arnav's in the vault, everyone else's in a private memory they can see and delete) | P1 – next |
| Core | Parallel sub-agents; local models first, cloud only as a fallback | P1 – next |
| Core | Budget controls in the app: raise this month's cap or change it permanently | P1 – next |
| Core | Skills YETI writes itself (drafts, dry run, approval) | P1 – next |
| Core | Services screen: YETI scans the K8 Plus and the AI box for running apps, suggests which to connect, explains where each API key is and tests it; endpoints can also be set in .env | P1 – next |
| Core | System prompts for every role and agent, written and tested now, ready for the local models | P0 – first release |
| Home | Lights, plugs and scenes through Home Assistant, including brightness, colour and white temperature on lights that have them (Arnav's Tapo L530 bulb, through Home Assistant's TP-Link integration), by voice, in Chat or on the light's own screen | P0 – first release |
| Home | Routines: YETI does things on its own when a person said so (at a time, at sunrise or sunset, on arriving or leaving, when they're up, before leave-by, before a calendar event), made in Chat ("every night at 10:30 make my room warm orange") or in the Routines screen. A routine that touches only the person's own room is theirs to save; one that touches shared rooms goes to Approvals | P0 – first release |
| Home | Dreame X50 vacuum, from home or away: one tap for the whole home, or pick rooms from a list (or by voice); saved room sets and a phone widget (camera never shared) | P1 – next |
| Home | Tesla: climate, charging, status. YETI's side and the app card are built now and show "Not connected yet" until the car is bought | P1 – next |
| Mornings | Morning brief: Met Éireann weather, shared calendar, leave-by time, news | P0 – first release |
| Mornings | Wake detection from bed sensors, radar, phone and voice; re-wake if back asleep | P1 – next |
| Office days | Night-before check-in: office or home tomorrow? | P0 – first release |
| Office days | Live Luas and bus times, leave-by time, late-morning replanning | P0 – first release |
| Office days | Tracking the 3 office days a week by geofence (Home Assistant Companion zones), with an evening question when the geofence misses | P0 – first release |
| Daily life | Shopping lists (shared and personal), reminder near the shop | P0 – first release |
| Daily life | Reminders and timers: at a time, repeating, or by place (arrive or leave); spoken at home, pushed to the phone elsewhere | P0 – first release |
| Daily life | Bills and spending summaries from Firefly (read-only) | P1 – next |
| Daily life | Birthdays and important dates | P1 – next |
| Daily life | Daily gym and HYROX plan from Fitbit sleep, HRV and workouts | P1 – next |
| Daily life | Wardrobe through Arnav's Wardrobe Engine on the K8 Plus (photos in the Immich album "Clothes"): an outfit whenever he asks, and on its own in the morning brief on office days and before calendar events that call for one; buy-or-skip verdicts from a photo | P1 – next |
| Daily life | Documents in Paperless-ngx: find bills, letters, contracts and warranties ("when does my laptop warranty end?"), and file a photo of a letter ("Yeti, file this"); each person sees only their own | P1 – next |
| Daily life | Recipes and meals in Mealie: find a recipe, plan the week's meals, import a recipe from a link, send its ingredients to the shopping list | P1 – next |
| Media | Requests for films, series, anime, albums, books (ebook or audiobook), comics and manga through Sherpa, with no approval for the household | P0 – first release |
| Media | Who requested what, kept until it's deleted; when space runs low, other people's items are listed for deletion before Arnav's (deleting stays manual) | P0 – first release |
| Media | Music player: plays on the device you asked from (its speaker, headphones or Bluetooth) unless you name the room speaker; the room speaker runs through Music Assistant, with a player in the YETI apps (now playing, pause, skip, volume, queue, which speaker); YouTube Music and the home library | P1 – next |
| Media | Suggestions from Jellyfin history, SuggestArr and Blockbusterr's Trakt lists | P1 – next |
| Media | Download status, read-only, for all seven kinds through Sherpa (Deluge and the \*arr apps stop seeding on their own) | P1 – next |
| Homelab | Status and alerts from Grafana, Uptime Kuma, Diun and Scrutiny; allowlisted restarts; backup checks | P1 – next |
| Coding | Idea to sandboxed build, GitHub repo and private preview | P1 – next |
| Web | Web research: search and read pages | P0 – first release |
| Web | YETI's own browser on the K8 Plus (fenced network), with a live view and approvals for actions | P1 – next |
| Content | ShotListed on Immich: code changes now, run on the AI box with one re-index | P1 – next |
| Content | Image and video generation (FLUX.1-dev, Wan 2.2) as queued jobs on the AI box | P2 – later |
| Daily life | Habits in Neohabit for whoever asks: "Yeti, I meditated today" marks it done, "what's my streak?" | P1 – next |
| Daily life | Gym log in openGym for whoever asks: log sets and body weight by voice, today's workout, PRs | P1 – next |
| Daily life | Documents YETI writes, or is asked to write, are saved to the asker's own Nextcloud (YETI/ folder) | P1 – next |
| Coding | Every coding job is split into Kan tickets on a board per project; each card moves as the work does | P1 – next |
| Homelab | "Is everything up?", "How's the internet?", "How are the disks?" from Uptime Kuma, Speedtest Tracker and Scrutiny | P1 – next |
| Homelab | Run n8n workflows tagged yeti; any other workflow needs Arnav's approval | P1 – next |
| Media | Reading and listening: what's new in Kavita, progress and what's next in Audiobookshelf | P1 – next |

## Non-goals

- **No impersonation.** No cloned voice of a real person without their consent (no Paul Bettany Jarvis voice).
- **No unattended money or messages.** YETI never pays, sends messages or posts on Arnav's behalf without a tap in the app. For purchases it fills the basket; Arnav checks out.
- **No security-critical control.** No car unlock, frunk, trunk, Sentry, Valet, speed limit or navigation; no door locks or alarm disarming by voice.
- **No admin over the homelab.** No Docker socket, Portainer, Authentik admin, Cloudflare or qBittorrent/Deluge access. Media goes through Sherpa, which can search, request and read but has no delete code; Deluge and the \*arr apps stop seeding on their own.
- **No audio recording.** Only transcripts are kept.
- **Not a product.** Built for one household with several people. Not multi-tenant (no design for running many separate households), no app store release, no public API.

## Success metrics

| Metric | Target | How it's measured |
| --- | --- | --- |
| Spoken reply time, simple home command | Under 1.5 s from end of speech | Timestamps in the command log |
| Spoken reply time, question needing the fast model | Under 3 s to first audio | Command log |
| Correct tool call on the test set | 90%+ (free models), 95%+ (local models) | Nightly eval run |
| Wake word: false wakes | Under 1 a day | Command log entries with no follow-up |
| Wake word: missed wakes | Under 1 in 10 | Manual tally for the first month |
| Wake detection: correct "up" calls on office days | 9 in 10 | Morning confirmation answers |
| Cloud spend | Under €20 a month | LiteLLM budget report |
| Commands that needed a retry or correction | Under 10% | Command log |
| Memory proposals accepted | Over 70% | Proposal outcomes |
| Agent runs handled locally (once the AI box is running) | 90%+ with no cloud fallback | agent\_runs table and LiteLLM logs |

## Decisions log

| Decision | Choice | Why |
| --- | --- | --- |
| AI box | Minisforum MS-S1 Max, 128GB, Ubuntu Server 26.04 | Most unified memory per euro in Ireland; no discrete GPU needed |
| Hub | GMKtec K8 Plus, moved to Dublin, runs every home service | Home keeps working when the AI box reboots; frees model memory |
| Model serving | llama.cpp + llama-swap behind LiteLLM | Stable on Strix Halo; vLLM unstable there, Ollama has regressions |
| Models until the AI box arrives | Groq, OpenRouter free, Gemini free, plus OmniRoute's API-key providers behind LiteLLM; small local model for private data | Free; same role names as later |
| Core language | Python (FastAPI, Pydantic AI) | Works with any OpenAI-compatible model and MCP; matches ShotListed |
| Apps | Expo (iOS and Android), Next.js (web), Electron (laptop) | Arnav's existing stack; one generated TypeScript client |
| Tools | MCP servers | Same tools usable from Claude Code |
| Memory | Obsidian vault (LiveSync + CouchDB) + Postgres/pgvector index | Human-readable, editable on the phone, reindexable |
| Wake word | Both "Yeti" and "Hey Yeti", detected on the Voice PE; plus stay with me, stay away and come back | Arnav's choice; trained with microWakeWord |
| Personality | Composed butler by default; the tired deadpan style selectable per person | Arnav's choice; the tired style keeps the name's joke |
| App users | Everyone in the flat, with their own permission level | Arnav's choice |
| OpenClaw | Not used | Malicious-skill history; built for one owner with broad access |
| Claude Code | Only as the escalation coder in the sandbox, on Arnav's subscription, button-triggered | Subscription allowed only in Anthropic's own apps |
| Remote access | Tailscale for everything private; Cloudflare Tunnel only for Seerr, Nextcloud, Authentik and YETI's household API | Nothing private on the open internet |
| Database | One shared Postgres 17 + pgvector with a database and login per app; Immich keeps its own; CouchDB stays for the vault | One server to back up and tune; Immich needs its own Postgres build |
| Free model gateway | OmniRoute behind LiteLLM, API-key providers only | More free capacity; LiteLLM still enforces budgets and private-data rules; no subscription logins |
| Where agents run | Local models first for every agent and sub-agent; cloud only when local fails | Arnav's choice; keeps data at home |
| Parallel agents | The planner runs up to 4 sub-agents at once | Faster multi-part requests within local and free-tier limits |
| Model builds | Official builds for any role with tools; abliterated only for the toolless writer | Refusals are a second safety layer against guests and injected web pages |
| YETI's browser | On the K8 Plus, on a fenced network | Can be built now; no route to the home network |
| Torrent seeding | Deluge share-ratio limit with remove, plus Remove Completed in the \*arr apps; YETI read-only | Keeps torrent control away from YETI |
| Media apps | Add SuggestArr, Boxarr, Blockbusterr, Chaptarr + Audiobookshelf, Tdarr. No Pulsarr, Dashbrr or Notifiarr; Cinephage not yet | Arnav's choice; Pulsarr is Plex-only, Glance and YETI cover the rest |
| Docker on the boxes | Docker Engine; not Kiri | Linux servers need no desktop app; Kiri is very new |
| Household notes | Kept apart from Arnav's vault: personal notes per person, plus shared house notes | Flatmates' notes stay theirs |
| Media requests | Sherpa, one Discord bot for all seven kinds; YETI requests through Sherpa's API | One bot in the server; one place holding the app keys, with no delete code |
| Household approvals | Household requests download without Arnav's approval; the requester is kept until the item is deleted | Arnav's choice; space problems are solved by deleting other people's items first |
| YETI on Discord | A second bot, YETI, that reads the whole server; Discord Administrator permission not given | Test YETI before the apps exist, then a fallback; a leaked token can't take over the server |
| Approvals | Approved by whoever owns what the action touches, on their own registered device; Arnav for his data, the shared house and the homelab, unless he grants it | Arnav's choice; a voice match, Discord or a stolen chat can't approve |
| Household access | Their apps reach YETI at yeti.\<domain> through the Cloudflare Tunnel; only Arnav uses Tailscale | Keeps them off Arnav's tailnet and its free device quota |
| Discord accounts | A member picks their name; the link is approved in that person's app; no codes | Arnav's choice; codes would be tedious |
| Dev environment | YETI dev on the K8 Plus: own compose project, database, Valkey database and LiteLLM key, fake data only | The box is free now; dev moves off it once the household relies on YETI |
| iOS installs | EAS internal distribution: household iPhones registered as test devices; JavaScript updates through EAS Update | No App Store needed; native changes need a reinstall |
| Laptop app | Built last, with the Clicky-style features; never on the IBM work laptop | Arnav's choice |
| Resuming conversations | Continue any conversation on any device, after the AI box arrives | Arnav's choice; long contexts are cheap only on local models |
| System prompts | One versioned prompt per role and agent, written and tested now | Ready the day the local models run |
| Music | Music Assistant on the K8 Plus for speakers; Jellyfin (Finamp) on phones | Uses the library Lidarr already fills |
| Documents and recipes | Paperless-ngx and Mealie on the K8 Plus; each person's documents are theirs alone, recipes are shared | Arnav's choice |
| Where music plays | On the device you asked from, unless you name the room speaker; by voice in the room, the room speaker | Arnav's choice |
| YouTube Music | Through Music Assistant's YouTube Music provider for speakers; on phones YETI opens the YouTube Music app | Arnav has Premium; YouTube has no official API, so the provider can break and the home library is the fallback |
| Room speaker | Marshall Acton III on the Voice PE's 3.5 mm output | Arnav's choice; stays home, and wakes from standby when the AUX input gets sound |
| Credentials | YETI's own credential per app (a yeti user where possible) in a YETI collection in Vaultwarden; per-person tokens for acting as someone, linked by that person; never anyone's own vault | Arnav's choice; one leak can't expose every password, and each credential can be revoked alone |
| Email | YETI sends from its own free Yahoo mailbox (SMTP with an app password), only to people linked to YETI, mostly Arnav; each send approved at first; nothing after private data in the turn. Login email for its app accounts: an address on arnavbhattacharya.com forwarded by Cloudflare Email Routing | Arnav's choice: free, no paid plan; Gmail sign-up failed; Outlook.com, Zoho, Proton and Tuta don't allow SMTP on free accounts |
| Development data | Connectors are fake by default in development; each can be switched to live in .env (CONNECTORS\_LIVE). Live in development is read-only, except Home Assistant (exposed devices only) and email (always redirected to Arnav) | Test against the real apps without a bug changing anyone's data |
| Documents | Documents go to the asker's Nextcloud; notes and memory stay in the vault | Arnav's choice |
| Coding tickets | Each coding job becomes Kan cards whose status follows the job | Arnav's choice; progress visible without asking |
| Habits and gym | YETI updates Neohabit and openGym for whoever asks, with that person's own link | Arnav's choice |

# Technical design

## Architecture at a glance

*Diagram: The K8 Plus runs the house and YETI; the AI box adds model power (YETI architecture · 2 boxes, 3 ways in)*

Every request lands in YETI core on the K8 Plus. It reads and writes the vault and its database there, calls tools through MCP servers, and asks LiteLLM for a model role; LiteLLM sends that to the AI box's llama-swap, or to free and then capped cloud models until the AI box arrives.

## Deployment: which box runs what

The K8 Plus runs everything the house depends on, including YETI itself, speech and the embedding model, so lights, routines, voice and memory search keep working while the AI box reboots. The AI box runs only the heavy models and the isolated workloads.

| Box | Runs | Why there |
| --- | --- | --- |
| K8 Plus (Dublin, Ubuntu Server 26.04, 32GB) | YETI core, its workers, Valkey; the shared Postgres 17 + pgvector (one database per app); LiteLLM and OmniRoute; speech-to-text (Parakeet), voiceprints (ECAPA), voice (Kokoro); embeddings (Qwen3-Embedding-0.6B) and the small private model while waiting for the AI box; Home Assistant stack; Caddy, AdGuard; media stack; monitoring; Glance; Authentik; cloudflared; Nextcloud; Firefly; Immich server with its own database; CouchDB + livesync-bridge; Miniflux; SearXNG; Backrest; YETI's browser (fenced network); SuggestArr, Boxarr, Blockbusterr, Chaptarr + Audiobookshelf, Tdarr; Sherpa and yeti-discord (the two Discord bots); Paperless-ngx; Mealie | Always on, low power, unaffected by GPU driver updates |
| MS-S1 Max (Dublin, Ubuntu Server 26.04, 128GB) | llama-swap: fast, deep, coder, writer, vision and private models; ComfyUI for image and video jobs; Immich machine learning (larger CLIP model); the coding sandbox and app previews; the models ShotListed uses (ShotListed itself runs on the K8 Plus, with photos from Immich) | GPU and memory; risky workloads kept off the box that runs the house |
| Free cloud (until the AI box arrives) | Groq (`yeti-fast`), OpenRouter free (`yeti-deep`), Gemini free (`yeti-backup`), and OmniRoute's API-key providers (Cerebras, NVIDIA NIM, Cloudflare) as extra free capacity | Free; test data only |
| Paid cloud (capped) | OpenRouter models (DeepSeek V4-Flash as the cheap default), Claude via OpenRouter | Fallback when local models fail; €20 a month |

The K8 Plus also runs a small private model (Qwen3 4B) on its processor. Until the AI box is running, it handles health, money and private notes, so they never go to a free cloud model. Once the AI box is running, it stays as the private role's fallback when the AI box is down. The AI box arrived on 8 Dec 2026; its setup is in the separate "YETI AI Box Setup Runbook" doc. It talks to the K8 Plus only over Tailscale, with an access rule letting tag:k8plus reach llama-swap (8080) and Immich ML (3003), so nothing on it answers on the LAN.

## Tech stack

| Layer | Choice |
| --- | --- |
| Core service | Python 3.13, FastAPI, Pydantic AI, uv |
| Jobs and routines | Procrastinate (job queue and scheduler on Postgres) |
| Database | Shared Postgres 17 + pgvector on the K8 Plus; YETI uses its own database and login |
| Fast state and events | Valkey (presence, wake state, pub/sub to the apps) |
| Model gateway | LiteLLM (official Docker image, pinned by digest), one virtual key per caller with its own budget |
| Model server | llama.cpp + llama-swap (Vulkan and ROCm builds) |
| Tools | MCP servers (Python, FastMCP), called through YETI's policy layer |
| Voice | Home Assistant Assist pipeline, Wyoming protocol, Parakeet TDT 0.6B v3 (ONNX), ECAPA-TDNN voiceprints, Kokoro 82M, microWakeWord |
| Web | SearXNG, page reader, Chromium + Playwright MCP, noVNC live view |
| Mobile apps | Expo (React Native), iOS and Android, Expo Router |
| Web app | Next.js (standalone Docker build), served through Caddy |
| Laptop app | Electron, menu-bar app |
| Shared client | TypeScript client generated from YETI's OpenAPI spec |
| Sign-in | Authentik (OpenID Connect) for every app user |
| Push notifications | Direct to Apple (APNs) and Google (FCM), content-free payloads |
| Monitoring | Prometheus metrics from YETI, Grafana dashboards, LiteLLM spend reports |
| CI | GitHub Actions: lint, tests, image builds; deploy over Tailscale |
| Request status UI | thinking-orbs (React DOM, MIT) in the web and laptop apps; in the Expo app through DOM components ('use dom') |
| Image and video | ComfyUI on the AI box: FLUX.1-dev for images, Wan 2.2 for short clips, run as queued jobs |

## YETI core

One Python service with separate worker processes. Every request, whatever channel it arrives on, goes through the same steps:

1. **Ingress.** Adapters turn each channel into one `Turn` object: voice (from Home Assistant), the app API (REST + WebSocket), the Discord bot, an OpenAI-compatible endpoint for Open WebUI, and webhooks (Home Assistant events, Grafana alerts, iOS Shortcuts).
2. **Identity.** Works out who is asking and how sure YETI is: the Authentik token for apps, the voiceprint match for voice (with confidence), the Discord user ID for Discord. Also attaches the room and whether Arnav is alone.
3. **Context.** Builds the prompt: the personality, the person's profile and permission level, the time and room, recent conversation, relevant memories (search over the vault index), and the names and one-line descriptions of available skills.
4. **Agent loop.** A Pydantic AI agent runs with only the tools this person is allowed. It uses `yeti-fast` by default and hands over to `yeti-deep` when the planner flags a multi-step or hard task. A request that splits into independent parts runs as parallel sub-agents (see below).
5. **Policy check on every tool call.** Each tool has a risk level: `read`, `write`, `sensitive` or `forbidden`. `Sensitive` calls pause the turn and create an approval request in the app; `forbidden` calls are refused. Paused turns are stored, so an approval can arrive minutes later.
6. **Execute.** The tool call goes to the right MCP server; inputs, outputs, duration and result are written to the command log.
7. **Respond.** A short spoken reply for voice, a richer message for the apps. If the reply holds private data and Arnav isn't alone, the spoken reply becomes "Sent to your phone, sir."

**Workers** (Procrastinate queues on Postgres):

- `routines`: scheduled and event-driven routines (morning brief, night-before check-in, Sunday spending note, birthday reminders).
- `long`: coding jobs, browsing tasks and deep research, each with a time and cost cap.
- `index`: re-indexes vault notes when they change and checks for conflicting memories.
- `eval`: the nightly test set.
- `summarise`: closes idle conversations, writes their summaries and files new memories (see Conversations and memory).

**Routines engine.** The wake and office-day logic are explicit state machines (see App flows), driven by Home Assistant events over its WebSocket API. Their state lives in Valkey and is mirrored to Postgres for history.

## Parallel sub-agents

The planner splits a request into independent parts and runs each part as a sub-agent at the same time; the main agent merges the results. "Plan my week" runs calendar, commute, weather and gym as four sub-agents instead of one long chain.

- **Scope.** Each sub-agent gets only the tools, data class and budget its part needs, never more than the person who asked is allowed.
- **Local first.** Once the AI box is running, every agent and sub-agent asks for a local role. LiteLLM falls back to cloud only when the local call fails: an error, a timeout (30 s for interactive requests; background jobs wait), or a result that fails its checks twice. Private data never falls back. Until the AI box arrives, agents use the free cloud roles with test data.
- **Concurrency.** At most 4 sub-agents at once. Locally, `yeti-fast` runs 4 llama.cpp slots (`--parallel 4`), so 4 sub-agents share one loaded model. The on-demand roles (deep, coder, writer) share the one large memory slot, so their sub-agents queue rather than load together. On free tiers, 4 keeps within Groq's 30 requests a minute.
- **Short and long.** A sub-agent that finishes within the request runs inline; anything longer becomes a `long` job and reports back.
- **Results are data.** A sub-agent returns a summary that the main agent treats as untrusted. Only the main agent can call a sensitive tool, and that still needs an approval.
- **Recorded.** Each run is a row in `agent_runs` (parent, role, model, tokens, cost, status) and shows in the request's status view.

## Request status

Every request has a live status that the apps show with a thinking-orbs indicator. The library is React DOM: the web and laptop apps use it directly, and the Expo app renders it inside a DOM component (`'use dom'`).

- **States:** queued, thinking, searching, using tools, waiting for approval, writing, done, failed. Each maps to one of the library's orb states.
- **Sub-agents:** each gets its own row and orb under the request.
- **Live updates:** `request.status` and `agent.status` events over the app's WebSocket; History shows the final status of every request.
- **Voice too:** a long voice request can be followed in the app.

## Discord: the YETI bot and Sherpa

The homelab Discord server has two bots with separate tokens: Sherpa for media requests (built; `apps/sherpa` in the homelab repo) and the YETI bot, a full YETI channel that works before the apps exist and stays as a fallback after.

|  | Sherpa | YETI bot |
| --- | --- | --- |
| Job | Search and request all seven media kinds, "it's ready" posts, who asked for what | Talk to YETI: anything the app can do; approvals only as below |
| Reads messages | No: slash commands only, no Message Content intent | Yes: every channel it can see (Message Content intent) |
| Discord permissions | View Channels, Send Messages, Embed Links | View Channels, Read Message History, Send Messages, Send Messages in Threads, Create Public Threads, Embed Links, Attach Files, Add Reactions. Never Administrator, Manage Server, Manage Roles, Kick or Ban |
| Talks to | Seerr, Radarr, Sonarr, Lidarr, Chaptarr, Mylar3, Suwayomi | YETI core's app API only (REST + WebSocket), as an app would |
| Runs as | `sherpa` stack on the K8 Plus | `yeti-discord` container on the K8 Plus |

**Same API as the apps.** `yeti-discord` is a thin client of core's app API with a service token, passing the Discord user it speaks for. Testing YETI through Discord therefore tests what the iOS, web and laptop apps will call: request status arrives as edits to one message (thinking, then sub-agent steps, then the answer).

**When the YETI bot speaks.** Always when mentioned, replied to, sent a DM, or written to in `#yeti`. Elsewhere a cheap prefilter runs first: it drops bot messages, short chatter and muted channels, and sends only messages that look like a question YETI can answer to core's POST /v1/discord/triage (keyword and intent rules, then `yeti-fast` on what is left, at most 30 an hour; the bot itself holds no model key). It joins in only when confident, at most once per thread, with a short reply. "Not now, YETI" or a 🤫 reaction mutes it in that channel for an hour. Most messages never reach a model, which keeps free-tier limits safe.

**Who is asking.** A member links their Discord account once: `/link` shows the household's names, they pick theirs, and a link request appears in that person's YETI app (the web app until the phone apps ship). Once that person approves, the Discord ID is saved in `users.discord_id`. One request at a time per Discord account; three refusals block it. Until linked, a member gets guest permissions. Discord roles grant nothing in YETI: YETI's own per-person permissions decide, as in the app.

**Privacy.** Members are told when they join (pinned in `#welcome`) that YETI reads the server's channels. Messages are processed, not stored; only turns addressed to YETI go to the command log, as with any channel. `#yeti` is a shared channel: everyone in Household reads every question and answer there, and private threads don't help (the server owner and anyone with Manage Threads still sees them), so personal requests go by DM to the bot. A `private` answer (health, finance, private notes) is never posted in a shared channel: YETI answers in a DM to that person only. For that, each member turns on Base Camp → Privacy Settings → **Allow direct messages from server members**; without it Discord refuses the DM (error 50007), and YETI says in the channel that it couldn't send the answer and why, without the answer itself. YETI's history, DMs included, lives in its database on the box, which Arnav as the box's admin can technically read; members are told that too. Channels can be left out with `discord.ignore_channels`.

**Approvals.** Discord never approves anything. A risky action asked for in Discord goes to the approver's own device like any other (see Approvals): the web app until the phone apps ship, then the app. Discord shows only that it's waiting and, afterwards, the result.

**Media through Sherpa.** The `media` MCP server calls Sherpa's API (`/v1/search`, `/v1/request`, `/v1/requests`, `/v1/downloads`, `/v1/space`) with Sherpa's bearer token, naming who asked (`for: {discord_id, name}`), so YETI's requests are tracked like everyone else's. Sherpa holds every media app key and has no delete code; YETI holds only Sherpa's token.

## Model routing

YETI only ever asks LiteLLM for a role, so switching to local models, or to a new model, is a LiteLLM config change. Qwen4-35B-A3B (open weights, Apache-2.0, 4 December 2026) is now the planned main model on the AI box: one always-loaded model covers fast, private, vision and, if it wins their test sets, deep and coder, with reasoning effort set per role. Once the AI box arrives, local is the first choice for every role and cloud is the fallback.

| Role | Used for | Now (free) | When the AI box arrives |
| --- | --- | --- | --- |
| `yeti-fast` | Everyday chat, home commands, routines, most sub-agents | Groq `gpt-oss-120b` | Qwen4-35B-A3B (official build), always loaded, thinking off; Qwen3.6-35B-A3B stays in llama-swap as the fallback if Qwen4 misses the voice speed test on the box |
| `yeti-deep` | Multi-step tasks and planning | OpenRouter free models | Qwen4-35B-A3B with thinking on (the same loaded model, so nothing to load); gpt-oss-120b on demand only if Qwen4 loses the planning test set |
| `yeti-coder` | Coding jobs in the sandbox, background only | OpenRouter free models | Qwen4-35B-A3B (the same loaded model, about 40–65 tokens/s), Nanbeige4.3-33B or Qwen3.8-27B (dense, loaded on demand, about 10 tokens/s), whichever wins the coding test set |
| `yeti-writer` | Long-form writing; no tools | OpenRouter free models | Mistral Small 3.2; an abliterated build is allowed here only, because this role has no tools |
| `yeti-backup` | When a model fails or hits its limits | Gemini free tier, OmniRoute providers | Groq `gpt-oss-120b`, then capped paid cloud (DeepSeek V4-Flash via OpenRouter) |
| `yeti-private` | Anything with health, money, private notes or personal household notes | Qwen3 4B on the K8 Plus processor | Qwen4-35B-A3B on the AI box (the same model as yeti-fast); never falls back to cloud |
| `yeti-vision` | Wardrobe tagging, browser screenshots, laptop screen awareness | Gemini free, test images only | Qwen4-35B-A3B itself (it reads images and video); Qwen3-VL 8B only if wardrobe tagging is worse |
| `yeti-embed` | Memory and notes search | Qwen3-Embedding-0.6B on the K8 Plus | Same model, so no re-indexing |

**Memory on the AI box.** The always-loaded set (Qwen4-35B-A3B at 4-bit with its n-gram table and vision file, about 37GB; embeddings; Immich ML; the context caches) takes about 55GB of the 128GB. A separate vision model is no longer loaded. Writer, FLUX.1-dev and Wan 2.2, plus gpt-oss-120b or a dense coder if they win their test sets, share the one remaining large slot and take turns; llama-swap and the ComfyUI queue unload one before loading the next. gpt-oss-120b (about 63GB) still fits there, with less room to spare. Images take tens of seconds to minutes; video clips take many minutes, so video runs overnight.

**Speed on the AI box.** Estimates for the MS-S1 Max (Strix Halo, 128GB) with llama.cpp on Vulkan, at 4-bit, from published Strix Halo measurements. Generation is how fast the reply comes out; prompt reading is how fast new input is taken in. Mixture-of-experts models are fast because only a few billion parameters work per token; dense models are limited by memory bandwidth.

| Role | Model | Generation | Prompt reading | Good for |
| --- | --- | --- | --- | --- |
| `yeti-fast`, `yeti-private` | Qwen4-35B-A3B (about 4B active); Qwen3.6-35B-A3B as the fallback | estimated 40–65 tokens/s; one early report of 45 tokens/s at 6-bit on Strix Halo (Qwen3.6: about 70–100) | not yet measured on this chip; expect slower than Qwen3.6's 600–2,100 tokens/s | Conversation: a spoken sentence takes a quarter of a second |
| `yeti-vision` | Qwen4-35B-A3B itself; Qwen3-VL 8B only as the fallback | same as yeti-fast |  | Wardrobe, screens, pages |
| `yeti-deep` | Qwen4-35B-A3B with thinking on | same as yeti-fast; thinking adds seconds before the answer |  | Planning; spoken only as a short summary |
| `yeti-deep` fallback | gpt-oss-120b (5B active) | 31–55 tokens/s, measured | 340–1,150 tokens/s | Same |
| `yeti-writer` | Mistral Small 3.2 24B (dense) | about 12–15 tokens/s |  | Background writing |
| `yeti-coder` | Qwen4-35B-A3B (mixture of experts), or Nanbeige4.3-33B / Qwen3.8-27B (dense) | about 40–65 tokens/s for Qwen4; about 10 tokens/s for the dense ones |  | Background coding |

Sources: [strix-halo-llm-speeds](https://github.com/huppiflupp/strix-halo-llm-speeds), [Strix Halo guide](https://github.com/hogeheer499-commits/strix-halo-guide/blob/main/README.md), [datahardware.ai](https://datahardware.ai/blog/strix-halo-tokens-per-second-2026), [Qwen3.8-Flash-Next](https://raw.githubusercontent.com/QwenLM/Qwen3.8-Flash-Next/main/README.md).

Qwen4 sources: [Hugging Face announcement](https://huggingface.co/blog/qwen4), [Unsloth guide and quant tests](https://unsloth.ai/docs/models/qwen4), [Qwen4 vs Qwen3.6 on nine jobs](https://kingy.ai/blog/qwen4-35b-a3b-vs-qwen3-6-35b-a3b/), [Strix Halo report](https://news.ycombinator.com/item?id=50755448).

**Keeping conversation quick.** Generation speed is not the bottleneck for voice; reading a long prompt is. An uncached 4,000-token prompt costs 2–7 seconds before the first word. So:

- The personality and role prompts sit at the start of every call and stay in llama.cpp's prompt cache, so each turn only reads the new words (well under a second).
- Voice gets its own `yeti-fast` slot, so a sub-agent never makes the room wait.
- Thinking is off for voice; voice keeps a shorter history budget than the app.
- Replies stream to Kokoro sentence by sentence, so YETI starts speaking after the first sentence.
- When a request needs `yeti-deep`, YETI says "Give me a moment, sir" straight away and speaks a short summary when the plan is ready.
- Expected: about 1–1.5 s to the first word for a question and 1.5–2 s for a home command (two model calls), in line with the latency budget.

**Qwen4 on the box (to test before switching).** Qwen3.8-Flash-Next is dropped: at about 90GB it never fitted next to the always-loaded set, and Qwen4-35B-A3B scores close to it (ahead on 6 of its 12 published benchmarks) at a third of the size. Before Qwen4 replaces Qwen3.6, run on the box: the voice latency budget, the main, planning, vision and coding test sets, and evals `--compare` against Qwen3.6. Notes for the llama-swap and LiteLLM config:

- Build llama.cpp from mainline (Qwen4 support landed in PR #33626). Vulkan and ROCm on AMD were not covered at launch, and earlier Qwen hybrids had Vulkan bugs at first (including vision), so test both builds.
- Thinking is on by default and is switched by `chat_template_kwargs`, which LiteLLM sets per route; YETI sends no thinking setting of its own. Off (yeti-fast, yeti-private, yeti-vision, voice): `{"enable_thinking": false}`. On (yeti-deep, yeti-coder): `{"enable_thinking": true, "reasoning_effort": "high"}`. Measured on the box, 10 Dec 2026: `reasoning_effort: off` on its own is refused by Qwen4's template (HTTP 500, "Conflicting thinking settings"), because thinking defaults to on. Not `/think` or `/no_think`.
- Sampling: thinking off: temperature 0.7, top\_p 0.8, top\_k 20, presence\_penalty 1.5; thinking on: temperature 1.0, top\_p 0.95, top\_k 20, presence\_penalty 0.
- Keep the n-gram table in memory, not read from the SSD, so voice stays quick. Use the BF16 vision file. Use 4-bit (UD-Q4\_K\_XL); quants below 3-bit sometimes loop.
- Try the multi-token prediction drafter (`--spec-type draft-mtp`); it reported 1.2–1.3× faster generation.
- Qwen3.6-35B-A3B stays in llama-swap as the fallback for yeti-fast and yeti-private. Embeddings stay on Qwen3-Embedding-0.6B (Qwen4 has no embedding model, and changing it means re-indexing).

**Untested builds.** Community merges (for example the Qwen3.8 TURBO NEO-CODER build) can be tried in the coding sandbox against the coding test set, never in YETI's main roles.

**OmniRoute.** Runs on the K8 Plus as one more upstream behind LiteLLM, with only API-key providers switched on (Groq, Cerebras, NVIDIA NIM, Cloudflare). Subscription logins (OAuth for Claude Code, Copilot and similar), its traffic-disguising mode and its no-account free pools stay off. LiteLLM remains the gateway, because it enforces budgets and the private-data rule. OmniRoute gets test data only until each provider's data terms are checked.

**Data classes.** Every tool and memory source is labelled `public`, `personal` or `private`:

- `public`: web pages, weather, transport, news.
- `personal`: calendar, lists, home state, media, recipes, the command log.
- `private`: health (Fitbit), money (Firefly), documents (Paperless), personal household notes, vault notes marked `private: true`, location history.

Once any `private` data enters a turn, the rest of that turn is pinned to `yeti-private`, which never leaves the house. `Personal` data may go to providers that don't train on input (Groq, paid OpenRouter with no-training providers only) but never to Gemini's free tier or OpenRouter's free models. Until the AI box arrives, use test data for anything personal that might fall back to those.

**Budgets.** LiteLLM gives each caller its own key and budget: `yeti-core`, `yeti-coding`, `shotlisted`. Paid cloud is capped at €20 a month with an alert at 80%. The OpenRouter key's own spending limit stays at $0 until paid fallback is switched on deliberately. Arnav can raise this month's cap or change the monthly cap permanently from the app's Usage screen; both need Face ID and update the LiteLLM budget.

## Voice pipeline

Home Assistant's Assist pipeline carries the audio; YETI only sees text plus who said it and in which room.

1. **Wake word.** The Voice PE detects "Hey Yeti" on the device with a custom microWakeWord model.
2. **Speech to text and speaker ID.** Home Assistant streams the audio to `yeti-stt`, a small Wyoming service on the K8 Plus. It runs Parakeet for the transcript and ECAPA-TDNN for the voiceprint on the same audio, then stores `{speaker, confidence}` in Valkey under the pipeline run's ID.
3. **Conversation.** A custom Home Assistant integration, `yeti_conversation`, registers YETI as the conversation agent. It sends the transcript, device, area and pipeline ID to `POST /v1/converse`; YETI looks up the speaker by pipeline ID.
4. **Reply.** YETI returns short text; Home Assistant sends it to Kokoro (Wyoming) for speech and plays it on the Voice PE, which feeds the room speaker through its 3.5 mm jack (any speaker with a 3.5 mm AUX input).
5. **Interrupting.** The Voice PE's audio chip cancels its own output, so "Hey Yeti" works over YETI's voice or music, as long as music plays through Home Assistant (Music Assistant), not phone Bluetooth. While someone speaks, the Voice PE turns the music down (ducking) and brings it back after YETI replies; the YETI apps do the same with their own player during hold-to-talk.

**Speaker ID.** Each person records about 20 short phrases in the app to enrol. A match below the confidence threshold is treated as Guest. Voiceprints are stored as embeddings only, never as audio.

**"Hey Yeti" wake word.** Trained with microWakeWord's training pipeline on synthetic samples (generated with a text-to-speech engine across many voices), plus recordings of the household for checking. The resulting model is added to the Voice PE's ESPHome config. Until it's good enough, "Okay Nabu" stays enabled as a second wake word, so voice testing isn't blocked.

**Two wake words and three modes.** The Voice PE runs two microWakeWord models at once, "Yeti" and "Hey Yeti", both trained the same way and both answered. ESPHome on the K8 Plus builds the Voice PE's firmware with the models in it and flashes it over Wi-Fi; there's no other way to get a custom wake word onto the device itself. Detection always stays on the Voice PE, so no audio leaves it before a wake word.

- **"Yeti, stay with me":** conversation mode. After each reply YETI keeps listening, without a wake word, until 30 seconds of silence, "thanks, Yeti", or 10 minutes. Anyone in the room can join in, with their own permissions from voice ID. When someone else speaks to YETI, it first tells the person who started the mode it'll be back in a moment, answers the other person, then tells the first person it's back and carries on with them. The LED ring shows it's listening.
- **"Yeti, stay away":** quiet mode for that room. The device still hears wake words, but YETI acts only on "Yeti, come back"; everything else is dropped without being transcribed or logged. The LED ring shows a muted colour. "Stay away for an hour" sets a timer.
- **True privacy:** the Voice PE's physical mute switch cuts the microphones completely; "come back" can't work until it's switched back on.

**Testing before the Voice PE arrives.** The Home Assistant Companion app's Assist button on the iPhone uses the same pipeline (push-to-talk, no wake word), so speech, speaker handling, YETI and the voice reply can all be tested from day one. For wake-word tests without the Voice PE, Linux Voice Assistant (the Open Home Foundation's Linux satellite, which Home Assistant finds through the ESPHome integration) can run on any Linux machine with a mic and a speaker, the AI box's built-in mics included. It uses the same Home Assistant pipeline, so YETI needs no change for it, and it's removed once the Voice PE is in.

**Voice in the apps.** Every app has hold-to-talk: it sends the audio to `POST /v1/voice/turn`, `yeti-stt` transcribes it (no speaker ID needed, since the person is signed in), and YETI replies with text and Kokoro audio. Through the tunnel this works from anywhere.

**Latency budget for a simple command:** wake and end-of-speech detection \~300 ms, speech to text \~200 ms, YETI with `yeti-fast` \~600 ms, first audio from Kokoro \~200 ms: about 1.3 s.

## Music

- **At home.** Music Assistant on the K8 Plus plays the library (Lidarr's music folder) and YouTube Music (Music Assistant's YouTube Music provider: needs Premium, a browser cookie and a PO-token helper container, and can break when YouTube changes things, since YouTube has no official API), on the room speaker (the Voice PE with the speaker on its jack) and any Home Assistant speaker. The `music` MCP server talks to Music Assistant's API: `play`, `pause`, `next`, `previous`, `seek`, `volume`, `queue`, `transfer`, `now_playing`.
- **Player in the apps.** Every YETI app has a Music screen for the home speakers: artwork, title, play/pause, skip, seek, volume, the queue and a speaker picker, updated live over the WebSocket (`music.state`). Which speakers a person can control follows their permissions: flatmates can't use bedroom speakers.
- **On the phone.** "Play Daft Punk" in the app (or by voice through the app) plays on that device, through whatever it's using for sound (its speaker, headphones, Bluetooth), unless you say "on the speaker" or "in my room". By voice in the room, it plays on the room speaker.
  - from the home library, the YETI app plays it like any music app, with lock-screen and Control Centre controls, streaming from Music Assistant;
  - for YouTube Music, YETI opens the YouTube Music app at that song, album or playlist; on iPhone you tap play;
  - on Android, YETI sends YouTube Music a "play from search" request, which can start it playing by itself. iOS doesn't let one app control another app's playback (only Apple Music and Spotify offer a way), so on the phone YETI can start YouTube Music but not pause or skip it for you. The home library, played in YETI's own player, has full control everywhere.
- **Moving music.** "Move it to the speaker" carries on in the room from the same point; "take it with me" does the reverse with the home library.

## Memory and the Obsidian vault

The vault is the source of truth for everything YETI knows about Arnav's life; Postgres holds a rebuildable index of it.

**Sync path.** Obsidian on the phone and laptop ↔ Self-hosted LiveSync (end-to-end encrypted) ↔ CouchDB on the K8 Plus ↔ `livesync-bridge` ↔ a plain Markdown folder that YETI reads and writes. That folder is committed to a local git repo every hour and backed up by Backrest.

**Vault layout.**

```
Vault/
  People/  Projects/  Areas/  Places/  Daily/  Wardrobe/  Fitness/  Inbox/
  YETI/
    Memory/      facts YETI learns, one note per subject
    Proposals/   changes YETI wants to make to Arnav's notes
    Skills/      SKILL.md folders (see Skills)
    Journal/     one summary note per day of conversations
    Changelog.md
```

Notes link with `[[wikilinks]]` and carry front matter: `type` (person, project, place...), `private: true|false`, and for YETI's own facts `source` and `updated`.

**Indexing.** When a note changes, the `index` worker re-reads only that note: it splits it into chunks, embeds them with `yeti-embed`, and records its links, tags and entities. Search combines vector similarity, Postgres full-text search and one hop along links.

**Keeping memory consistent.** After re-indexing, YETI checks the notes that link to the changed note or mention the same entity for statements that now contradict it. Each conflict becomes a proposal in `YETI/Proposals/` and an approval card in the app. YETI writes directly only inside `YETI/`.

**What doesn't go in the vault:** the command log, routine state and approvals live in Postgres. The vault is for knowledge, not machine state.

**Household notes.** Kept apart from the vault. Everyone's notes, written by voice or in the app, live in Postgres (`household_notes`) and are indexed with `yeti-embed` like vault notes. Personal notes are readable only by their author through every YETI API and tool; shared notes are readable by everyone. Personal notes count as `private`, so only `yeti-private` handles them. One honest limit: as the server's admin, Arnav could still read the database directly, and the consent step tells flatmates so.

## Skills system

A skill is a folder in `YETI/Skills/<name>/` with a `SKILL.md` (front matter `name`, `description`, `tools`, `data_class`, then instructions) and optional `scripts/`. It's the same format Claude Code reads, so skills work in both.

- **Loading.** Only each active skill's name and one-line description go in the prompt. The agent calls `load_skill(name)` to read the full instructions when it needs them, which keeps prompts small for local models and Groq's token limits.
- **Built-in skills at launch:** morning brief, office-day planner, shopping lists, spending summary, birthdays, news brief, gym plan, wardrobe (from the Wardrobe Engine prompt), homelab triage, coding brief.
- **Skills YETI writes.**
  1. The `eval` worker spots a repeated multi-step procedure in the command log, or a task that took many attempts.
  2. YETI drafts a skill in `YETI/Skills/_drafts/`.
  3. It dry-runs the draft in the sandbox with the same tools.
  4. It sends Arnav a proposal card with the diff and the dry-run result.
  5. On approval the folder moves to `YETI/Skills/` and the registry marks it active.
- **Auto-approval.** Instruction-only skills that use only `read` tools switch on without approval; Arnav is notified.
- **Permissions never come from skills.** A skill lists the tools it wants; at run time it only gets the ones the requesting person is allowed. Skill scripts run only in the sandbox runner.
- **Outside skills** (ponytail, graphify and so on) are read first, pinned to a commit and kept in the repo. Skills that install hooks run only in the coding sandbox.

## Web research and browser

**Research (P0).** The web MCP server has two tools: `web_search` (SearXNG on the K8 Plus, no account needed) and `web_fetch` (downloads a page and strips it to readable text). Everything fetched is labelled as untrusted page content, never as instructions. Fetch is a security boundary: http and https only; the address must be public (anything Python's `ipaddress` doesn't call global is refused, after unwrapping IPv4 inside IPv6), checked after DNS and again on every redirect (at most 5), and the connection goes to the checked address with TLS still verified against the name; the homelab names and every `arnavbhattacharya.com` name are refused, because the Cloudflare Tunnel makes some of the box's services public; one 10-second deadline for the whole fetch, 2MB of decoded content, HTML or plain text only, no cookies, no proxy settings from the environment and no credentials. At most 5 fetches and 5 searches a turn. Once a turn has read web content, every later call that isn't a read becomes an approval marked "YETI chose this after reading a web page", and web text never reaches the conversation summariser or memory. Links in a research answer must come from that turn's tool results; core removes any other.

**YETI's own browser (P1).** A `yeti-browser` container on the K8 Plus (about 1–2GB of RAM): Chromium driven by the Playwright MCP server, which reads pages as a text outline of buttons, links and fields; `yeti-vision` steps in for visual pages. Until vision runs locally, visual mode is used only on pages with no login.

- **Live view.** A noVNC stream in the web and iOS apps; Arnav can take over for CAPTCHAs or two-factor codes and hand back.
- **Its own profile.** Sessions persist in the container's profile volume. YETI never gets Arnav's password manager; he logs in once through the live view where needed.
- **Network fence.** The container sits on its own Docker network that reaches the internet but not the home network, Tailscale or the other containers (private and Tailscale address ranges blocked). No Docker socket, a read-only filesystem apart from its profile volume, no extra capabilities.
- **Separate helper.** Browsing runs as a sub-agent with only the browser and web tools; it returns a summary to the main agent, which treats it as data.
- **Actions need approval.** Reading and filling forms are allowed; submitting, sending, booking or posting creates an approval with a screenshot. YETI never pays.
- **Caps.** Each task has a step, time and cost limit; every step's screenshot goes into the command log.

## Coding sandbox

Coding jobs run in a fresh container per job on the AI box (they start once it arrives, so the K8 Plus isn't overloaded), built from a `yeti-sandbox` image with Node, Python, uv, git, the GitHub CLI, OpenCode, Claude Code and the pinned coding skills.

- **Network.** Outbound only through an allowlist proxy: package registries, GitHub and LiteLLM. No access to the home network.
- **Secrets.** None of the homelab's. A GitHub fine-grained token that can create new repositories and push to them; existing repositories only get pull requests.
- **Models.** OpenCode with `yeti-coder` first. After three failed test runs YETI asks Arnav whether to hand over to Claude Code, which runs unmodified on Arnav's own subscription, only when he taps the button.
- **Plan, then build.** Every coding job starts in OpenCode's `plan` agent, with file edits denied in its permissions, so it can read the repo but not change it. Its plan becomes the job's Kan tickets and is shown to Arnav. Only after he approves the plan does the `build` agent run, working through the tickets. A plan that changes much during the build goes back to him.
- **Previews.** A web app is started in a preview container and published at `<job>.preview.<domain>` through the Cloudflare Tunnel, behind Cloudflare Access (Arnav's email only).
- **Limits.** Each job has a wall-clock limit and a LiteLLM budget (`yeti-coding` key); the container is deleted when the job ends, keeping only the repo and logs.

## Approvals

Every `sensitive` tool call names what it touches (whose data, the shared house, the homelab), and the policy engine routes the approval to whoever owns that, following the PRD's "Who approves what" table.

- **Owner, not asker.** A person's own data: that person. Arnav's data, shared-house settings, the homelab and YETI itself: Arnav, unless he has granted that category to someone (`approval_grants`). People and access: Arnav only, over Tailscale.
- **Own device only.** The approval card goes to the approver's registered devices. Approving signs the approval ID with a device key: in the phone apps a key in the Secure Enclave (iOS) or StrongBox/TEE (Android) unlocked by Face ID or fingerprint; in the web app a passkey. Core checks the signature against `devices.approval_pubkey`, so a stolen session, a voice match or a Discord message can never approve.
- **Never by voice or chat.** Voice, Discord and Open WebUI can ask for risky things, but the approval always happens on a device.
- **Before the phone apps.** In Phase 0 the web app (Authentik sign-in plus a passkey) is the device.

## Conversations and memory

- **When a conversation ends.** Voice: after each reply YETI listens for 8 seconds without needing the wake word; the voice conversation closes after 5 minutes of silence. Text: a conversation stays open; a message after 6 hours of quiet starts a new one unless the person replies inside the old one; "new chat" (or the button) starts one any time.
- **No turn limit.** A conversation can run as long as it likes. What's limited is how much fits in one model call, so each call gets the system prompt, the person's profile and relevant memories, a rolling summary of the older turns, and the latest turns word for word up to a token budget per role. When the latest turns outgrow the budget, the oldest fold into the rolling summary. Budgets start small for the free tiers (about 4,000 tokens of history) and grow once local models run; the test set tunes them.
- **Memory when a conversation closes.** The `summarise` worker writes the conversation's summary (shown in the conversation list) and hands the conversation to **Hindsight** to pull out new facts about the person who was talking. Hindsight (vectorize-io/hindsight, MIT) is YETI's memory engine: it extracts facts, consolidates them over time and recalls them with vector, keyword, graph and time search plus a reranker.
  - **One bank per person and one for the house.** Recall only ever searches the asker's own bank and `house`. YETI's policy layer decides which banks a turn may use; Hindsight's metadata filters are never the privacy boundary.
  - **Arnav's memories are also notes in the vault**, in `YETI/Memory/`, and the vault is the record. When he edits or deletes one of those notes, the indexer updates or removes the matching memory in his bank. A fact that touches his own notes still becomes a proposal.
  - **Everyone else sees, edits and deletes their memories in the app.** These are kept in their Hindsight bank (this replaces `user_memories`).
  - **What isn't filed:** facts about someone else are never filed in another person's bank, and health or similar details are kept only when the person asks.
  - **Private data.** Conversations can hold anything, so Hindsight's model calls (extracting and consolidating facts) go only to `yeti-private` through LiteLLM, with their own `hindsight` key. Its embeddings and reranker run inside its own container. When the summariser retains a fact it tags it `personal` or `private` (health, money, location, anything the person called private). Recall gives a turn on a cloud role only `personal` facts; `private` facts are recalled only into a turn that is already on `yeti-private`.
  - **Locked down.** Hindsight runs on the K8 Plus with its own `hindsight` database in the shared Postgres, on the internal network only. It has no published port, its web UI and built-in MCP endpoint are off, and its secret and PII screening (Memory Defense) is on. YETI is its only client.
  - **The vault itself and household notes** stay documents that YETI indexes itself (`note_chunks`, `household_note_chunks`); they aren't run through Hindsight.
- **Picking up old conversations.** The conversation list is there from the start. Continuing an old conversation from any device, with its full context, comes after the AI box (P2), when long contexts run locally.

## Reminders and timers

- **Tools.** A `reminders` MCP server: `set_reminder`, `list_reminders`, `cancel_reminder`, `snooze_reminder`, `start_timer`, `cancel_timer`.
- **Triggers.** A time, a repeat rule (for example every second Tuesday), or a place: arriving at or leaving a zone (see Location).
- **Delivery.** Spoken in the room the person is in when it has a speaker and presence says they're there; otherwise a push notification with Snooze and Done. A timer set by voice rings in that room. Anything missed stays in the app.
- **For other people.** Shared-house reminders ("bins go out tomorrow") can be set by anyone for everyone. A personal reminder for someone else arrives as a request they accept.
- **Scheduling.** The reminder row is the one source of truth. A Procrastinate worker (`python -m yeti.worker`, its own process) runs a `tick` every second that claims each due reminder and timer with a compare-and-set before delivering it, so a retry, a restart or a second worker never delivers twice. Timers live in Valkey (a sorted set claimed with `ZREM`) for to-the-second accuracy; Valkey runs with `appendonly` in production so they survive a restart. The same worker runs the vault scan, closing idle conversations, the 90-day location purge and the 7-day removal purge.

## Location

- **Source.** The Home Assistant Companion app on each phone whose owner opts in (Arnav first), with zones for Home and Office plus any zone a place reminder needs. Home Assistant fires zone arrive and leave events; YETI gets them through its Home Assistant webhook.
- **What's kept.** Only arrive and leave events per zone (`location_events`), for 90 days, as `private` data. No GPS tracks.
- **Sharing, only by consent.** Each person decides in their own app who may see their location (`location_shares`, one direction per grant: Arnav sharing with Priya doesn't share Priya's with him). Granting is the person's own approval on their own device; withdrawing is one tap and takes effect at once. A viewer sees only the sharer's current zone and today's arrivals and departures since the grant, in the app's People view or by asking YETI. With no grant, YETI says it can't share that, and another person's location never reaches the model. Guests can't be granted. Location stays `private` data, so a shared location is still spoken aloud only when the viewer is alone, and in Discord it goes by DM.
- **It won't always work.** Geofences can be late by a few minutes or miss entirely: the phone is off or in Low Power Mode, location isn't set to Always, the signal is poor, or the zone is small. Zones are kept at 150 m or more, and office days use three signals: the office zone, the night-before answer, and the phone joining the home Wi-Fi (the Companion app reports it). If none settles the day by 19:00, YETI asks "Office today, sir?".

## Homelab alerts

- Sources today, all posting to Discord `#alerts` (each through its own webhook): Uptime Kuma (service monitors, the nightly Postgres backup check-in, and the heartbeat of the container checker), Scrutiny (SSD health), `container-check.sh` (every container on the box, every 2 minutes: stopped, crashed, never started or unhealthy, one message per change, after two failed checks in a row) and the health warnings of Radarr, Sonarr, Lidarr and Prowlarr. Diun posts image updates to `#updates`. Once YETI runs, each also posts to `POST /v1/webhooks/alerts/{source}` with its own secret: Uptime Kuma a Webhook notification; Diun its webhook notifier (`DIUN_NOTIF_WEBHOOK_ENDPOINT`, method POST, the secret in a header); Scrutiny Shoutrrr's generic webhook in `SCRUTINY_NOTIFY_URLS`; `container-check.sh` a second URL beside its Discord one (to add); the \*arr apps a Webhook connection. They keep posting to Discord as well.
- YETI turns each into one shape (source, service, severity, message), drops repeats within 30 minutes, and tells Arnav only: a push notification for anything down or critical, while image updates from Diun are gathered into one line of the morning brief.

## Connecting services

- **Where settings live.** Each connector's address and credentials come from YETI's `.env` (`YETI_<APP>_URL`, `YETI_<APP>_KEY`) or from the Services screen in Arnav's app. Values saved in the app are stored encrypted in `connector_configs` and win over `.env`; the screen shows which one is in use.
- **Discovery.** On request, YETI connects to every TCP port on the K8 Plus and the AI box (nothing else on the network) and recognises apps by their replies, using a catalogue of every app in the HomeLab repo. For each match it suggests connecting it, leaving it, or shows it's already connected.
- **Setup guide.** For each app the catalogue says where the key is (the steps from ENV-SETUP.md), the narrowest credential that works and what YETI will do with it. YETI tests the key with one read-only call, then saves it. Apps whose keys give full control (the \*arr apps) are connected the safe way instead, through Sherpa or the read-only proxy, and the guide says why.
- **Unknown apps.** Discovery connects only apps YETI already has a connector for. For anything else it says so and offers a coding job to write one, which Arnav approves.

## People and access

- Only Arnav adds or removes people and changes roles, approval grants or anyone's access, from the People screen in his app (Tailscale only, with Face ID).
- **Adding someone:** an Authentik invite, a role, optional grants, then they sign in, register their phone and, if they want, enrol their voice.
- **Removing someone:** their Authentik account is disabled, their devices and push tokens are dropped, their Discord link and voiceprint are deleted, and their memories and personal notes are deleted after 7 days (they get an export link first). Their command-log rows are anonymised and expire with the usual 90 days. Sherpa keeps their media under their name, so it stays ahead of Arnav's in the delete-first list.

## Safe retries

- Every write request from an app or bot carries an `Idempotency-Key`; core remembers keys for 24 hours in Postgres, written in the same transaction as the action, and returns the first result instead of acting twice.
- Every write tool call gets a key built from its turn and step, and MCP servers pass it on, so a retried "add milk" adds it once.
- A turn interrupted by a crash resumes from its last finished tool call instead of starting again.

## System prompts

`prompts/` holds one versioned file per role and agent. All of them are written in Phase 0 and run against the test set on every change, so they're ready the day the AI box arrives; where a model needs something special (for example Qwen's thinking switch), the file has a short section for that model. Drafts of every file (v0.1) are written; prompts/README.md lists the variables core fills in.

| Prompt | Used by | Covers |
| --- | --- | --- |
| `personality/composed.md (default) and personality/tired.md` | everything that speaks | voice, tone, "sir", reply length by channel |
| `main-agent.md` | `yeti-fast` | tool use, permissions, when to hand over to deep |
| `planner.md` | `yeti-deep` | splitting work into sub-agents, merging results |
| `sub-agent.md` | sub-agents | one scoped task, results returned as data |
| `private.md` | `yeti-private` | handling health, money and private notes |
| `coder.md` | `yeti-coder` in OpenCode | repo rules, tests, when to stop and ask |
| `writer.md` | `yeti-writer` | long-form writing, no tools |
| `vision.md` | `yeti-vision` | wardrobe tagging, reading screens and pages |
| `summariser.md` | `summarise` worker | conversation summaries, memory facts per person |
| `memory-check.md` | `index` worker | spotting contradictions, writing proposals |
| `skill-drafter.md` | `eval` worker | drafting new skills |
| `discord-triage.md` | Discord triage | whether to speak up or stay quiet |
| `browser.md` | browser helper | pages as data, actions become approvals |

## Security model

| Area | Rule |
| --- | --- |
| How the apps reach YETI | Arnav's devices over Tailscale. The girlfriend's and flatmates' apps use `yeti.<domain>` through the Cloudflare Tunnel; YETI checks every request's Authentik token. Admin and owner-only endpoints accept Tailscale addresses only. Cloudflare decrypts tunnel traffic at its edge, so it can see the household's requests; the tunnel hostname serves only the household API, rate-limited. |
| Sign-in | Authentik accounts with 2FA for everyone; no sign-up page. App tokens are short-lived, refreshed in the background. |
| Secrets | One `.env` per service, never in git; production values in Ansible Vault. Every secret that was in the old public repo gets replaced. |
| Tool tokens | Each connector gets its own narrowest token (see Connectors). No Docker socket, no Portainer, Authentik admin, Cloudflare or torrent client access. |
| Discord | Two bots with separate tokens, neither with Administrator. The YETI bot reads the server's channels and members are told so; private answers go only by DM; approvals never happen in Discord, only on the approver's own device. Sherpa reads no messages and has no delete code. |
| Prompt injection | Web pages, emails, notes and tool output are wrapped as untrusted data. Browsing runs as a separate helper with no home or vault tools. Sensitive actions always need an approval, whatever the model was told. |
| Approvals | Signed, single-use, expire after 10 minutes. Routed to whoever owns what the action touches and accepted only from that person's registered device (see Approvals). |
| Network | Tailscale access rules: the AI box can reach only LiteLLM, Postgres and Valkey on the K8 Plus; the browser and sandbox containers can't reach the home network at all. |
| Audit | The command log records every tool call with who asked; it can't be edited from the apps. |
| Backups | Backrest (restic) nightly: a dump of each database on the shared Postgres and of Immich's, the vault folder, Home Assistant and YETI config, to Google Drive plus a USB SSD; test restore monthly. |

## Observability and testing

**Watching it run.**

- YETI exports Prometheus metrics: turn latency by channel and stage, tool-call errors, model role used, approvals waiting.
- Grafana dashboards for YETI and for LiteLLM spend per key.
- Every turn keeps its trace in Postgres (`turns` and `tool_calls`): prompt size, model, tokens, timings. The app shows it per command.
- Healthchecks.io pings from the routine worker; a missed ping means routines stopped.

**Testing.**

- **Unit and contract tests** for the policy engine, identity resolver and each MCP server, with fake backends.
- **Test set (`evals/`)**: example requests in YAML (30 in Phase 0, 50+ by the first release), each with the person asking, the room and the expected tool calls or refusal. Run nightly and before every model change; results go to Grafana.
- **Fake home:** Home Assistant's Demo integration gives fake lights, switches and sensors, so home commands can be tested without hardware.
- **Fake data:** a demo Firefly account and a made-up Fitbit week until private data is handled by local models only.
- **Voice tests:** recorded WAV files of each household voice run through `yeti-stt` to check speaker ID accuracy.
- **CI:** GitHub Actions run lint, type checks, tests and image builds on every push; deploys go out over Tailscale.

## Repo layout

One monorepo, `KaalaAadmi/yeti` (private):

```
yeti/
  core/              Python service: API, agent, planner, sub-agents, policy, identity, routines, workers
    yeti/
      api/  agent/  planner/  policy/  identity/  memory/  notes/  routines/  skills/  voice/  connectors/
    migrations/      SQL migrations (Postgres)
    tests/
  mcp/               one folder per MCP server (home, vault, notes, calendar, lists, reminders, media, music, documents, recipes, downloads,
                     finance, health, transport, weather, web, homelab, github, notify, tesla,
                     wardrobe, image)
  voice/
    yeti-stt/        Wyoming service: Parakeet + voiceprints
    ha-integration/  custom_components/yeti_conversation
    wakeword/        Hey Yeti training config and model
  apps/
    mobile/          Expo app (iOS + Android)
    web/             Next.js app
    desktop/         Electron menu-bar app
  discord/           yeti-discord: the Discord bot, a client of core's app API like the apps
  packages/
    api-client/      TypeScript client generated from core's OpenAPI
    ui/              shared components, including the request-status orbs
  sandbox/           yeti-sandbox image, egress proxy config
  browser/           yeti-browser image (Chromium + Playwright MCP + noVNC), fenced network config
  skills/            built-in skills (copied to the vault on first run)
  evals/             test sets (YETI, coding) and runner
  deploy/            compose files for the K8 Plus and the AI box; LiteLLM, OmniRoute, llama-swap
                     and ComfyUI config
  prompts/           personality and system prompts
```

## Dev environment and releases

- **Dev now, on two laptops, through one private GitHub repo.** The **work laptop** is where code is written, and it is fake-only: no Tailscale, no homelab access and never any homelab credential, so `CONNECTORS_LIVE` stays empty for homelab services and every one of them is fake (public services that need no homelab access, Met Éireann and TFI, may run live there, with the TFI key in the test vault). `BW_*` point at a local test Vaultwarden on that laptop holding only test items, including the token of a separate "YETI Dev" bot that lives in a test Discord server with only Arnav in it, so the credential flow and the Discord bot run for real at work. Models go through a LiteLLM gateway on that laptop (`dev/litellm.yaml`: Groq for `yeti-fast` and `yeti-deep`, fake data only; `yeti-private` unmapped, so private turns get "can't do that"). The **personal laptop**, at home, pulls the latest code and tests end to end: Tailscale, the real Vaultwarden `YETI` collection, connectors listed in `CONNECTORS_LIVE` (read-only in development, except Home Assistant and email, which always goes to `DEV_EMAIL_TO`), and LiteLLM on the box with the `yeti-dev` key. Only `.env` differs between the two; code that works only with the homelab is a bug. Each machine has its own Postgres with pgvector (`yeti_dev`) and Valkey (database 1), Home Assistant's Demo integration and seeded fake users; answers from fake data say "(demo data)". Every coding session's report ends with a "test at home" list. A gitleaks pre-commit hook keeps secrets out of the repo. Scrutiny and Prometheus have no port on the box, so they are fake from both laptops. When the household starts relying on YETI, production runs as the `yeti` compose project on the box (on the `homelab` and `db` networks, with `host.docker.internal`), with every connector live, and dev moves to a `yeti-dev` project on a VM or the AI box.
- **Migrations.** Plain SQL files in `core/migrations/`, applied with dbmate when core starts.
- **iPhones.** EAS internal distribution: each household iPhone is registered once (`eas device:create`), and the ad hoc build installs from a link. JavaScript-only changes ship through EAS Update without reinstalling; native changes, or a newly registered iPhone, need a new build. Apple allows up to 100 iPhones per app, and the builds stop opening if the Apple Developer membership lapses.
- **Android.** An APK from the same EAS internal build, installed from the link.
- **Laptop app.** Built last, and never installed on the IBM work laptop.

# App flows

## Voice command: from wake word to reply

Example: a flatmate in the living room says "Hey Yeti, turn off the lights".

1. The Voice PE hears "Hey Yeti", lights its ring and streams audio to Home Assistant until the speaker stops talking.
2. `yeti-stt` returns the transcript and a speaker match (a flatmate, confidence 0.82) and stores the match under the pipeline run ID.
3. `yeti_conversation` sends the text, the Voice PE's area (living room) and the run ID to YETI.
4. YETI resolves the person and their level: Flatmate. Room presence says they aren't alone.
5. The agent picks `home.lights_off(area=living_room)`. The policy check passes: shared lights are allowed for flatmates, risk level `write`.
6. The Home Assistant tool turns the lights off; the command log records the turn.
7. YETI replies "Done. Darkness, at last." Kokoro speaks it on the Voice PE.

**If the request isn't allowed** (for example the flatmate asks for Arnav's calendar), YETI says it can't help with that and logs the refusal.

**If the request is sensitive** (for example Arnav asks YETI to send a message), YETI says "Approval sent to your phone, sir" and the turn waits for the approval (see Approvals).

**Text channels** (apps, Discord, Open WebUI) skip steps 1–3: the person comes from their sign-in, and the reply goes back as a message, with detail cards where useful.

## Wake detection

*Diagram: Up means 15 minutes out of bed; re-waking happens only on office days (Wake detection · 5 states)*

On a home day, Back asleep simply waits until Arnav gets up again. The state lives in Valkey, every change is logged, and each morning's outcome is checked against Fitbit's sleep data to tune the thresholds.

**Before the sensors arrive (Phase 0, milestone 10).** The same five states run on the signals the phone already gives through the Home Assistant Companion app: charging stopped, Sleep Focus off, and the home Wi-Fi. A reply such as "I'm up", or the first message of the day in any channel, also counts. Stirring becomes Up after 15 minutes without the phone going back on charge or Sleep Focus coming back on. If that happens within 90 minutes of Up, the state is Back asleep. Bed, radar and ensuite signals plug into the same machine later. Office days may also be marked off (leave or a bank holiday): an off day isn't counted and isn't asked about.

**The five states, in words** (the diagram above shows the same, so this text exports with the spec): `asleep`, `stirring`, `up`, `back_asleep` and `rewake`.

- **Into `stirring`:** from `asleep` or `back_asleep`, when charging stops or Sleep Focus goes off.
- **Straight to `up`:** when the person says they're up, or sends their first message of the day.
- **Into `back_asleep`:** within 90 minutes of `up`, if the phone goes back on charge or Sleep Focus comes back on.
- **Into `rewake`** (office days only): if the person isn't `up` by leave-by minus 30 minutes. A voice prompt comes later; until then it's a notice.
- **When it listens:** only in a morning window, by default 05:00 to 12:00. Signals outside it are ignored, so a late-night message never starts tomorrow's brief.
- **Away from home** isn't a wake state. Signals still count anywhere. Location (the Home zone) decides only whether leave-by uses the home commute and whether the leave reminders go out.

## Morning and office-day flow

**The night before (around 21:30).**

1. YETI checks tomorrow's calendar and this week's office count (3 days a week, tracked by the office geofence).
2. It asks "Office or home tomorrow, sir?": by voice if Arnav is home and awake, otherwise as an app notification with two buttons.
3. The answer sets tomorrow's plan: office days get a target arrival of 10:15 for the 10:30 meeting.

**The morning.**

1. The wake state machine (diagram above) decides when Arnav is actually up.
2. On "Up", YETI gives the morning brief if he's alone (quiet mode otherwise): Met Éireann weather, today's shared calendar, news headlines if enabled, and on office days the leave-by time.
3. **Leave-by time** = target arrival minus the live journey (Luas then bus to Damastown, from TFI real-time data and Home Assistant's transit travel time), minus a 5-minute buffer. Getting ready is assumed to take 60 minutes after waking.
4. **Running late:** if wake-up plus 60 minutes plus the journey misses 10:15, YETI recalculates and asks: "Go in and join the 10:30 from the bus, or work from home?" Working from home updates the week's office count.
5. Reminders at leave-by minus 10 minutes and at leave-by, by voice at home or as a notification if he's already moving.
6. Arriving inside the office geofence marks the day as an office day.

## Approvals: how sensitive actions get confirmed

1. A tool call marked `sensitive` (send a message, submit a form, delete data, unlock, spend, change a setting, start a coding job) pauses the turn.
2. YETI stores the pending action with its exact inputs, a plain-English summary and, for browser actions, a screenshot.
3. A push notification goes to whoever owns what the action touches (see Who approves what in the PRD): the person themselves for their own data; Arnav for his data, the shared house and the homelab, or whoever he has granted that category.
4. The approval card shows the summary and Approve / Reject. Approving signs the request with a key that lives only on that phone and unlocks with Face ID; the web app uses a passkey. An approval from any other device, or by voice or chat, is refused.
5. On approval YETI runs exactly the stored action (no re-planning), logs who approved it, and continues the turn; spoken follow-up only if the person is still in the room.
6. After 10 minutes the approval expires and YETI says so the next time the person talks to it.

## Coding job: idea to deployed preview

1. Arnav describes an idea in the app or by voice ("Build me a tracker for my HYROX splits").
2. YETI turns it into a brief and asks clarifying questions in the app (stack, must-haves, where it should run). The brief is saved to the vault under `Projects/`.
3. Starting the job is a `sensitive` action: Arnav approves it, with the time limit and budget shown.
4. The sandbox container starts; OpenCode with `yeti-coder` writes the code, runs tests and commits to a new private GitHub repo. Progress streams to the app's job screen.
5. After three failed test runs, YETI pauses and asks whether to hand over to Claude Code. Claude Code continues only if Arnav taps the button.
6. When tests pass, a web app gets a preview container at `<job>.preview.<domain>` behind Cloudflare Access.
7. YETI sends a notification with the repo link, the preview link and a short summary; the sandbox is deleted.

## Skill and memory proposals

Both arrive in the app's Proposals inbox and work the same way.

1. **Something triggers a proposal:**
   - a note changed and now contradicts a YETI memory or another note (memory)
   - a repeated procedure in the command log, or a task that took many attempts (skill)
   - Arnav says "remember that..." about a note he owns (memory)
2. YETI writes the proposal to `YETI/Proposals/` with the change as a diff, why it thinks so, and its sources. For a skill it also attaches the dry-run result.
3. The app shows a card: the diff, the reason, Approve / Edit / Reject.
4. **Approve:** YETI applies the change, notes it in `YETI/Changelog.md` and re-indexes the note. **Edit:** opens the note in Obsidian. **Reject:** YETI records the rejection so it doesn't propose the same thing again.
5. Instruction-only skills that use only read tools skip the card and switch on directly; Arnav gets a notification instead.

## Request with parallel sub-agents

Example: Arnav types "Plan my week".

1. The request appears in Chat with a queued orb, then thinking.
2. The planner splits it into calendar, commute, weather and gym parts and starts four sub-agents on `yeti-fast` (local once the AI box is running).
3. Each sub-agent shows as its own row with its own orb: searching, using tools, done.
4. If a part fails locally, it retries once, then falls back to cloud if its data class allows; the row says which model answered. A private part (the gym plan from Fitbit) never falls back: it waits, or reports that it couldn't finish.
5. The main agent merges the results and writes the reply (writing, then done). The request and its sub-agents stay in History.

## Adding a note

1. Anyone says "Hey Yeti, note that the boiler service is on 3 March", or types it in the Notes screen.
2. YETI asks "Just for you, or for the house?" unless the person already said. The default is personal.
3. Personal notes are visible only to their author; shared notes appear in everyone's Notes screen.
4. "What did I note about the boiler?" searches the person's own notes and the shared ones, nobody else's.

Guests (unknown voices) can't add notes.

## Raising the budget

1. At 80% of the monthly cloud cap Arnav gets a notification. At 100%, cloud fallback stops and YETI stays on local and free models.
2. The Usage screen offers **Raise this month** (a one-off amount that resets on the 1st) or **Change monthly cap** (permanent).
3. Either needs Face ID. YETI updates the LiteLLM budget and records the change in `budget_changes`.

## Wardrobe

1. Arnav photographs each item on its own, with nobody wearing it, in the Wardrobe screen. The photo goes to his Immich album "Clothes", which his Wardrobe Engine on the K8 Plus already reads.
2. The Wardrobe Engine tags it (type, colour, season, formality) through its own LiteLLM routes. Arnav can correct a tag in the app.
3. YETI asks the Wardrobe Engine for an outfit whenever Arnav asks ("what should I wear tonight?"), and on its own: in the morning brief on office days, and before calendar events that call for one (a dinner, a wedding, an interview), the evening before or that morning. The request carries the weather, the event and what he's worn recently; "wore this" updates the log. Each of these can be switched off in the Wardrobe screen.
4. A photo of something in a shop gets a buy-or-skip verdict against what he already owns.

The Wardrobe Engine stays its own service: YETI calls its API through the `wardrobe` tool server and doesn't copy its logic. Tagging and outfits use the Engine's own LiteLLM routes.

## Lights, colours and routines

Example: Arnav types "make my room warm orange at 30%", then "do that every night at 10:30 and switch it off at midnight".

1. The Tapo L530 in his room is in Home Assistant through the TP-Link Smart Home integration and exposed to Assist, in his private area.
2. YETI calls `home.light_set` (brightness, colour or white temperature, transition) through Home Assistant's light intent. The reply carries a small light card that opens the light's own screen.
3. The second message becomes a routine proposal in Chat: when, what, and "only if I'm home". It touches only his room, so tapping Save with Face ID is the approval.
4. A routine that touches shared rooms or devices (for example "vacuum when the last person leaves") goes to Approvals for Arnav, or for whoever he has granted house routines.
5. Routines run on YETI's own scheduler. Triggers: a time, sunrise or sunset, arriving or leaving a zone, the wake state reaching up, minutes before leave-by, minutes before a calendar event. Each run is logged in History. If YETI is down, the routine is skipped and listed when it's back; Home Assistant's own automations keep running.
6. The light's screen in both apps has on/off, brightness, colour swatches, a warm-to-cool slider and "make a routine with this light". Flatmates see only lights they may control; nobody sees a private room's light unless it is shared with them.

## Tesla before the car

The Home screen shows a Tesla card saying "Not connected yet", and asking YETI about the car gets "No car connected yet, sir." Once Teslemetry is set up in Home Assistant, the same card and tools start working with no app update.

## Media requests

Example: a flatmate types `/anime frieren` in `#requests`.

1. Sherpa checks they have the Household role, searches Seerr and shows up to 10 results in a menu only they can see.
2. They pick one; the card shows the poster, year and summary. Anything already here or already requested says so, with who asked.
3. They press Request. Sherpa sends it to Seerr (anime goes to Sonarr's anime folder), approves it if Seerr held it, records the flatmate as the requester and posts "Sam requested Frieren (anime)" in the channel.
4. Every 15 minutes Sherpa checks status and size. Once it's on disk, Sherpa posts in `#now-available` and mentions them.
5. Asking YETI instead ("YETI, get Project Hail Mary as an audiobook") ends the same way: YETI calls Sherpa with them as the requester, so it's the same record and the same post.

**Running low on space.** Arnav runs `/space` or asks YETI "what can I delete?": free space, each person's total, and a delete-first list of other people's items, oldest first, his own last. He deletes in the app itself; Sherpa marks the item deleted on its next check and stops counting it.

## YETI on Discord before the apps

Example: Arnav writes in `#yeti`: "turn off the living room lights at 11".

1. `yeti-discord` sends the turn to core's app API as Arnav (his Discord ID maps to his user).
2. A status message appears and is edited as YETI works (thinking, then each sub-agent), then becomes the answer.
3. A sensitive action, such as restarting a service, sends an approval card to Arnav's own device: the web app (with a passkey) until the phone apps ship, then his phone. Discord shows that it's waiting, then the result.
4. In shared channels YETI speaks only when asked or when it's confident it can help. Private answers go by DM.
5. When the apps ship, these conversations show in the app's history; Discord stays as a fallback.

## Linking a Discord account

1. A flatmate types `/link` in the server. The YETI bot shows the household's names; they pick theirs.
2. A link request appears in that person's YETI app (the web app until the phone apps ship): "Link Discord account sam#1234 to you?"
3. They approve on their own device. The bot confirms, and from then on YETI answers them with their own permissions.
4. Picking someone else's name does nothing without that person's approval; one pending request per Discord account, and three refusals block it.

## Reminders and timers

Example: Arnav says "Yeti, remind me to call Mum when I get home".

1. YETI sets a place reminder on his Home zone and confirms: "When you're home, sir."
2. His phone enters the Home zone; Home Assistant tells YETI.
3. If presence puts him in his room, YETI says it out loud; otherwise it's a push notification with Snooze and Done.
4. A timer ("Yeti, ten minutes for the pasta") rings in the room where it was set; a repeating reminder ("every Sunday, water the plants") schedules its next run once delivered.

## Connecting a service

1. Arnav opens Services in his app and taps Scan. YETI checks every port on the K8 Plus and the AI box and lists what it recognises: "Found Firefly III on port 1212. Connect it?"
2. He taps Connect. YETI shows where the key is ("Firefly → Profile → OAuth → Personal Access Token"), what it will do with it (read-only spending summaries) and a field to paste it.
3. YETI tests the key with one read-only call and saves it encrypted; the service shows as connected, with "from the app" or "from .env" next to it.
4. For apps whose keys can do everything (Radarr, Sonarr), YETI explains that it connects through Sherpa or the read-only proxy instead.

## Someone moves in or out

1. Only Arnav can do this, from People in his app (Face ID, over Tailscale).
2. Moving in: he adds the person and their role; he gets a one-use invite link and QR code (People → Add someone, on the phone or the web, valid 24 hours); they open it, set up their sign-in, register their phone and agree to the terms (logging, and optionally voice).
3. Moving out: he removes them. Their sign-in stops at once; their devices, Discord link and voiceprint are deleted; they get an export link, and their memories and personal notes are deleted 7 days later.

Core makes the Authentik invitation through Authentik's API, with a service account that may only create and delete invitations. It is not an Authentik admin. Check at build time that Authentik's permissions allow exactly that; if they don't, the invite step stays manual and the app says so. Nothing about adding or removing people needs a terminal.

## Starting the vacuum while you're out

Example: Arnav is on the bus home, opens the YETI app and taps Vacuum.

1. The app reaches YETI from anywhere: over Tailscale for Arnav, through the Cloudflare Tunnel for everyone else.
2. YETI checks presence. If someone is home, it asks first: "Sam is in, sir. Start anyway?"
3. YETI tells Home Assistant to start the Dreame X50, either the whole flat or one room ("just the kitchen"). Flatmates can start shared rooms only; a bedroom needs its owner.
4. The app shows progress; when the robot docks, a notification says it's done and how much it cleaned. Errors (stuck, bin full, mop tank empty) come through as notifications too.
5. A routine can do this by itself: "clean when the last person leaves", using the zone events from everyone who shares location.

**The vacuum card, no typing.** The Home tab has a Vacuum card:

- **Clean whole home**: one tap.
- **Choose rooms**: tap to open a list of the rooms from the robot's own map (kitchen, living room, hallway, bathroom and the bedrooms the person may clean). Tick one or several, then Start. The rooms are cleaned in the order ticked.
- **Options** (folded away): vacuum, mop or both; one or two passes.
- **Saved sets**: "After dinner" = kitchen + living room, one tap next time. YETI suggests saving a set once the same rooms are picked three times.
- While it runs, the card shows the room it's in, progress, and Pause, Stop and Send home.
- The same actions work by voice ("Yeti, vacuum the kitchen and the hallway", "Yeti, clean the whole flat") and from a home-screen widget or Siri shortcut on the phone ("Clean whole home", plus each saved set).

## App screens

The iOS and Android apps share one Expo codebase; the web app reuses the same screens. What each person sees depends on their permission level.

| Screen | What it shows | Who sees it |
| --- | --- | --- |
| Chat | Conversation with YETI by text or push-to-talk; live request status with an orb per request and per sub-agent; detail cards (weather, journey, film results) | Everyone |
| Today | Morning brief, leave-by time, office-week count, reminders, shopping list | Everyone (own items; office and brief for Arnav) |
| Approvals | Waiting approvals with summary, screenshot and Approve / Reject | Everyone (their own); Arnav sees all |
| Proposals | Memory and skill proposals with diffs | Arnav |
| Home | Rooms and devices the person may control, with a screen per light (brightness, colour, white); scenes; vacuum; the Tesla card ("Not connected yet" until the car is bought) | Everyone (by level); Tesla for Arnav |
| Lists | Shared house shopping list and personal lists | Everyone |
| Notes | Personal notes and shared house notes | Everyone (only their own personal notes) |
| Wardrobe | Items, today's outfit, shopping verdicts, adding an item from the camera, and when to suggest outfits (office days, before events, every morning) | Arnav |
| Jobs | Coding, browsing, image and video jobs: progress, logs, live browser view, preview links | Arnav |
| History | Own command log with each request's final status and sub-agents; Arnav sees everyone's, with filters | Everyone |
| Usage | Cloud spend by key, share of runs handled locally, model roles used, budget alerts; raise this month's cap or change it permanently (Face ID) | Arnav |
| Settings | Voice enrolment, notification preferences, quiet mode, skills on/off, connected accounts | Everyone (own); system settings for Arnav |
| People | Everyone in the flat with role, devices and Discord link; approval grants; Add someone (one-use invite link and QR code); Remove someone | Arnav |
| Routines | Routines with on/off and an editor (when, what, only if); house routines waiting for approval | Everyone (own); house routines for Arnav and whoever he grants |
| Reminders, Memory, Media, Music | Reminders and timers; what YETI remembers, with Forget; media requests and their state; now playing and which speaker | Everyone (own) |
| Services | Scan the boxes for apps, connect one by pasting its key, see what is connected and how | Arnav |
| System | Health of the K8 Plus and the AI box, disks, internet, backups; restart an allowlisted service (approved); updates waiting, marked as maintenance | Arnav |

Every screen above exists in both the phone app and the web app. The designs are the Figma file "YETI – App & Web UI" (web) and the Design canvas "YETI – iOS app" (phone, plus the web screens added after Figma's limit), written up in `docs/design/DESIGN.md`.

**Laptop app (Electron, P0):** a menu-bar window with chat, request status, approvals and a quick-capture box that saves to the vault's `Inbox/`. Screen awareness (the camera-notch, Control+Option assistant) is built into this app now, but tested only on screens with nothing private until `yeti-vision` runs locally.

# Data model

## Where data lives and conventions

| Store | Holds | Rebuildable? |
| --- | --- | --- |
| Obsidian vault (Markdown, via livesync-bridge) | Arnav's knowledge: people, projects, YETI's memories, skills, proposals, journal | Source of truth; backed up and in git |
| Shared Postgres 17 + pgvector, database `yeti` | Users, command log, request status and sub-agent runs, approvals, routines, lists, jobs, household notes, wardrobe, budget changes, the vault index | Index tables can be rebuilt from the vault; the rest is backed up nightly |
| Same Postgres server, other databases | `authentik`, `miniflux`, `speedtest`, `litellm` (spend per key, model logs), `nextcloud`, `firefly`; one login each | Managed by each app; dumped nightly, one dump per database |
| Immich's own Postgres | Photo metadata, faces, search vectors | Managed by Immich; dumped nightly |
| CouchDB | LiveSync's copy of the vault | Yes, from any synced device |
| Valkey | Live state: presence, wake state, voice hand-off, request status, recent conversation, events to the apps | No; short-lived, safe to lose |

**Conventions.**

- IDs are `uuid`, made by YETI: uuid4 for now (Python 3.13 has no UUIDv7), UUIDv7 later in the same columns with no migration; all times are `timestamptz` in UTC.
- Enums are `text` with `CHECK` constraints, so adding a value is a one-line migration.
- Migrations live in `core/migrations` (plain SQL, applied with dbmate); a new file for every change, never an edited old one.
- Connector tokens are encrypted at rest with a key from the environment, never stored in plain text.
- Command log retention: `turns` and `tool_calls` older than 90 days are deleted nightly by a Procrastinate task. No audio is ever stored.
- The embedding size (1024) matches Qwen3-Embedding-0.6B; changing models means re-embedding `note_chunks` and `household_note_chunks`.
- Each app has its own database and login on the shared server; YETI's login can reach only `yeti`.
- YETI's app login doesn't own the tables, so row-level security on household notes applies to it as well as to the API checks.

## Postgres schema

```sql
CREATE EXTENSION IF NOT EXISTS vector;

-- People and devices --------------------------------------------------
CREATE TABLE users (
  id            uuid PRIMARY KEY,
  display_name  text NOT NULL,
  role          text NOT NULL CHECK (role IN ('owner','partner','flatmate','guest')),
  authentik_sub text UNIQUE,
  discord_id    text UNIQUE,
  timezone      text NOT NULL DEFAULT 'Europe/Dublin',
  quiet_mode    boolean NOT NULL DEFAULT false,
  voice_consent_at timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE voiceprints (
  id         uuid PRIMARY KEY,
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  embedding  vector(192) NOT NULL,          -- ECAPA-TDNN speaker embedding, never audio
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE devices (
  id         uuid PRIMARY KEY,
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  platform   text NOT NULL CHECK (platform IN ('ios','android','web','desktop')),
  push_token text,
  last_seen  timestamptz
);

CREATE TABLE rooms (
  id         uuid PRIMARY KEY,
  ha_area_id text UNIQUE NOT NULL,
  name       text NOT NULL,
  private_to uuid REFERENCES users        -- e.g. Arnav's bedroom
);

-- Command log ----------------------------------------------------------
CREATE TABLE conversations (
  id         uuid PRIMARY KEY,
  user_id    uuid REFERENCES users,
  channel    text NOT NULL CHECK (channel IN ('voice','ios','android','web','desktop','discord','openwebui','routine')),
  started_at timestamptz NOT NULL DEFAULT now(),
  last_at    timestamptz NOT NULL DEFAULT now(),
  summary    text
);

CREATE TABLE turns (
  id              uuid PRIMARY KEY,
  conversation_id uuid NOT NULL REFERENCES conversations ON DELETE CASCADE,
  user_id         uuid REFERENCES users,       -- null = guest
  channel         text NOT NULL,
  room_id         uuid REFERENCES rooms,
  speaker_confidence real,
  input_text      text NOT NULL,
  intent          text,
  reply_text      text,
  model_role      text,                        -- yeti-fast, yeti-deep, ...
  data_class      text CHECK (data_class IN ('public','personal','private')),
  status          text NOT NULL CHECK (status IN ('ok','refused','awaiting_approval','error')),
  timings_ms      jsonb,                       -- {stt, agent, tools, tts}
  tokens_in       int,
  tokens_out      int,
  cost_eur        numeric(10,5) DEFAULT 0,
  prompt_versions jsonb,                       -- 8-character hash of each prompt file the turn used
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX turns_user_time ON turns (user_id, created_at DESC);

CREATE TABLE approvals (
  id           uuid PRIMARY KEY,
  turn_id      uuid NOT NULL REFERENCES turns ON DELETE CASCADE,
  requested_by uuid REFERENCES users,
  summary      text NOT NULL,
  action       jsonb NOT NULL,                 -- exact server, tool and inputs to run
  screenshot   text,                           -- path in object storage, browser actions only
  status       text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','expired')),
  expires_at   timestamptz NOT NULL,
  decided_by   uuid REFERENCES users,
  decided_at   timestamptz
);

CREATE TABLE tool_calls (
  id          uuid PRIMARY KEY,
  turn_id     uuid NOT NULL REFERENCES turns ON DELETE CASCADE,
  server      text NOT NULL,                   -- MCP server, e.g. home
  tool        text NOT NULL,                   -- e.g. lights_off
  risk        text NOT NULL CHECK (risk IN ('read','write','sensitive','forbidden')),
  input       jsonb,
  result      text NOT NULL CHECK (result IN ('ok','denied','error','pending_approval')),
  output_summary text,
  duration_ms int,
  approval_id uuid REFERENCES approvals,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- Vault index (rebuildable) --------------------------------------------
CREATE TABLE notes (
  id           uuid PRIMARY KEY,
  path         text UNIQUE NOT NULL,           -- e.g. People/Mum.md
  title        text,
  type         text,                           -- person, project, place, memory, skill ...
  private      boolean NOT NULL DEFAULT false,
  front_matter jsonb,
  content_hash text NOT NULL,
  updated_at   timestamptz NOT NULL
);

CREATE TABLE note_chunks (
  id        uuid PRIMARY KEY,
  note_id   uuid NOT NULL REFERENCES notes ON DELETE CASCADE,
  ordinal   int NOT NULL,
  text      text NOT NULL,
  embedding vector(1024) NOT NULL,
  tsv       tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED
);
CREATE INDEX note_chunks_vec ON note_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX note_chunks_tsv ON note_chunks USING gin (tsv);

CREATE TABLE note_links (
  from_note   uuid NOT NULL REFERENCES notes ON DELETE CASCADE,
  target_path text NOT NULL,                   -- may point at a note that doesn't exist yet
  PRIMARY KEY (from_note, target_path)
);

CREATE TABLE entities (
  id      uuid PRIMARY KEY,
  kind    text NOT NULL,
  name    text NOT NULL,
  aliases text[] NOT NULL DEFAULT '{}',
  UNIQUE (kind, name)
);
CREATE TABLE note_entities (
  note_id   uuid REFERENCES notes ON DELETE CASCADE,
  entity_id uuid REFERENCES entities ON DELETE CASCADE,
  PRIMARY KEY (note_id, entity_id)
);

-- Proposals and skills -------------------------------------------------
CREATE TABLE proposals (
  id          uuid PRIMARY KEY,
  kind        text NOT NULL CHECK (kind IN ('memory','skill')),
  target_path text NOT NULL,
  diff        text NOT NULL,
  reason      text NOT NULL,
  sources     jsonb,
  fingerprint text NOT NULL,                   -- stops a rejected proposal coming back
  status      text NOT NULL DEFAULT 'open' CHECK (status IN ('open','approved','rejected')),
  created_at  timestamptz NOT NULL DEFAULT now(),
  decided_at  timestamptz
);
CREATE UNIQUE INDEX proposals_fp ON proposals (fingerprint) WHERE status <> 'open';

CREATE TABLE skills (
  id            uuid PRIMARY KEY,
  name          text UNIQUE NOT NULL,
  path          text NOT NULL,                 -- YETI/Skills/<name>/SKILL.md
  description   text NOT NULL,
  tools         text[] NOT NULL DEFAULT '{}',
  data_class    text NOT NULL DEFAULT 'personal',
  origin        text NOT NULL CHECK (origin IN ('builtin','yeti','external')),
  pinned_commit text,                          -- external skills
  status        text NOT NULL CHECK (status IN ('draft','active','disabled')),
  auto_approved boolean NOT NULL DEFAULT false,
  updated_at    timestamptz NOT NULL DEFAULT now()
);

-- Routines and daily life ----------------------------------------------
CREATE TABLE routines (
  id       uuid PRIMARY KEY,
  name     text UNIQUE NOT NULL,              -- morning_brief, night_checkin, ...
  user_id  uuid REFERENCES users,
  schedule text,                              -- cron, or null if event-driven
  enabled  boolean NOT NULL DEFAULT true,
  config   jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE routine_runs (
  id          uuid PRIMARY KEY,
  routine_id  uuid NOT NULL REFERENCES routines ON DELETE CASCADE,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  status      text NOT NULL CHECK (status IN ('running','ok','skipped','error')),
  output      jsonb
);

CREATE TABLE state_transitions (                -- wake and office-day state machines
  id         uuid PRIMARY KEY,
  machine    text NOT NULL CHECK (machine IN ('wake','office_day')),
  user_id    uuid NOT NULL REFERENCES users,
  from_state text,
  to_state   text NOT NULL,
  reason     jsonb,                           -- which signals fired
  at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE office_days (
  user_id uuid REFERENCES users,
  day     date,
  planned text CHECK (planned IN ('office','home')),
  actual  text CHECK (actual IN ('office','home')),
  PRIMARY KEY (user_id, day)
);

CREATE TABLE lists (
  id       uuid PRIMARY KEY,
  name     text NOT NULL,
  shared   boolean NOT NULL,
  owner_id uuid REFERENCES users              -- null when shared
);
CREATE TABLE list_items (
  id         uuid PRIMARY KEY,
  list_id    uuid NOT NULL REFERENCES lists ON DELETE CASCADE,
  text       text NOT NULL,
  added_by   uuid REFERENCES users,
  done       boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Long jobs ------------------------------------------------------------
CREATE TABLE jobs (
  id          uuid PRIMARY KEY,
  kind        text NOT NULL CHECK (kind IN ('coding','browser','research')),
  user_id     uuid NOT NULL REFERENCES users,
  brief       text NOT NULL,
  status      text NOT NULL CHECK (status IN ('queued','running','waiting','done','failed','cancelled')),
  engine      text,                           -- opencode, claude-code, playwright
  budget_eur  numeric(8,2),
  spent_eur   numeric(8,2) DEFAULT 0,
  repo_url    text,
  preview_url text,
  started_at  timestamptz,
  finished_at timestamptz
);
CREATE TABLE job_events (
  id      bigserial PRIMARY KEY,
  job_id  uuid NOT NULL REFERENCES jobs ON DELETE CASCADE,
  at      timestamptz NOT NULL DEFAULT now(),
  kind    text NOT NULL,                      -- log, test_run, screenshot, handoff, done
  message text
);

-- Connectors and evals -------------------------------------------------
CREATE TABLE connector_accounts (
  id         uuid PRIMARY KEY,
  user_id    uuid REFERENCES users,
  provider   text NOT NULL,                   -- google, github, firefly, ...
  scopes     text[] NOT NULL,
  token_enc  bytea NOT NULL,                  -- encrypted at rest
  expires_at timestamptz,
  UNIQUE (user_id, provider)
);

CREATE TABLE eval_runs (
  id         uuid PRIMARY KEY,
  roles      jsonb NOT NULL,                  -- which model each role pointed at (groups run are in details)
  passed     int NOT NULL,
  total      int NOT NULL,
  details    jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
```

## Schema additions

Request status, sub-agents, household notes, budget changes and wardrobe, on top of the schema above.

```sql
-- Request status and parallel sub-agents
ALTER TABLE turns
  ADD COLUMN live_status text NOT NULL DEFAULT 'queued'   -- turns.status stays the outcome
    CHECK (live_status IN ('queued','thinking','searching','using_tools',
                           'waiting_approval','writing','done','failed'));

CREATE TABLE agent_runs (
  id              uuid PRIMARY KEY,
  turn_id         uuid NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
  parent_run_id   uuid REFERENCES agent_runs(id) ON DELETE CASCADE,  -- NULL = main agent
  task            text NOT NULL,          -- what this sub-agent was asked to do
  role            text NOT NULL,          -- yeti-fast, yeti-deep, ...
  model           text,                   -- the model that actually answered
  ran_local       boolean,                -- false when LiteLLM fell back to cloud
  fallback_reason text CHECK (fallback_reason IN ('error','timeout','failed_checks')),
  data_class      text NOT NULL CHECK (data_class IN ('public','personal','private')),
  status          text NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued','thinking','searching','using_tools',
                      'waiting_approval','writing','done','failed')),
  tokens_in       integer,
  tokens_out      integer,
  cost_eur        numeric(10,4),
  started_at      timestamptz,
  finished_at     timestamptz
);
CREATE INDEX ON agent_runs (turn_id);

-- Household notes, kept apart from Arnav's vault
CREATE TABLE household_notes (
  id          uuid PRIMARY KEY,
  author_id   uuid NOT NULL REFERENCES users(id),
  scope       text NOT NULL CHECK (scope IN ('personal','shared')),
  title       text,
  body        text NOT NULL,              -- Markdown
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  deleted_at  timestamptz
);
CREATE INDEX ON household_notes (author_id, scope);

CREATE TABLE household_note_chunks (
  id         uuid PRIMARY KEY,
  note_id    uuid NOT NULL REFERENCES household_notes(id) ON DELETE CASCADE,
  author_id  uuid NOT NULL,               -- copied for row-level security
  scope      text NOT NULL,
  content    text NOT NULL,
  embedding  vector(1024) NOT NULL
);
CREATE INDEX ON household_note_chunks USING hnsw (embedding vector_cosine_ops);

-- Personal notes: author only. Shared notes: everyone.
-- YETI sets yeti.user_id per request with SET LOCAL.
ALTER TABLE household_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE household_notes FORCE ROW LEVEL SECURITY;
CREATE POLICY notes_visible ON household_notes
  USING (scope = 'shared' OR author_id = current_setting('yeti.user_id')::uuid);
ALTER TABLE household_note_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE household_note_chunks FORCE ROW LEVEL SECURITY;
CREATE POLICY chunks_visible ON household_note_chunks
  USING (scope = 'shared' OR author_id = current_setting('yeti.user_id')::uuid);

-- Budget changes from the Usage screen
CREATE TABLE budget_changes (
  id            uuid PRIMARY KEY,
  changed_by    uuid NOT NULL REFERENCES users(id),
  litellm_key   text NOT NULL,            -- yeti-core, yeti-coding, shotlisted, suggestarr
  kind          text NOT NULL CHECK (kind IN ('this_month','permanent')),
  old_cap_eur   numeric(10,2) NOT NULL,
  new_cap_eur   numeric(10,2) NOT NULL,
  applies_until date,                     -- last day of the month for this_month
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- Wardrobe
CREATE TABLE wardrobe_items (
  id          uuid PRIMARY KEY,
  owner_id    uuid NOT NULL REFERENCES users(id),
  photo_path  text NOT NULL,              -- file on the K8 Plus, not in the vault
  kind        text,
  colour      text,
  season      text,
  formality   text,
  tags        jsonb NOT NULL DEFAULT '{}',
  tagged_by   text,                       -- model that tagged it
  created_at  timestamptz NOT NULL DEFAULT now(),
  retired_at  timestamptz
);

CREATE TABLE outfit_log (
  id         uuid PRIMARY KEY,
  owner_id   uuid NOT NULL REFERENCES users(id),
  worn_on    date NOT NULL,
  item_ids   uuid[] NOT NULL,
  suggested  boolean NOT NULL DEFAULT false  -- true if YETI proposed this outfit
);
CREATE INDEX ON outfit_log (owner_id, worn_on DESC);
```

**People, approvals, reminders, location, memory and services.** Additions for the decisions made since: approvals by the data's owner on a registered device, Discord links approved in the app, reminders, location, per-person memory, connected services and homelab alerts.

```sql
-- Approvals go to whoever owns what the action touches, on a registered device
ALTER TABLE approvals ADD COLUMN approver_id uuid REFERENCES users;     -- whose device must approve
ALTER TABLE approvals ADD COLUMN category text NOT NULL DEFAULT 'own';  -- own, arnav, shared_house, homelab, people
ALTER TABLE approvals ADD COLUMN decided_device uuid REFERENCES devices;
ALTER TABLE approvals ADD COLUMN area text;            -- the shared-house area, when category = shared_house
ALTER TABLE approvals ADD COLUMN outcome text CHECK (outcome IN ('ran','failed','interrupted'));  -- after approval; interrupted = never ran
ALTER TABLE approvals ADD COLUMN result text;          -- what the approved action returned
ALTER TABLE approvals ADD COLUMN told_at timestamptz;  -- when the asker was told it expired or was interrupted
ALTER TABLE devices ADD COLUMN approval_pubkey text;   -- Secure Enclave / StrongBox key, or passkey credential
CREATE TABLE approval_grants (                        -- Arnav lets someone approve a category
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  category   text NOT NULL CHECK (category IN ('shared_calendar','shared_lists','shared_notes','house_routines','house_devices')),
                                                      -- areas of the shared house; arnav, homelab and people are never granted
  granted_by uuid NOT NULL REFERENCES users,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, category)
);
ALTER TABLE users ADD COLUMN removed_at timestamptz;  -- set when someone moves out

-- Discord links, approved in that person's app
CREATE TABLE discord_link_requests (
  id         uuid PRIMARY KEY,
  discord_id text NOT NULL,
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  status     text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','expired')),
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz
);
CREATE UNIQUE INDEX ON discord_link_requests (discord_id) WHERE status = 'pending';

-- Reminders (timers live in Valkey: timer:<id>)
CREATE TABLE reminders (
  id          uuid PRIMARY KEY,
  owner_id    uuid REFERENCES users ON DELETE CASCADE,   -- null = everyone in the house
  created_by  uuid NOT NULL REFERENCES users,
  text        text NOT NULL,
  due_at      timestamptz,
  rrule       text,                                      -- repeat rule, e.g. FREQ=WEEKLY;BYDAY=TU
  zone        text,                                      -- place reminders
  zone_event  text CHECK (zone_event IN ('arrive','leave')),
  status      text NOT NULL DEFAULT 'scheduled'
    CHECK (status IN ('pending_accept','scheduled','delivered','done','snoozed','cancelled')),
  delivered_via text,                                    -- voice:<room>, push
  created_at  timestamptz NOT NULL DEFAULT now(),
  CHECK (due_at IS NOT NULL OR zone IS NOT NULL)
);
CREATE INDEX ON reminders (status, due_at);

-- Location: zone changes only, kept 90 days
CREATE TABLE location_events (
  id      bigserial PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  zone    text NOT NULL,
  event   text NOT NULL CHECK (event IN ('arrive','leave')),
  source  text NOT NULL DEFAULT 'ha_companion',
  at      timestamptz NOT NULL
);
CREATE INDEX ON location_events (user_id, at DESC);

-- Location sharing: each person chooses, in their own app, who may see their location
CREATE TABLE location_shares (
  owner_id   uuid NOT NULL REFERENCES users ON DELETE CASCADE,   -- whose location
  viewer_id  uuid NOT NULL REFERENCES users ON DELETE CASCADE,   -- who may see it
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_id, viewer_id),
  CHECK (owner_id <> viewer_id)
);                                    -- one direction per row; deleting the row stops sharing at once

-- Conversations close and are summarised. Memories now live in Hindsight (one bank per person plus 'house',
-- in its own 'hindsight' database); user_memories below is superseded and is not created.
ALTER TABLE conversations ADD COLUMN closed_at timestamptz;
ALTER TABLE conversations ADD COLUMN rolling_summary text;
CREATE TABLE user_memories (
  id          uuid PRIMARY KEY,
  user_id     uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  fact        text NOT NULL,
  from_conversation uuid REFERENCES conversations ON DELETE SET NULL,
  embedding   vector(1024),
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE user_memories ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_memories FORCE ROW LEVEL SECURITY;
CREATE POLICY memories_own ON user_memories
  USING (user_id = current_setting('yeti.user_id')::uuid);

-- Services YETI is connected to (values from the app win over .env)
CREATE TABLE connector_configs (
  app          text PRIMARY KEY,                -- radarr, sherpa, firefly, ...
  base_url     text NOT NULL,
  secret_enc   bytea,                           -- encrypted at rest
  source       text NOT NULL CHECK (source IN ('env','app')),
  discovered_at timestamptz,
  last_test_at timestamptz,
  last_test_ok boolean
);

-- Homelab alerts, kept 90 days
CREATE TABLE alerts (
  id          bigserial PRIMARY KEY,
  source      text NOT NULL CHECK (source IN ('grafana','uptime-kuma','diun','scrutiny')),
  service     text,
  severity    text NOT NULL CHECK (severity IN ('info','warning','critical')),
  message     text NOT NULL,
  fingerprint text NOT NULL,                    -- repeats within 30 minutes are dropped
  received_at timestamptz NOT NULL DEFAULT now(),
  notified    boolean NOT NULL DEFAULT false
);
-- Idempotency keys: in Postgres, written in the same transaction as the action, kept 24 hours
CREATE TABLE idempotency_keys (
  user_id    uuid NOT NULL,                   -- no foreign key: a key outlives nothing important
  key        text NOT NULL,
  status     int NOT NULL,                    -- HTTP status of the first answer
  body       jsonb NOT NULL,                  -- the first answer, returned again on a repeat
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, key)
);

-- House-wide settings, owner-only; changing one is a homelab approval
CREATE TABLE house_settings (
  key        text PRIMARY KEY,                -- e.g. email.require_approval
  value      jsonb NOT NULL,
  updated_by uuid REFERENCES users,
  updated_at timestamptz NOT NULL DEFAULT now()
);
```

**As built in milestone 5.** Differences from the schema above, made by the coding agent and accepted:

```sql
-- Arnav's memories are also vault notes; this maps each note to its Hindsight document
CREATE TABLE memory_notes (
  path        text PRIMARY KEY,                -- YETI/Memory/<slug>.md
  document_id uuid NOT NULL                    -- the fact's document in Arnav's Hindsight bank
);
-- Proposals keep the exact new text and the hash of the file they were made from (a changed file gives 409)
ALTER TABLE proposals ADD COLUMN new_text  text;
ALTER TABLE proposals ADD COLUMN base_hash text;
-- Household note chunks get keyword search like note_chunks
ALTER TABLE household_note_chunks ADD COLUMN tsv tsvector;
-- Embedding columns are nullable: when yeti-embed is down, notes are indexed for keyword search only
-- skills is created in milestone 6, not 5
```

**As built in milestone 6**, accepted:

```sql
-- Procrastinate's own schema comes in as a plain-SQL migration (procrastinate_* tables)
-- A shop reminder points at the list whose open items it reads out
ALTER TABLE reminders ADD COLUMN list_id uuid REFERENCES lists ON DELETE CASCADE;
-- A retried Home Assistant webhook writes a zone event once (and fires its reminders once)
CREATE UNIQUE INDEX location_events_once ON location_events (user_id, zone, event, at);
-- Removal: removed_at starts the 7-day clock (undo clears it); purged_at marks the deletion done
ALTER TABLE users ADD COLUMN purged_at timestamptz;
-- An approval asked for from an app screen has no chat turn behind it
ALTER TABLE approvals ALTER COLUMN turn_id DROP NOT NULL;
-- The house "Shopping" list is created the first time it is used
```

**As built in milestones 7 and 8**, accepted:

```sql
-- rooms.ha_area_id holds the Home Assistant area NAME: Device control shows no area ids.
-- Rename a room in YETI before renaming the area in Home Assistant.

-- Who else may use a private room (the room's person, or Arnav, edits it;
-- a room made private to Arnav gets the partner by default)
CREATE TABLE room_access (
  room_id uuid NOT NULL REFERENCES rooms ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  PRIMARY KEY (room_id, user_id)
);

-- "It's ready" notices for media requested through YETI, sent once each
CREATE TABLE media_announced (
  request_id   bigint PRIMARY KEY,               -- Sherpa's request id
  available_at timestamptz,
  announced_at timestamptz NOT NULL DEFAULT now()
);
```

**As built in milestones 9 and 10**, accepted:

```sql
-- A turn that read web or feed text taints the next turns while it is in the chat window
ALTER TABLE turns ADD COLUMN read_web boolean NOT NULL DEFAULT false;

-- One row per person and routine (the schema above said name UNIQUE, which allows one person only)
--   routines: UNIQUE (user_id, name) instead of UNIQUE (name)
-- Fire once per routine and day, across workers and restarts; also the once-only claim for
-- leave_in_10, leave_now, rewake and running_late (marked in output)
ALTER TABLE routine_runs ADD COLUMN for_day date;
CREATE UNIQUE INDEX routine_runs_once ON routine_runs (routine_id, for_day) WHERE for_day IS NOT NULL;
-- office_days.planned and .actual also allow 'off' (leave, bank holiday): not counted, not asked

-- The commute timetable, filtered to the configured stops, reloaded weekly
--   tfi_stops, tfi_trips, tfi_services, tfi_loaded

-- Messages for the Discord bot to send as DMs (core cannot call the bot)
CREATE TABLE outbox (
  id         uuid PRIMARY KEY,
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind       text NOT NULL,                  -- discord_dm
  body       jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  sent_at    timestamptz
);
```

**As built in milestone 10, session 2** (Google Calendar and the outbox long poll), accepted:

```sql
-- Google Calendar: a disconnected account keeps its row until the revoke at Google succeeds
ALTER TABLE connector_accounts ADD COLUMN disconnected_at timestamptz;

-- Which of a person's calendars count (brief, night-before question, leave-by, chat)
CREATE TABLE calendar_ticks (
  user_id     uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  calendar_id text NOT NULL,
  summary     text,                            -- the calendar's name, for the Settings screen
  PRIMARY KEY (user_id, calendar_id)
);

-- Outbox: claims, expiry and failed DMs; body is plain text
ALTER TABLE outbox ADD COLUMN claimed_at timestamptz;   -- handed to the bot; lapses after 2 minutes unacked
ALTER TABLE outbox ADD COLUMN expires_at timestamptz;   -- never sent after this ("leave now": 10 minutes)
ALTER TABLE outbox ADD COLUMN failed_at  timestamptz;   -- Discord refused the DM; the web notice went instead
-- sent, failed and expired rows are deleted after 7 days
```

**As built in milestone 11** (Discord finished), accepted:

```sql
-- Link requests (table above) also keep the Discord display name, for the approval card
ALTER TABLE discord_link_requests ADD COLUMN discord_name text;
-- A Discord account is blocked when it has three 'rejected' requests; Arnav allowing it again deletes them

-- Outbox: DMs to a person, and replies under a message in a channel
--   kind: 'discord_dm' | 'discord_reply'
ALTER TABLE outbox ALTER COLUMN user_id DROP NOT NULL;   -- a channel reply is not for one person
ALTER TABLE outbox ADD COLUMN discord_id  text;          -- DM target when it isn't a linked person yet (link results)
ALTER TABLE outbox ADD COLUMN channel_id  text;          -- discord_reply only; cleared when acked or failed
ALTER TABLE outbox ADD COLUMN reply_to_id text;          -- the person's own message; cleared with channel_id
ALTER TABLE outbox ADD COLUMN buttons     jsonb;         -- {says, day, options} for the night, evening and running-late DMs

-- Where a Discord request that waits for approval was asked, so its outcome can be posted there
CREATE TABLE discord_origins (
  turn_id    uuid PRIMARY KEY REFERENCES turns ON DELETE CASCADE,
  channel_id text NOT NULL,
  message_id text NOT NULL,
  dm         boolean NOT NULL
);                                              -- deleted once the outcome's outbox row is made
-- Job expire_approvals (every minute) expires approvals and link requests (1 hour) and posts the outcome
```

**Credentials and email.** Service credentials are read from the Vaultwarden `YETI` collection and cached here encrypted, so YETI starts even when Vaultwarden is down. `connector_configs.source` becomes `vaultwarden` or `app`; `.env` no longer holds service secrets.

```sql
-- Service credentials from the Vaultwarden YETI collection, cached encrypted
CREATE TABLE credential_cache (
  item_name  text PRIMARY KEY,                -- home-assistant, kan, email, ... (the item's name)
  username   text,
  secret_enc bytea NOT NULL,                  -- encrypted with a key derived from YETI_SECRET_KEY
  base_url   text,                            -- the item's first URI
  fetched_at timestamptz NOT NULL
);

-- Who YETI may email (set by each person in their profile), and what it sent
ALTER TABLE users ADD COLUMN email text;
CREATE TABLE email_log (
  id          bigserial PRIMARY KEY,
  to_user     uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  subject     text NOT NULL,                  -- never the body
  turn_id     uuid REFERENCES turns ON DELETE SET NULL,
  approval_id uuid REFERENCES approvals,
  dev_redirected boolean NOT NULL DEFAULT false,
  sent_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON email_log (sent_at);
```

**Fake data (milestone 0).** Each turn records whether its answer used a fake connector, so the apps can mark it "(demo data)".

```sql
ALTER TABLE turns ADD COLUMN used_fake_data boolean NOT NULL DEFAULT false;
```

**Personality and voice modes.** Each person picks a personality style and how YETI addresses them; the room's voice mode lives in Valkey.

```sql
ALTER TABLE users ADD COLUMN personality text NOT NULL DEFAULT 'composed'
  CHECK (personality IN ('composed','tired'));
ALTER TABLE users ADD COLUMN address text;   -- e.g. 'sir'; null = their first name
-- Valkey: room:<area_id>:mode = normal | conversation | away (with an expiry for timed modes)
```

Media requests are not in YETI's database. Sherpa keeps them in its own `sherpa` database on the shared Postgres: `members` (Discord ID, name, Seerr user) and `requests` (kind, title, app and the app's id, who asked, status, size on disk, requested, available and deleted times). One row per item; the first person to request it owns it until it is deleted. YETI reads them through Sherpa's API. Channel mutes ("not now, YETI") are Valkey keys `discord:mute:<channel_id>` with a one-hour expiry.

## Valkey keys

| Key | Holds | Lifetime |
| --- | --- | --- |
| `presence:room:<area>` | Who is in the room, and whether Arnav is alone | 2 min, refreshed by sensor events |
| `wake:<user>` | Current wake state and when it was entered | Until the next change |
| `voice:run:<pipeline_run_id>` | Speaker match and confidence from `yeti-stt` | 60 s |
| `conv:<conversation_id>:recent` | Last few turns for short-term context | 1 h |
| `events:<user_id>` (pub/sub channel) | Live events to that person's apps: replies, job progress, approvals | – |
| `ratelimit:<provider>` | Free-tier request counts, so YETI switches before hitting a limit | Until the provider's reset |
| `request:<turn_id>` | Live status of a request and its sub-agents, for apps that reconnect | 24 h |
| `sem:agents` | Count of running sub-agents, capped at 4 | Each slot released when its sub-agent ends, or after 10 min |
| `ticket:<token>` | One-use sign-in for WS /v1/events, spent with GETDEL | 30 s |
| `passkey:register:<user_id>` | The challenge for registering a passkey in the web app | 5 min |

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
| `home` | `list_rooms`, `get_state`, `lights_on`, `lights_off`, `light_set` (brightness, colour name or white temperature, transition, through Home Assistant's light intent), `set_scene`, `vacuum_clean` | read, write |
| routines | list\_routines, propose\_routine, save\_routine (signed by the owner's device), pause\_routine, run\_routine, delete\_routine | read, write (sensitive when it touches shared rooms) |
| wardrobe | suggest\_outfit(date, occasion), outfit\_for\_event(event), wore(outfit), list\_items, add\_item(photo), verdict(photo) | read, write (Arnav only) |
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
| `wardrobe` | `add_item, outfit_today, log_worn, shop_verdict` | read, write |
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
| `POST /v1/chat` | Send a message; the reply streams back (server-sent events) | Everyone |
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
| `GET /v1/notes, POST /v1/notes, PATCH /v1/notes/{id}` | Personal and shared house notes | Everyone (own personal notes; shared for all) |
| `POST /v1/usage/budget` | Raise this month's cap or change the monthly cap; needs a fresh Face ID check | Arnav, Tailscale only |
| `GET /v1/wardrobe, POST /v1/wardrobe/items` | Items, today's outfit, add a photographed item | Arnav |
| `GET /v1/tesla` | Car card data, or not\_connected | Arnav |
| POST /v1/voice/turn | Hold-to-talk from an app: audio in, text and spoken reply out | Everyone |
| GET /v1/reminders, POST /v1/reminders, PATCH /v1/reminders/{id}, DELETE /v1/reminders/{id}, POST /v1/timers | Reminders and timers | Everyone (own; shared reminders for all) |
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

# Roadmap and setup

## Roadmap

*Diagram: Each phase starts only when the one before passes its gate (Roadmap · 5 phases, 4 gates)*

Phases 0 and 1 need no new hardware. Phase 2 starts when the Voice PE and sensors arrive, Phase 3 when the AI box does; neither has a date yet, so the gates, not the calendar, decide when each phase starts. The side track needs no new hardware either and can be picked up any time after Gate 0. Phase 0 includes the YETI Discord bot, so core can be tried end to end before any app exists; media requests already work through Sherpa.

### Phase 0 build progress

The coding agent's milestones (`AGENTS.md` in the YETI repo), in order. Details of each session are in the repo's `docs/PROGRESS.md`. *Updated 12 Dec 2026: milestones 0 and 2 to 10 are built, merged and tested on the work laptop (7 also against a real Home Assistant demo; Google Calendar only against a fake Google). The AI box runs Qwen4, gpt-oss-120b and Mistral Small, and LiteLLM on the K8 Plus routes YETI's roles to it. Milestone 1 and the home tests are still to run.*

- [x] 0\. Foundations*: LiteLLM roles; dev login with four fake users; chat API; the web app with text chat; the real Discord bot*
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
- [ ] 11\. Discord finished, including `/link`
- [ ] 12\. The phone app (Expo): iOS first, then Android; chat, request status, approvals on the device, push
- [ ] 12b. Everything in both apps, so the terminal is only for maintenance: the rest of the phone screens, the web app restyled to the new design, lights with brightness, colour and white (the Tapo bulb), routines, the wardrobe through the Wardrobe Engine (outfits on request, on office days and before events), People invites (the Authentik part lands with 13), and the Services and System screens
- [ ] 13\. Production on the box: the `yeti` compose project (core, worker, `yeti-valkey`, Hindsight on `yeti-private`), Authentik sign-in replacing the dev login, the web app behind Caddy, backups of the `yeti` and `hindsight` databases, and every home test passed
- [ ] Gate 0: Arnav decides Phase 0 is done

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
