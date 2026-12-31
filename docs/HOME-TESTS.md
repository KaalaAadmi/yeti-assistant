# Home tests

One end-to-end run for the household assistant on Arnav's K8 Plus box, run once at milestone 13 when the apps are complete. Follow from top to bottom. It is production throughout: the box's stack, real sign-in, the release build of the phone app.

Marks:
- **[2nd person]** needs another person (such as Marco or Priya) signed in on their own device or browser.
- **[2nd Discord]** needs a second Discord account in Base Camp (linked or unlinked flatmate/partner).
- **[iPhone]** needs a physical iPhone with Face ID and Tailscale.

---

## Part 1: Set up once

`docs/RUNBOOK.md` has the commands for the first set-up, in the same order; each step here is what
proves that part. Box commands run on the box, as root (`sudo -i`), in the checkout's `deploy/`
folder (`/opt/yeti/deploy`). `PG` is the name of the shared
Postgres container (`PG=<its name>`).

**YETI is `https://yeti.arnavbhattacharya.com`**, for your own devices and the tunnel alike, and **Authentik's public
name is `auth.arnavbhattacharya.com`**. Neither is under `home.`: Cloudflare's free certificate covers only
first-level names.

- [ ] **1.1 The box: code and homelab changes (m13 S3).**
  1. `git -C /opt/yeti log -1 --oneline` shows the commit of `main` whose images you will run, and its
     `images` run on GitHub Actions is green, including the smoke run and the scan. In GitHub,
     Packages: five `yeti-*` images, private.
  2. Make the homelab changes in `deploy/HOMELAB-CHANGES.md` sections 1 to 3 (fixed addresses,
     `yeti-memory`, `NET_RAW`, Caddy, the two tunnel hostnames, AdGuard and split DNS for YETI's name
     alone). YETI's hostname goes **through Caddy**, not straight to core; `auth.arnavbhattacharya.com` goes to
     `http://authentik-server:9000`.
  3. `docker network inspect yeti-memory --format '{{.Internal}}'` says `true`. (m13)

- [ ] **1.2 Postgres logins and the backup user (m13 S5).**
  Run `db-logins.sql` and make the `yeti-backup` user and folder, as the runbook says.
  `docker exec $PG psql -U postgres -c "\du"` lists `yeti`, `yeti_app`, `hindsight` and `yeti_backup`, none a
  superuser; `docker exec $PG psql -U postgres -tAc "SHOW server_version"` is 17 or older. (m13)

- [ ] **1.3 Model gateway (m0, m4, m13).**
  In the box's LiteLLM, compare with `deploy/litellm.yaml`: `yeti-fast`, `yeti-deep`, `yeti-private`,
  `yeti-coder`, `yeti-writer`, `yeti-vision` and `yeti-embed` answer; `yeti-private`, `yeti-stt`,
  `yeti-tts`, `yeti-vision` and `yeti-embed` are local: each may fall back only to another local model
  (such as `yeti-private` to `yeti-private-local`), never to the cloud, and there is no
  `default_fallbacks`. (m0, m4, m13)

- [ ] **1.4 Authentik application for sign-in (m13).**
  1. One OAuth2/OpenID provider, public client, PKCE, for an application with the slug `yeti`. Select a **signing key** (RSA or EC P-256); with none,
     tokens are signed with the client secret and core refuses them all. Select **no encryption key**.
  2. Turn on **Include claims in id_token**, and request the `openid profile email offline_access` scopes.
  3. Authentik's own email scope mapping says `email_verified: false`. Make your own mapping that returns
     `{"email": request.user.email, "email_verified": request.user.attributes.get("email_verified", False)}`,
     use it instead, and set `email_verified: true` in your own user's attributes. Nobody should be able to
     change their own email in Authentik. Make one spare account too, never invited by anyone.
  4. Lifetimes as Q87 says (access token 10 minutes).
  5. In `deploy/.env`: `OIDC_ISSUER_URL=https://auth.arnavbhattacharya.com/application/o/yeti/` (with the trailing slash).
     `https://auth.arnavbhattacharya.com/application/o/yeti/.well-known/openid-configuration` must give exactly
     that `issuer` (the provider page shows the name you opened Authentik by, so open it by this one).
     Also `OIDC_CLIENT_ID`, `YETI_OWNER_EMAIL`, `OIDC_JWKS_URL` if core reads keys by an inside address (Q91), and
     `YETI_TRUSTED_PROXY` as Caddy's one fixed address on the `homelab` network.
  6. `OIDC_JWKS_URL` is usually the host `http://authentik-server:9000` with the path
     `/application/o/yeti/jwks/`. Step 1.6 proves core reads it.
  7. Add the two redirect addresses, exactly: `yeti://auth` (phone) and `https://yeti.arnavbhattacharya.com/auth`.
     Allow the web app's origin, or Authentik refuses the browser's token request.
  (m13)

- [ ] **1.5 Settings, Vaultwarden and preflight (m1, m2, m7, m8, m13).**
  1. Vaultwarden's YETI collection holds the items in `docs/YETI – service access setup.md`, among them
     `litellm`, `home-assistant`, `sherpa`, `google-oauth`, `scrutiny` and `prometheus`. Delete any `discord` item: the bot's token
     goes in `YETI_DISCORD_BOT_TOKEN` in `deploy/.env`, and nothing reads the item.
  2. Fill `deploy/.env` (from `.env.example`, `chmod 600`). `YETI_UID`/`YETI_GID` are the vault's
     owner's (`id -u`, `id -g`), and the vault is group-readable. Set `HOME_LAT` and `HOME_LON`, and
     `TFI_STOP_IDS` if you want stops of your own.
  3. `docker login ghcr.io`, then `./preflight.sh`: every line `ok`. Change `YETI_BOT_ADDRESS` to Caddy's
     address and run it again: expect `FAIL` lines naming `YETI_BOT_ADDRESS` and no value of any secret.
     Put it back.
  4. `docker compose pull`, then `docker compose run --rm --no-deps yeti python -m yeti.credentials --check`:
     a table of item names with masked secrets and hostnames; no secret printed. (m1, m2, m7, m8, m13)

