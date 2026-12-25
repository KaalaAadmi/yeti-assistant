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
- **Each person sees only their own command history.** Arnav, as owner, can see everyone's, except the words of another person’s private request. For those he sees who asked, when, from where and the outcome, with “Private request” in place of the request, the reply and any tool output. Core masks it, so both apps and the conversations API show the same.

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
| Talking to YETI | Voice in everyone's app: hold to talk, the reply is spoken back; works away from home through the Cloudflare Tunnel. Hold to talk is built in Phase 0 (12b session 6), transcribed by a local yeti-stt model only, with the audio thrown away after transcription. The reply is spoken once a local yeti-tts voice is mapped. Voice never approves anything | P1 – next |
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
| Daily life | Wardrobe through Arnav's Wardrobe Engine on the K8 Plus (photos in the Immich album "Clothes"), for Arnav alone: nobody else sees the Wardrobe screen, its connector, its tools or an outfit, in any app or on Discord. An outfit whenever he asks, and on its own in the morning brief on office days and before calendar events that call for one; buy-or-skip verdicts from a link or a photo, judged locally, with a cloud second opinion only when he taps for one. Each outfit comes as a styled flat-lay collage of cut-outs made in the house, with Another set for different suggestions. Every outfit set, the one he wore, every verdict and every second opinion is kept as history | P1 – next |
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