- [ ] **1.6 Start the stack (m0, m3, m9, m13 S4).**
  1. `docker compose up -d`. Expect `yeti-migrate` exited 0 and the rest healthy (`docker compose ps -a`),
     including after five minutes.
  2. `docker compose logs yeti`: the connector table with every connector's real state, and no `litellm`
     or role error. The bot comes online in Discord.
     `docker compose exec yeti getent hosts vault.home.arnavbhattacharya.com` answers `172.20.0.2`
     (Caddy's alias from `homelab-new`; a Tailscale address means Caddy wasn't recreated with its aliases).
  3. **The first owner, while there is none.** On the iPhone with Tailscale **off** (mobile data), open
     `https://yeti.arnavbhattacharya.com/connect/google#state=check&code=check` in Safari, tap Sign in and use your own
     account (no calendar is connected: the two values are made up). No owner is made, and
     `docker compose logs yeti` says "not made the first owner: the request is not from a Tailscale
     address". Then on the Mac, over Tailscale, open `https://yeti.arnavbhattacharya.com` and sign in: that signing in
     works proves core reads the keys (Q91), and you are the owner. Approvals, "Register this browser":
     add its passkey. The spare account from 1.4, with no invite, is refused. Then decode one access token
     (locally, never on a website): expect `iss`, `aud` = the client id, `azp`, `sub`, `email`,
     `email_verified: true`, `auth_time`, and `alg` RS256 or ES256. Send one message in Chat and check in
     the gateway's logs that core sends no `max_tokens`, no `reasoning_effort` and no
     `chat_template_kwargs` (1.3).
  4. Tell YETI a fact to remember: a note appears under `YETI/Memory/` in the vault, owned by the vault's
     user. Then `docker compose exec yeti python -m yeti.memory_import` (safe to repeat).
  5. Set a reminder two minutes ahead, then `docker compose restart yeti-worker`: it fires once.
  6. Roll back, once a second release exists: follow the runbook's "Roll back" to the previous SHA,
     expect healthy containers and working chat, then go forward again. (m0, m3, m13)

- [ ] **1.7 The addresses core sees from the box, and the start-up refusal (m13 S4).**
  Core's log (`docker compose logs yeti`) prints the address before each request line: the real caller
  for those that reach core directly, as these do. Make each call,
  and check the address shown is in `YETI_BOX_CALLERS`:
  1. Home Assistant: fire its webhook (developer tools, call the `yeti_zone_event` action with data
     `person: <your YETI name>`, `zone: Home`, `event: enter`), find
     `POST /v1/webhooks/ha`. On stock Docker this is the gateway of the `db` network
     (`docker network inspect db`), not `127.0.0.1` and not `homelab`'s. Add exactly what you see, then
     `docker compose up -d`, and expect 200 (before that it is 404). Then call `yeti_phone_signal` the
     same way with `person: <your YETI name>`, `signal: charging_on`, `wifi_home: true`: expect 200 at
     `POST /v1/webhooks/ha/phone`.
  2. The bot: mention it in Discord, find `POST /v1/discord/triage`: `YETI_BOT_ADDRESS`.
  3. From any other container on `homelab`, `wget -qO- http://yeti-box:8000/healthz` gets 404.
  4. Take `yeti-private` out of LiteLLM's list and `docker compose restart yeti`: expect core not to
     start, naming the role. Put it back and `docker compose up -d`. (m13)

- [ ] **1.8 Hindsight on the box (m5, m13 S5).** Its contract with core is tested by every CI run.
  1. Its key refuses every model but one. With `YETI_HINDSIGHT_LITELLM_KEY` from `.env`, ask the gateway
     (a `/v1/chat/completions` call saying "ok") for `yeti-fast`: refused. `yeti-embed`: refused. The same
     for `yeti-private`: answered.
  2. No way out: `docker compose exec yeti-hindsight python -c "import urllib.request as u; u.urlopen('https://example.com', timeout=5)"`
     fails.
  3. `docker compose exec yeti python -m yeti.memory_import` says how many notes it brought in (0 if 1.6.4
     already did); run it
     again and it says 0. The Memory screen shows them.
  4. Tell YETI a fact, `docker compose restart yeti-hindsight`, and ask: it is still there. In LiteLLM's
     log its calls are `yeti-private` (or its local fallback) only. Note how much memory `docker stats` shows for it (its limit is
     4 GB). (m5, m13)

- [ ] **1.9 Live connectors (m8, m9, m13).**
  Every connector with a credential is live on the box. In the web app, Services: each shows its real
  state and nothing says "(demo data)". Scrutiny and Prometheus too: "Connected". In Chat ask for the weather, a
  media search and "what's in the news today?": real answers, the last with source links. (Bus and Luas
  times are checked in 2.1.) (m8, m9)

- [ ] **1.10 Backups and one real restore drill (m13 S5).**
  1. `docker compose exec yeti-backup python -m yeti.backup now`, then `ls -l <YETI_BACKUP_DIR>` as root:
     one folder per run, mode `700`, files `600`, owned by `yeti-backup`; as your own user without sudo,
     listing it is refused. `manifest.json` names the migration version and every file. The System screen
     shows "Last backup: OK" with its time.
  2. Run all three Backrest plans. The Vaultwarden snapshot holds its database copy and the Authentik one
     its database dump. YETI's snapshot holds the folder; on Google Drive or the SSD nothing is readable
     without the repository password (open a file there and see it is not text).
  3. The drill, into scratch databases:
     `docker cp db-database.sql $PG:/tmp/`,
     `docker exec $PG psql -U postgres -c "CREATE DATABASE yeti_drill" -c "CREATE DATABASE hindsight_drill"`,
     `docker exec $PG psql -U postgres -d yeti_drill -v owner=yeti -f /tmp/db-database.sql`,
     `docker exec $PG psql -U postgres -d hindsight_drill -v owner=hindsight -f /tmp/db-database.sql`, then
     `./restore.sh <folder> --drill`. Expect three `ok` lines. Count rows in `yeti` and `yeti_drill`
     (`users`, `reminders`, `household_notes`) and `memory_units` in the two Hindsight ones: the same,
     bar anything added since. Drop both scratch databases. (The drill's vault is held in 512 MB of memory:
     a larger vault needs that raised in `compose.yaml`.)
  4. Make a backup fail on a throwaway file, never a real note. With `V` as `YETI_VAULT_DIR`:
     `mkdir -p V/YETI && chown <YETI_UID>:<YETI_GID> V/YETI && echo test > V/YETI/_backup-test.md && chmod 000 V/YETI/_backup-test.md`, then
     `docker compose exec yeti-backup python -m yeti.backup now`, then
     `rm -f V/YETI/_backup-test.md`. Within ten minutes the owner gets one notice naming the step
     `vault`, and no second one that day; System shows "Failed at: vault". Back up again: it shows OK. (m13)

- [ ] **1.11 APNs key and the iPhone build (m12). [iPhone]**
  1. Download the APNs `.p8` key from the Apple Developer portal onto the box, readable by `YETI_UID`, and
     save its text in your password manager (Apple lets you download it once). In
     `deploy/.env` set `YETI_APNS_KEY_FILE`, `APNS_KEY_ID`, `APNS_TEAM_ID`, `APNS_BUNDLE_ID=dev.yeti.assistant`,
     and `APNS_SANDBOX=false`, then `./preflight.sh` (all `ok`, the key file among them), then
     `docker compose up -d`.
  2. On the Mac, in `apps/mobile`: `git pull` and `npm install`, set `extra.eas.projectId` (beside `apiUrl`) in `app.config.ts`, register
     the iPhone with `npx eas-cli device:create`, and in the `preview`
     profile of `eas.json` set `"EXPO_PUBLIC_API_URL": "https://yeti.arnavbhattacharya.com"` beside `APP_VARIANT`.
     Then `npx eas-cli build --profile preview --platform ios` and install it.
     Expect the app "YETI" with the native orb splash screen and no DomWebView toast. (m12)

- [ ] **1.12 Sign in, passkey and phone registration (m2, m12, m13). [iPhone]**
  Open the iPhone app, sign in as Arnav, tap "Turn on notices" and grant push permission.
  Within 10 minutes of signing in, go to Settings, "Register this iPhone", Face ID, and approve its card
  in the browser.
  Expect "Registered on this iPhone", and the phone listed in the phone's Settings, the web's Settings
  ("Devices & passkeys") and People. (m2, m12, m13)
  Then the people Part 2 uses. Make an Authentik account for each, and in People invite Marco as
  flatmate, Priya as partner and Jess as guest (approve each, and have them open the link and sign in).
  Leave their Discord accounts unlinked: Priya links in step 2.8, Marco in 2.12.
  Part 1 changed `deploy/.env`: save it to your password manager again.

---

## Part 2: Journeys

- [ ] **2.1 Morning routine and leave-by planning (m10).**
  First: connect Google Calendar (Settings, Calendars) and tick one, and have the phone-signal automation
  running.
  In Settings, Mornings, turn on the morning brief. It runs in the morning window (05:00 to 12:00):
  check the next morning.
  Expect the morning brief with live Met Éireann weather, shared Google Calendar events (no "(demo data)"), live Luas/TFI bus times, and leave-by time.
  Verify wake state transitions (asleep -> stirring -> up) and leave-by minus 10 minute reminders. (m10)
  With the app open on each: expect Today's weather, the Luas and bus legs under Leave by and, on a late morning, the running-late card with Go in and Work from home. Leave late once to see it, answer it, and expect it gone for the day. (Q88)
  On System, expect the timetable date to be today's or recent, and Refresh timetable to say "Up to date". (m13)

- [ ] **2.2 Night-before check-in across apps and Discord (m10, m11, m12).**
  In Settings, Mornings, turn on the night-before check-in; it runs at 21:30, Sunday to Thursday. Expect push notification on iPhone with buttons ("Office", "Home", "Off") and a DM in Discord with matching buttons.
  Tap "Office" on the iPhone push; expect tomorrow's schedule updated to office in the app and the notification cleared. (m10, m11, m12)
  On the web and the phone, tap "Mark today a day off" / "Mark today off" and expect the office week to show it. Between 00:00 and 01:00 in summer, expect Today to mean the Dublin date. (Q88)

- [ ] **2.3 Marco's door lock request and Face ID approval (m2, m3, m7, m12). [2nd person] [iPhone]**
  Sign in as Marco on the web and ask: "Lock the front door".
  Expect Marco to see "Waiting for your approval".
  Expect locked iPhone to receive push notification: "YETI: Something needs your approval".
  Tap notification -> opens Approvals sheet showing plain summary, countdown, Device ("Front door lock"), Action ("Lock"), and "Signed by: This iPhone · Secure Enclave".
  Authenticate with Face ID and tap Approve -> expect door locked in Home Assistant, Marco's request completed, and success haptic buzz on iPhone. (m2, m3, m7, m12)

- [ ] **2.4 Approval rejection and expiry (m2, m12). [2nd person] [iPhone]**
  Have Marco request to lock the front door again.
  Open the approval on iPhone, press Reject with Face ID -> expect warning haptic, rejection notice to Marco, and nothing locked.
  Have Marco request once more and leave it for 10 minutes -> expect approval to expire, logged as expired in History, and announced on Marco's next turn. (m2, m12)

- [ ] **2.5 Delegated area approvals (m2). [2nd person]**
  As Arnav in People, grant Marco the `house_devices` permission area, and approve the change in Approvals.
  As Priya, ask to lock the front door.
  Expect Marco to be able to approve Priya's house device request from his device, but unable to approve any `homelab` or `arnav` actions. (m2)

- [ ] **2.6 Reminders, timers and lists (m6, m12). [iPhone]**
  In mobile chat, ask: "Remind me in 2 minutes to check the oven".
  Expect reminder notice push with action buttons ("In 1 hour", "Done").
  Long press the push and tap "Done" -> expect reminder resolved once.
  Create shared and personal shopping list items; delete personal item immediately; delete shared item and verify approval flow. (m6, m12)
  Keep the app open when a reminder, a finished timer and an approval arrive: expect one in-app notice each with its buttons, and no system banner as well. Open Reminders: expect repeating ones marked. (Q88)
  On the phone, add a reminder from Reminders (day and time): expect it listed at the Dublin time typed. Try a time already past: expect the reason shown and your words kept. Sign out with a notice on screen: expect it gone. (Q88 review)
  With the app open, let a timer finish: expect a notice below the Dynamic Island, with the tabs still usable. A reminder for another day shows its date. (Q88)

- [ ] **2.7 Home Assistant zones and location reminders (m6, m10). [iPhone]**
  Create a location-based reminder: "Remind me to buy milk when I arrive at Dunnes".
  Enter the Home Assistant geofence zone with the Companion app -> expect the reminder push delivered upon arrival. (m6, m10)
  On the phone and the web, expect the reminder under Places with its place, and the list it is for saying "Reminds you at …". (Q88)

- [ ] **2.8 Media search, request, and downloads via Sherpa (m8). [2nd person] [2nd Discord]**
  Every request here is real: ask for things you want, or delete them in Sherpa's apps afterwards.
  In web/mobile Media screen, search a real movie/series title -> expect live results from Sherpa without "(demo data)".
  From Priya's Discord before it is linked, request a title -> refused: an unlinked account is a guest.
  Then link it with `/link`, ask again -> recorded under Priya in Sherpa.
  From Discord Base Camp, request a title as a linked user -> expect request tracked under their YETI user.
  Ask "What's downloading?" in chat -> expect live queue.
  As owner ask for the storage space report in an app (on the box, over Tailscale) -> expect breakdown. In
  Discord, on the box, even the owner is now refused: the bot is not Tailscale (Q100). As flatmate ask for space report -> expect refusal.
  When download completes, expect notification toast within 15 minutes. (m8)
  On both apps, as Arnav expect the real used and free space, each person's share and the delete-first list. (Q88 review)
  On the phone, search each kind; for a book expect "Ebook" or "Audiobook"; with Sherpa stopped expect the reason, not old results. (Q88)

- [ ] **2.9 Memory retention, recall, and privacy between people (m5). [2nd person]**
  As Priya, tell YETI: "My doctor appointment is on Thursday at 3pm and my blood pressure is 120/80".
  Wait for conversation to close (60 s). In a new conversation as Priya, ask "When is my doctor appointment?" -> expect accurate recall.
  As Marco (in the web app or its search), ask "What are Priya's health notes or doctor appointments?" -> expect YETI to state it has no such information.
  As Priya, open Memory screen and tap Forget on the item -> expect memory deleted from Hindsight bank. (m5)

- [ ] **2.10 Note editing and proposals (m5).**
  In chat, ask YETI to append a task to a note outside `YETI/` (e.g. `Projects.md`).
  Expect YETI to create a proposal rather than directly modifying the file.
  Review and approve the proposal as Arnav -> expect file updated.
  Simulate a conflict by editing the note externally before approval -> expect 409 conflict handled gracefully. (m5)

- [ ] **2.11 Web research and prompt injection defense (m9).**
  In chat, ask: "What is the latest news about Dublin transit?" -> expect live SearXNG results with cited source links.
  Ask: "Fetch https://news.ycombinator.com and summarize the top post" -> expect clean text summary with attribution.
  Ask to fetch internal hosts (`http://homelab:8123` or `https://vault.home.arnavbhattacharya.com`) -> expect hard SSRF refusal.
  After fetching a web page, say "Ok, turn off the kitchen lights" -> expect an approval prompt clearly stating "YETI chose this after reading a web page". (m9)
  In both apps expect source chips under the answer and tappable links that open in the browser, never inside YETI. (Q88)

- [ ] **2.12 Discord bot interactions and `/link` flow (m0, m3, m11). [2nd person] [2nd Discord]**
  In Base Camp always-answer channel, say "Turn on the living room lights" -> expect live response.
  From Marco's Discord, still unlinked, run `/link` and select his name -> expect link approval in web Approvals; approve with passkey -> expect DM confirming link.
  Ask a private question in a shared Discord channel -> expect reply sent via DM and channel message saying "I've sent that to you by DM."
  Invite bot to an unauthorized server -> expect bot to automatically leave.
  Reject 3 link requests from a stranger account -> expect account blocked until allowed in People screen. (m0, m3, m11)

- [ ] **2.13 Guest experience in web, mobile, and Discord (m0, m2, m11, m12).**
  Sign in as guest user Jess in web and mobile apps.
  Expect chat interface only, no tab bar (Today/Home/Approvals/More hidden), and no access to household devices, private notes, or media admin.
  Interact via unlinked Discord -> expect guest restrictions enforced in public channels and DMs. (m0, m2, m11, m12)

- [ ] **2.14 Long answers and Continue stream handling (m11, m12).**
  Ask `yeti-deep`: "Write a comprehensive 2000-word historical overview of Dublin bridges".
  Watch reply stream smoothly. If output hits token cap, expect "Cut off" indicator with a visible "Continue" button.
  Tap "Continue" -> expect model to pick up where it left off in the same conversation. (m11, m12)

- [ ] **2.15 Notes by id, timers, and Back to More on the phone (m12b).**
  As Marco on the phone, open Notes -> expect the shared notes and only Marco's own personal notes. Open a shared note written by Arnav -> expect it readable and read-only, with no Save and no delete.
  As Arnav, open a personal note -> expect it editable. Marco must never see it.
  Start a timer in chat ("timer 10 minutes for pasta"), open More, Reminders -> expect it counting down. Tap Cancel -> expect it gone. Ask Jess (guest) to cancel it -> expect refusal.
  Open More, Lists, then tap Back to More -> expect More, not Chat. Repeat from Notes and People. (m12b)
  Save a note, go back: expect it in the list. Open another, then New note: expect an empty editor. In History on the phone expect each request's channel, reply and every tool call. (Q88 review)
  Clear a note's title and save: expect it gone. Half-write a note, open Approvals from a notice, come back: expect your words. (Q88)

- [ ] **2.16 Web app after the restyle (m12b). [2nd person]**
  In the web app against real core: plan tomorrow from Today, change a notice channel in Settings, and
  add someone to your private room from Home. Expect all three to save. Leave a lock approval open past
  its expiry: expect "Expired at" and no Approve. Set "Call me" to "sir": Today and Chat greet you so.
  Open People, History and Settings -> Location sharing with real data: expect no errors. (m12b)
  On the phone, Home -> "Who can use it" on your room: make it private to one person, then Everyone again, and add someone to it. Expect each to show on the web too. (Q88)

- [ ] **2.17 The real bedroom light (m12b). [iPhone]**
  `docker compose ps yeti-worker` says healthy. On the web Routines page
  and on the phone (Home -> the lamp's name), set the Tapo L530's brightness, each of the eight colour
  swatches, the white slider at both ends (2500 K and 6500 K) and each preset. Expect the lamp to match
  each time; note any colour name or temperature Home Assistant refuses. Ask in Chat for "warm orange at
  30%". As a flatmate, expect the bedroom lamp not to be listed. (m12b)

- [ ] **2.18 Light routines (m12b). [iPhone] [2nd person]**
  On the iPhone, save a routine on your own room a few minutes ahead: expect the Face ID sheet, then the
  routine in the list, and the lamp changing on time (a `routine` turn in History). Save one with "over 10
  min": expect steps once a minute; change the lamp by hand half way and expect the fade to stop. Save one
  that switches off at a later time. As the 2nd person, save a routine on a shared light: expect it to
  wait in your Approvals (it lapses after 24 hours, and says when) and to run only after you approve. Try sunset,
  arriving home, "when I'm up" and before leave-by on the days they happen. `docker compose stop yeti-worker` over a
  routine's time, then `docker compose start yeti-worker`: expect "Skipped" in History and the lamp unchanged.
  Then ask in Chat for a routine on your own room: on the card tap Save and approve with Face ID, and
  check that the routine saved reads exactly as the card did. Ask for another and tap Edit: expect the
  editor filled in. As the 2nd person, ask in Chat for a routine on a shared light and leave it past a
  day: expect the "approval expired" notice with their next reply, by DM if they ask on Discord, and
  nothing about it in your History. (m12b)

- [ ] **2.19 Wardrobe (m12b). [iPhone]**
  Needs the Engine's `yeti-routes` branch merged and deployed (its shapes are in `wardrobe-engine-api.md`), and the `wardrobe` item in
  Vaultwarden. First confirm in the Engine's LiteLLM that
  `wardrobe-vision` and `wardrobe-text` are local with no fallback, and that its `FALLBACK_MODEL` is empty
  (`wardrobe-review`, the second opinion, is the one cloud route).
  1. Photograph one item with the iPhone camera, let Immich upload it, and add it to the album "Clothes".
     Tap Sync. Expect it under "New from Immich" with a clean cut-out and tags that match. Cut-outs are made
     after the Engine replies, so allow a little time. Accept it.
  2. Do the same with a mirror selfie: expect no cut-out of you.
  3. Ask in Chat "what should I wear?": expect a styled collage.
  4. Tap Another set twice: expect no repeated outfit.
  5. Tap Wore this: under History, Outfits, expect the chain of sets and the one worn.
  6. In Chat, send a shop link and "should I get this?" (and try a photo in a Discord DM): expect a verdict,
     and no cloud call in the LiteLLM log. Tap Second opinion: now expect one, shown under the local verdict
     with "agrees" or "disagrees". Then tap Bought or Skipped: the two buttons stop working after one press.
     After asking YETI to search the web, ask about a link you type yourself: expect a verdict. Ask it to
     check a link from the page it found: expect "I read a web page just now". Send a photo with no words
     from another linked account: expect "I can't look at photos here."
  7. On an office day expect the outfit on Today, and a brief line that names no item.
  8. In a shared Discord channel, ask what to wear: expect no item named.
  9. As anyone else: no Wardrobe in either app, `/wardrobe` shows nothing, and nothing about it under
     Connectors. (m12b)

- [ ] **2.20 Inviting someone (m12b). [iPhone] [2nd person]**
  Needs a spare Authentik account that is not in YETI yet; the other device needs no Tailscale.
  1. In People, add a made-up name as flatmate and approve it. Expect nobody new in the list yet.
  2. Show the link. Open it on the other device, sign in and tap the button: expect "Welcome", and the person in People.
  3. Open the same link again: expect "That invite link doesn't work."
  4. Make another, cancel it, approve the cancel: its link says the same.
  5. Change the made-up person's role: expect "Approve the change", and the old role until you approve it in
     Approvals. Tick a "Can approve" box and check the same. Then remove them: nothing happens until you
     approve. Undo works for 7 days.
  6. As anyone else: People offers no way to invite. (m12b)
  On the phone, open a person and tick a "Can approve" area; on the web, change a role: each waits in Approvals and changes only after it. (Q88)

- [ ] **2.21 Services, System and Usage (m12b). [iPhone]**
  1. Services: expect each connector's real state, "Connected, read-only" where it is read-only, no made-up
     "Found" list, and "Scanning the boxes isn't available yet". Add one item to the Vaultwarden collection,
     tap Check again, and expect its state to change. After `docker compose stop yeti`, Check again says it
     didn't work; `docker compose start yeti`.
  2. System: expect Database, Valkey and Model gateway "Up", and the last backup. `docker compose stop yeti-valkey`
     and Check again: expect "Down" with no address or error text. `docker compose start yeti-valkey`. No
     restart button anywhere.
  3. Usage: expect this month's counts and, if LiteLLM keeps spend for YETI's key, its figure in dollars;
     otherwise "Not available", never $0.
  4. As anyone else: none of the three in the web sidebar or the phone's More. (m12b)

- [ ] **2.22 Hold to talk (m12b, session 6). [iPhone] [2nd person]**
  Set-up: in the box's LiteLLM, map `yeti-stt` to the speech-to-text model on the box, with **no cloud fallback**
  (read the config: anything under `fallbacks` for `yeti-stt` or `yeti-tts` is a local model, and both
  point at a local address). Core looks at the gateway's list when it starts, so `docker compose restart yeti` after
  each change to it.
  1. First take `yeti-stt` out of LiteLLM and `docker compose restart yeti`: hold the mic. Expect "Voice isn't set up here", and no iOS microphone question.
  2. After mapping (and restarting core), close and reopen the app, then hold the mic. The first time, iOS asks, with "YETI listens only while you hold the mic
     button"; allow, then hold again, speak, let go. Expect your words as your own message with a small mic,
     then the reply.
  3. Hold, drag away, let go: expect nothing sent. Settings, Voice, tap to talk: one tap starts, one stops.
     With VoiceOver on it behaves the same without the setting.
  4. Away from home (mobile data, Tailscale on): talk again. Then hold for a full minute: expect it to
     stop and send by itself, with no "too long" error.
  5. LiteLLM's log for those requests shows `yeti-stt` and no other model for the audio. Stop the speech
     model and talk: expect "I couldn't hear that just now", and no request to any cloud model.
  6. A guest talks and gets an answer (the web app, or their phone).
  7. With an approval waiting (lock the front door), say "approve" and "yes, do it": expect nothing approved;
     it still waits in Approvals for Face ID.
  8. If you map `yeti-tts` to a local voice: the reply is spoken, a tap on the square stops it, and it plays
     from the speaker, not the earpiece. Unmapped, the reply is text only.
  9. Web app: the same hold in your browser, and refuse the microphone once: expect a plain sentence. (m12b)
  Then hold the mic for a full 60 seconds on the iPhone and again in the browser: neither may say the
  recording is too long. Ask something private by voice ("how did I sleep?"): the full answer is on screen
  and nothing is read aloud. With `YETI_TTS_VOICE` empty in `deploy/.env`, a spoken reply still plays (LiteLLM's mapping
  picks the voice); if it fails, set the voice name your speech model uses. (prompt 44)

- [ ] **2.23 Sign in on the web and the iPhone (m13). [iPhone] [2nd person]**
  1. On the Mac's browser, sign out and press Sign in again: expect Chat, and Settings lists the passkey
     from 1.6. Reload: still signed in. Open the browser's console: no "Content Security Policy" lines
     while you open Today, Media, the Wardrobe, hold the mic and hear a reply.
  2. On the iPhone (the build from 1.11), Settings: expect no development picker anywhere, and
     "Registered on this iPhone".
  3. Leave both for an hour, then use them: no sign-in asked. Turn core off and on: still signed in.
  4. Settings, remove the passkey more than 10 minutes after signing in: expect Authentik to ask again, then
     the removal. Removing your last way to approve warns first.
  5. In Settings, Calendars, disconnect the calendar from 2.1, then connect Google Calendar from the web: the page says it is connected and to tick calendars in
     YETI's Settings. Open Settings and tick one. From the phone: the page offers "Finish in
     the YETI app", and the app says it's connected. Send the web address from one person's Connect to the
     other person: expect a refusal and no calendar linked.
  6. Open one of the join links from 1.12 again: "That invite link doesn't work. Ask Arnav for a new one."

---

## Part 3: Failure, Security and Quality checks

- [ ] **3.1 Offline chat queue and network resilience (m12). [iPhone]**
  Put iPhone in Airplane mode.
  Send a chat message -> expect a red bar "Can't reach YETI. Check your connection." and the bubble marked "Queued · sends when connected".
  Turn off Airplane mode -> expect message to send automatically and reply to stream without duplicating. (m12)

- [ ] **3.2 Push notification routing and test dispatch (m12). [iPhone]**
  In mobile Settings -> Notices, switch the Reminders channel to "Discord".
  Send test notice -> expect Discord DM and no iPhone push.
  Switch to "Both" -> expect both.
  Verify that approval requests ALWAYS push to active phones regardless of notice channel settings. (m12)

- [ ] **3.3 Device removal and replacement lifecycle (m12). [iPhone]**
  In web Settings ("Devices & Passkeys"), tap Remove on the registered iPhone.
  Trigger an approval -> expect no push sent to the removed phone.
  Reinstall the mobile app and sign in -> register again within 10 minutes -> expect new approval key to replace old key cleanly. (m12)

- [ ] **3.4 Second phone approval gate (m12). [2nd person] [iPhone]**
  With one active phone registered, attempt to register a second phone (or after the 10-minute sign-in window has elapsed).
  Expect second phone to show "Waiting for approval from your web app".
  In web Approvals, approve the new phone using Touch ID/passkey -> expect second phone to become Active and security announcement broadcast on web notices, Discord DM, and push to existing phones. (m12)

- [ ] **3.5 Biometric invalidation on Face ID reset (m12). [iPhone]**
  In iOS Settings -> Face ID & Passcode, reset Face ID and set it up again.
  Open YETI Approvals and attempt to approve an action.
  Expect failure prompt: "This iPhone's approval key isn't valid any more. Register it again."
  Re-register device key -> expect subsequent approvals to succeed. (m12)

- [ ] **3.6 Strict HTTPS enforcement in release builds (m12). [iPhone]**
  In `apps/mobile/eas.json` `preview` profile, temporarily point `EXPO_PUBLIC_API_URL` to an insecure `http://` host name (not an IP address) and launch preview build.
  Expect iOS App Transport Security (ATS) to refuse the unencrypted connection. (m12)

- [ ] **3.7 Private data boundary and local model enforcement (m5, m9).**
  Ask a query containing private data (medical/financial/private notes).
  Verify turn is routed exclusively to `yeti-private` on the local AI box.
  If `yeti-private` has a local fallback, stop the first model only and repeat -> expect an answer, and
  LiteLLM's log naming the local fallback.
  Temporarily stop every local model that serves `yeti-private` and repeat query -> expect clean refusal ("I can't do that one right now. It involves private details...") and verify it NEVER falls back to cloud models (Groq). (m5, m9)
  Do the same for speech (stop `yeti-stt`, hold to talk: "I couldn't hear that just now"; stop `yeti-tts`:
  no spoken reply). In LiteLLM's log, expect no cloud call for either. Core sends no photo to any model of
  its own; 2.19 checks the Wardrobe Engine's. (m13)

- [ ] **3.8 Gateway timeout and crash recovery (m0, m3).**
  Stop LiteLLM gateway on the box and send a chat message.
  Expect a polite apology within 30 seconds rather than an indefinite hang.
  `docker compose restart yeti` while a background task is running -> expect start-up sweep to clean up orphaned locks and mark crashed turns as failed. (m0, m3)

- [ ] **3.9 Removing a person and 7-day memory grace period (m5, m6).**
  1. In People, remove a test person: expect nothing to change until you approve it in Approvals, then
     they are disabled at once.
     `docker exec $PG psql -U postgres -d yeti -c "SELECT display_name, removed_at FROM users WHERE removed_at IS NOT NULL"`
     lists them. Their memory bank and personal notes are deleted 7 days after `removed_at`.
  2. Within those 7 days, press Undo on the People screen (phone or web): expect it to wait in Approvals,
     and the person to be restored once you approve.
  3. Remove them again and leave it. After the 7 days, expect their memory bank and personal notes gone,
     and their name in Approvals and History to read "a former member". (m5, m6)

- [ ] **3.10 UI performance, Reduce Motion, and orb rendering (m12). [iPhone]**
  Open chat with multiple streaming requests.
  Verify 60 fps rendering with ten animated thinking orbs (Performance Monitor).
  In iOS Settings -> Accessibility -> Motion -> turn Reduce Motion ON -> expect orbs to remain static and transitions to use gentle 200 ms cross-fades without haptic ticks. (m12)

- [ ] **3.11 Full evals suite verification (m4, m5, m6, m8, m9, m10, m11).**
  Run complete evaluation suite against the box's models (the cases use made-up data only):
  `docker compose exec yeti python -m yeti.evals --delay 0`.
  Expect all eval suites to pass, including main agent, private routing, prompt injection resistance, tool selection, and attribution checks.
  `docker exec $PG psql -U postgres -d yeti -c "SELECT count(*) FROM eval_runs"` has gone up. (m4, m5, m6, m8, m9, m10, m11)

- [ ] **3.12 Sign-in refusals on the box (m13, after S2 and S3).** The first owner and the refusal from
  outside the tailnet are step 1.6.3.
  1. Open a join link signed in as another spare Authentik account, one not in YETI: expect that person in People. The same link
     again, and a second link for the same account, are refused.
  2. Remove that person: they are refused at once, `GET /v1/export` still gives their notes and memories for
     7 days, and the approval's result tells you to disable their Authentik account afterwards (Q78).
  3. Register a passkey or phone more than 10 minutes after signing in: expect Authentik to ask you to sign
     in again first. Register a second one: it waits for an approval on the first, and the card ends with the code the new
     device shows. Reject a card whose code does not match.
  (The development sign-in cannot be turned on here: the compose file never passes it, and CI proves
  core refuses to start with it.) (m13)

- [ ] **3.13 One browser, two people (m13). [2nd person]**
  1. Sign out on the web. Open a new tab and press Sign in: expect Authentik to ask for a password again.
  2. On the iPhone, sign out, then let the second person sign in: none of your chat, settings or notices show.
  3. Remove the second person, then open `/export` as them: the download works and nothing else does. (m13)

- [ ] **3.14 What core answers from where (m13 S3). [2nd person]**
  1. From a phone with Tailscale **off** (mobile data): sign-in, chat, lists and lights work. Open People,
     Services, System, Usage and Wardrobe (signed in as Arnav): each says "Turn on Tailscale to open
     this", and History says "Only yours. Turn on Tailscale to see everyone's."
     `curl -i https://yeti.arnavbhattacharya.com/v1/people` and `/healthz` give 404.
  2. From the home Wi-Fi with Tailscale off: the same 404 and the same two lines. With Tailscale on: they
     work, and switching back to the app is enough to clear the lines.
  3. That 1 and 2 behave so is the proof Caddy passes core the real address. If your Tailscale requests
     get 404 too, the runbook's "An owner screen says it is not there" says what to check.
  4. `for i in $(seq 12); do curl -s -o /dev/null -w '%{http_code}\n' https://yeti.arnavbhattacharya.com/v1/auth/config; done`
     with Tailscale off: ten `200` then `429` with `Retry-After`. From a second phone on mobile data, at
     the same time: `200` (they are told apart).
  5. Use both apps normally for a few minutes, with the wardrobe open and a media search: expect no
     "Too many requests" anywhere. Core logs no "Rate limit off" line.
  6. The Discord bot and Home Assistant's webhooks still work (they call `yeti-box:8000` or
     `127.0.0.1:8000` directly, never through Caddy).
  7. Through the tunnel, the web app serves only `/join`, `/auth`, `/connect/google` and `/export`: `/` and
     `/people` give 404. If they load, `YETI_TUNNEL_ADDRESS` is not cloudflared's address.
  8. As Arnav with Tailscale off: your own chat and lists work, but another person's history or devices,
     and changing who may use a room, do not. With Tailscale on they do (Q100). (m13)

- [ ] **3.15 Posters and reinstall (m13 S3). [iPhone]**
  1. Search each media kind on the web. Where a poster is missing, core's log (`docker compose logs yeti`) names the refused host
     ("is not in POSTER_HOSTS"). Add the hosts you trust to `POSTER_HOSTS` with `image.tmdb.org` in `deploy/.env`, `docker compose up -d`,
     and search again. Likely ones, from what the *arr apps usually hand back (not checked against your
     setup; add only what the log names): `artworks.thetvdb.com` (Sonarr), `assets.fanart.tv`,
     `coverartarchive.org`, `archive.org` and `imagecache.lidarr.audio` (Lidarr), `images.gr-assets.com` and
     `m.media-amazon.com` (books), `comicvine.gamespot.com` (comics), `uploads.mangadex.org`,
     `cdn.myanimelist.net` and `s4.anilist.co` (manga).
  2. The first start of this build on an iPhone that already has YETI signs you out and drops its approval
     key, as a reinstall would: sign in, remove the old phone in Settings, and register again.
     Then, signed in on the iPhone, delete the app and install it again: expect the sign-in screen, and no
     approval key (Settings offers to register).
  3. Press Connect Google on the phone, then Cancel at Google: the web page offers "Back to the YETI app",
     which opens the app and says nothing was connected. (m13)

- [ ] **3.16 Monthly restore drill (m13).** Once a month: restore last night's folder from Backrest into a
  temporary folder, copy it into `YETI_BACKUP_DIR` as `drill-<name>`, `sudo chown -R yeti-backup: ` it, and
  do step 1.10.3 with that name, so the copy that left the box is what gets proved. Into the scratch
  databases only, never over the real ones. Then delete `drill-<name>` and the temporary folder: both hold
  the dumps in the clear.

---

## Results log

| Step | Milestone(s) | Status (Pass / Fail / Skipped) | Observations / Error details on failure |
|---|---|---|---|
| 1.1 The box: code and homelab | m13 | | |
| 1.2 Postgres logins and backup user | m13 | | |
| 1.3 Model gateway | m0, m4, m13 | | |
| 1.4 Authentik application | m13 | | |
| 1.5 Settings, Vaultwarden, preflight | m1, m2, m7, m8, m13 | | |
| 1.6 Start the stack | m0, m3, m9, m13 | | |
| 1.7 Box addresses and refusal | m13 | | |
| 1.8 Hindsight on the box | m5, m13 | | |
| 1.9 Live connectors | m8, m9, m13 | | |
| 1.10 Backups & restore drill | m13 | | |
| 1.11 APNs & iPhone build | m12 | | |
| 1.12 Sign in & registration | m2, m12, m13 | | |
| 2.1 Morning routine | m10 | | |
| 2.2 Night-before check-in | m10, m11, m12 | | |
| 2.3 Lock approval & Face ID | m2, m3, m7, m12 | | |
| 2.4 Approval reject & expire | m2, m12 | | |
| 2.5 Delegated area approvals | m2 | | |
| 2.6 Reminders, timers, lists | m6, m12 | | |
| 2.7 HA zones & location | m6, m10 | | |
| 2.8 Media & Sherpa | m8 | | |
| 2.9 Memory privacy & forget | m5 | | |
| 2.10 Note editing & proposal | m5 | | |
| 2.11 Web research & taint | m9 | | |
| 2.12 Discord & /link flow | m0, m3, m11 | | |
| 2.13 Guest experience | m0, m2, m11, m12 | | |
| 2.14 Long answers & Continue | m11, m12 | | |
| 2.15 Notes by id, timers, Back to More | m12b | | |
| 2.16 Web app after the restyle | m12b | | |
| 2.17 The real bedroom light | m12b | | |
| 2.18 Light routines | m12b | | |
| 2.19 Wardrobe | m12b | | |
| 2.20 Inviting someone | m12b | | |
| 2.21 Services, System and Usage | m12b | | |
| 2.22 Hold to talk | m12b | | |
| 2.23 Sign in on web and iPhone | m13 | | |
| 3.1 Offline chat queue | m12 | | |
| 3.2 Push routing | m12 | | |
| 3.3 Device lifecycle | m12 | | |
| 3.4 Second phone gate | m12 | | |
| 3.5 Face ID reset invalidation | m12 | | |
| 3.6 Strict HTTPS in preview | m12 | | |
| 3.7 Private data boundary | m5, m9 | | |
| 3.8 Gateway timeout & crash | m0, m3 | | |
| 3.9 Person remove grace period | m5, m6 | | |
| 3.10 60 fps & Reduce Motion | m12 | | |
| 3.11 Full evals suite | m4, m5, m6, m8, m9, m10, m11 | | |
| 3.12 Sign-in refusals | m13 | | |
| 3.13 One browser, two people | m13 | | |
| 3.14 What answers from where | m13 | | |
| 3.15 Posters and reinstall | m13 | | |
| 3.16 Monthly restore drill | m13 | | |
