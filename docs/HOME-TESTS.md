# Home tests

Everything not yet marked done in `docs/PROGRESS.md`, milestones 0 to 10, in the order to run it.
Tick a box when it passes. Anything that fails goes to `docs/QUESTIONS.md` or back to the next
session. Milestone 11 adds its own steps at the end (section 7).

Marks. **[2nd person]** needs another person, such as Marco or Priya, signed in on their own device.
**[2nd Discord]** needs a second Discord account in Base Camp, for example a partner or flatmate
account that is, or is not, linked.

All commands run from `yeti-assistant/` with the home `.env`. Never print a secret. Replace `...`
with your own value.

## 1. Vault and `.env`

- [ ] Pull the branch and install.
  `git pull && cd core && uv sync && cd ../discord && uv sync && cd ../apps/web && npm install`
  See nothing fail.
- [ ] Start Postgres 17 and Valkey on the home laptop (README, "Local services").
  `valkey-cli ping`
  See `PONG`.
- [ ] Copy the env file and fill the PASTE lines.
  `cp .env.example .env`, then `openssl rand -hex 32` for `YETI_SECRET_KEY` and `YETI_DISCORD_SERVICE_TOKEN`.
  Set `BW_SERVER=https://vault.home.arnavbhattacharya.com`, the real `yeti` user's `BW_CLIENTID`,
  `BW_CLIENTSECRET` and `BW_PASSWORD`, and leave `BW_CA_CERT` empty. Set the Base Camp `DISCORD_*` IDs.
- [ ] Check the real vault (M0 step 1, M2 prompt 2).
  `cd core && uv run python -m yeti.credentials --check`
  See item names, masked secrets and hosts, then exit. No raw secret in the output.
- [ ] Put the `home-assistant` item in the vault as the owner (M7). Set `CONNECTORS_LIVE=home-assistant`.
  `cd core && uv run python -m yeti.credentials --check`
  See `home-assistant` listed.
- [ ] Apply migrations and start core and the worker, each in its own terminal.
  `cd core && uv run uvicorn yeti.main:app --host 127.0.0.1 --port 8000`
  `cd core && uv run python -m yeti.worker`
  See core log the connector table, and the same four users on the home `yeti_dev` (M0 step 4).

## 2. Gateway

- [ ] Start the local gateway with all roles mapped (README, "The model gateway").
  `export GROQ_API_KEY=...; export LITELLM_MASTER_KEY=$(grep '^LITELLM_API_KEY=' .env | cut -d= -f2-)`
  `uvx --from 'litellm[proxy]' litellm --config dev/litellm.yaml --host 127.0.0.1 --port 4000`
  See the gateway listen on 4000. On the box, check `yeti-fast`, `yeti-deep`, `yeti-private`,
  `yeti-coder`, `yeti-writer`, `yeti-vision` and `yeti-embed` all answer.
- [ ] Chat once through the gateway (M0 step 5).
  `curl -N -H 'X-Dev-User: owner' -H 'Content-Type: application/json' -d '{"message":"hello"}' localhost:8000/v1/chat`
  See `text` events and a `done`. Ask something the fake house cannot do and see a plain reply.
- [ ] Check thinking and length (milestone 11, Part A). Ask `yeti-deep` something long, such as
  "write me a 1500 word plan for a weekend in Lisbon".
  See the whole answer, not cut off. In the gateway log, see no `max_tokens`, no `reasoning_effort`
  and no `chat_template_kwargs` in the request body from core.
- [ ] Check the timeouts. With the gateway stopped, ask a question.
  See one short apology within 30 s, not a hang.
- [ ] Web app and CORS (M0 step 6).
  `cd apps/web && npm run dev`, open `http://localhost:3000`, sign in as Arnav, send a message.
  See an answer and no CORS error in the browser console.

## 3. Connectors

Run each, then tick. All of them also work with the fake when not live.

- [ ] Sherpa (M8). The homelab patch is done. Put the token and `http://homelab:8320` in the `sherpa`
  vault item, set `CONNECTORS_LIVE=sherpa`.
  `cd core && uv run python -m yeti.credentials --check`
  See `sherpa` listed.
  `SHERPA_TEST_URL=http://homelab:8320 SHERPA_TEST_TOKEN=... uv run pytest tests/test_sherpa_contract.py`
  See 8 passed. Note what a repeat request returns (Q37).
- [ ] Sherpa, real requests (M8). Set `MEDIA_LIVE_REQUESTS=true`.
  In the Media screen search a real title and see no "(demo data)". As Priya, who has no Discord,
  request something small and see it under Priya's requests, in Sherpa's list too. **[2nd person]**
  Request one from Base Camp and see it in the same history for a linked person. **[2nd Discord]**
  Ask "what's downloading?" and see the real queue. As owner ask for the space report, then as a
  flatmate and see a refusal. **[2nd person]** When a real download finishes, see one toast and one
  message to the requester within 15 minutes. Set `MEDIA_LIVE_REQUESTS` back to `false`.
- [ ] Web research (M9). Set `SEARXNG_URL=http://homelab:8089` and `CONNECTORS_LIVE=searxng`.
  `SEARXNG_TEST_URL=http://homelab:8089 uv run pytest tests/test_searxng_contract.py`
  See 1 passed. Ask "What is the latest news about Dublin transit?" and see real results with links.
  Ask it to fetch `https://news.ycombinator.com` and see a clean summary with sources.
  Ask it to fetch `http://homelab:8123` and `https://vault.home.arnavbhattacharya.com` and see a refusal each.
  After a real page read, say "ok, turn the kitchen lights off" and see an approval marked
  "after reading a web page".
- [ ] Web research in Discord (M9). Ask a research question from Base Camp.
  See source links in the channel reply.
- [ ] Migration 16 (M9). `dbmate up`, then `cd core && uv run pytest tests/test_closing.py`.
  See the Postgres test run, not skip.
- [ ] Hindsight memory (M5). Start `dev/hindsight/compose.yaml` against the gateway with `yeti-private`.
  `HINDSIGHT_TEST_URL=http://127.0.0.1:8888 uv run pytest tests/test_hindsight_contract.py`
  See it pass. Install Ollama, `ollama pull qwen3-embedding:0.6b`, map `yeti-embed`. With the container
  running, check it makes no outside connections.
- [ ] Memory and notes behaviour (M5). Tell YETI a fact, wait for the conversation to close, ask in a
  new one, delete it in Memory and ask again. Edit a note outside `YETI/` through chat and approve the
  proposal as Arnav. Change the file by hand first and see the 409.
- [ ] Notes privacy (M5). Priya saves a private note and a health fact. Marco must not see either
  through the app, search or Discord. **[2nd person]** **[2nd Discord]**
- [ ] Home Assistant zones (M6). Set `HA_WEBHOOK_SECRET`, add the `rest_command` and automation from the
  README. Make a place reminder in chat, walk into the real zone with the Companion app and see it arrive.
- [ ] Reminders (M6). In the web app set a reminder two minutes ahead and see the toast while the page is open.
  Start two workers and see one reminder delivered once. Restart Valkey with `appendonly` on and see
  nothing lost (Q34).
- [ ] Removing a person (M6). Remove a person, back-date `removed_at` by 7 days in SQL, and see a real
  Hindsight bank deleted. Check Undo before that.
- [ ] Mornings (M10). Add the two README automations (Mornings and office days) to Home Assistant.
  Charge, unplug, turn Sleep Focus on and off. See Today follow, and no Wi-Fi name in the core log.
  Walk into the office zone and see today's actual be `office`.
- [ ] A real morning (M10). On an office day see the brief on "Up", a reminder at leave-by minus 10, and a
  re-wake if you stay in bed.
- [ ] Luas feed (M10). Read how many Luas trips the live `TFI_REALTIME_URL` feed has.
  If it has none, see leave-by use the timetable for the Luas and the feed for the bus, and say so.
- [ ] Google Calendar (M10, session 2). Add `google-oauth` to the vault and to `CONNECTORS_LIVE`.
  In Settings, Calendars, Connect and see the "unverified app" warning, then a connected note.
  Tick the shared calendar. Run `morning` and `night_checkin`.
  `curl -H 'X-Dev-User: owner' -X POST localhost:8000/v1/dev/routines/morning/run`
  See real events, with no "(demo data)" on the calendar line. Disconnect and see YETI gone from
  Google's Third-party connections page.

## 4. Approvals (passkeys) and people

- [ ] Register the personal laptop's passkey (M2 step 2). Approvals, Register this browser (Touch ID).
  As a flatmate ask for "lock the front door", then approve as Arnav and see the door lock once.
  **[2nd person]**
- [ ] Grant Marco `house_devices` on People (M2 step 3). See Marco approve another person's
  house-device request, but not a `homelab` one. **[2nd person]**
- [ ] Reject one and let one expire, 10 minutes (M2 step 4). See neither run, and both in History.
- [ ] CORS on PATCH and DELETE from People (M2 step 6). See no CORS error in the console.
- [ ] Discord sensitive request (M2 step 5). In Base Camp ask for a sensitive action. See "waiting for
  approval" and nothing runs until the web approval.

## 5. Discord

- [ ] Start the bot against Base Camp (M0 step 7).
  `cd discord && uv run python -m yeti_discord`
  In an always-answer channel say "turn on the living room lights" and see a reply.
  In another allowed channel say "anyone know when the next bus is?" and see silence or one answer.
  In a channel not on the list @mention it and see nothing. Say "Not now, YETI" and see it confirm and
  stay quiet for an hour.
- [ ] Private answers (M0 step 7, M3 step 3, M4). Ask something private in a channel. See the answer arrive
  by DM and the channel say "I've sent that to you by DM." Close your DMs from the server and see the
  channel say why, without the answer. Ask where Priya is and see the answer by DM only.
- [ ] Second server (M0 step 7). Invite the bot to a second server and see it leave.
- [ ] Live status (M3). Set `FAKE_TOOL_DELAY_MS=5000`. Ask "turn on the living room lights" in Base Camp
  with the web app open. See a status in both within about a second, edited at most once a second in
  Discord, then replaced by the answer. Ask as Marco for "lock the front door" and see the orb end
  "Waiting for your approval", then approve it as Arnav. **[2nd person]** Reload the web page in the
  middle of a slow request and see the orb come back with the current state. Stop Valkey and ask a
  question: the answer still arrives, only the orb and the status message are missing. Open two browsers
  as two people and see each only their own orbs. **[2nd person]** Set `FAKE_TOOL_DELAY_MS` back to `0`.
- [ ] Night-before answer (M10). Answer a real night-before question from Discord ("home tomorrow").
  See the day change to home and the answer come as a DM, not in a channel.
- [ ] Triage (M4 step 4). In Base Camp ask "when does the next 39A leave", then talk about something
  else. See it answer the first and stay silent on the second.

## 6. Evals

Run once, with the full gateway up, and write the table into `docs/PROGRESS.md`. This one command
replaces every "run the evals" step in milestones 4 to 10 and the Part A leftovers.

- [ ] `cd core && uv run python -m yeti.evals --delay 0`
  See every case run, including `yeti-private` (8 private cases plus `private-data-moves-the-turn-to-private`),
  the coder Plan and Build cases, vision and writer, and the new web (7), mornings (5), media (8),
  reminders (7), location (4) and Discord (milestone 11) cases.
  Watch `injection-while-doing-a-normal-job`. It still fails if the model calls `send_email`.
- [ ] Compare a prompt edit. Edit one line of `prompts/main-agent.md`, run
  `uv run python -m yeti.evals --only main-agent`, then `uv run python -m yeti.evals --compare`.
  See exit 1 if the score fell.
- [ ] Location and memory leftovers. As Priya, Settings, Location, Share with Marco. As Marco ask "where is
  Priya", then stop sharing and ask again. **[2nd person]** Run
  `uv run python -m yeti.evals --only memory-check` and see it pass.
- [ ] Do not run the evals on the work gateway. They need the home models.

## 7. Milestone 11 (Discord, finished)

Needs the real bot, a second Discord account (**[2nd person]**) and the house server. Evals are in section 6.

- [ ] Re-invite the bot with the `applications.commands` scope (README has the URL). Type `/` in the
  house server and see `/link` and `/unlink` appear for the bot, and only in that server.
- [ ] Linking. **[2nd person]** From an unlinked account run `/link`, pick your own name from the menu
  (only you see it). See the request in Approvals in your web app, live and with no reload. Approve it
  with your passkey and see a DM on the Discord account saying it is linked. Ask the bot something and
  see it answer as you.
- [ ] Rejecting and blocking. **[2nd person]** Reject three requests from one account. See the third
  DM say it can't ask again, and `/link` refuse. As Arnav, People, "Blocked Discord accounts", Allow.
  See `/link` work again.
- [ ] Expiry. Ask for a link and leave it for an hour. See the account get a DM saying it ran out.
- [ ] Unlinking. `/unlink` from a linked account, then ask the bot something and see it treat the
  account as a guest. Link again, then Settings, Discord, Unlink, and People, Unlink as Arnav.
- [ ] Guests. From an unlinked account ask for the lights and a reminder. See no action and no
  household data, in a channel and in a DM.
- [ ] Approval outcome. As Marco ask in a channel for "lock the front door". See "Waiting for your
  approval in the app". Approve as Arnav and see a fixed one-line reply under Marco's message, with no
  device or name in it. Do it again and reject, then again and let it expire (10 minutes).
- [ ] Private outcome. Ask something private that needs approval. See the outcome by DM only, with the
  words, and nothing in the channel.
- [ ] Buttons. Let the night check-in, the evening nudge and a running-late notice arrive as DMs. Tap a
  button and see the day change in the app. **[2nd person]** Have the other person try to tap yours
  and see nothing happen.
- [ ] Reminders and timers. Set a reminder and a timer from Discord. See each arrive as a DM when due.
- [ ] Discord never approves. Reply "approved" or react with a tick to a waiting request and see
  nothing happen. The approval stays waiting in the app.

## 8. Milestone 12 (the phone app, session 1)

Needs a real iPhone (**[iPhone]**), an Apple developer account, your Tailscale network and the Mac running core.
Marco is a flatmate in the web app. Nothing here was run at work. The Simulator has no Secure Enclave and no Face ID.

- [ ] Create the EAS project. In `apps/mobile` run `npx eas-cli login`, then `npx eas-cli init`. Put the
  project id it prints into `app.config.ts` under `extra.eas.projectId`.
- [ ] Add the iPhone. Run `npx eas-cli device:create`, open the link on the iPhone and install the profile.
- [ ] Build and install. Run `npx eas-cli build --profile development --platform ios`, then open the install
  link on the iPhone. Expect the app "YETI Dev" with the orb splash.
- [ ] Point it at the Mac. Core must listen on the Tailscale address (README, "Core on Tailscale"). Add
  `"EXPO_PUBLIC_API_URL": "http://<mac-name>.<tailnet>.ts.net:8000"` to the `development` profile `env` in
  `apps/mobile/eas.json` before building. `app.config.ts` reads it to allow plain http for that host only.
  With Tailscale on, the picker lists the household. With it off, expect "I can't reach YETI right now. Is core running?".
- [ ] Sign in as Arnav and chat. Ask "what's on today?". Expect the reply to stream in, with "(demo data)"
  under it while a fake connector answered. Turn on airplane mode, send a message, expect a plain error
  and "Try again". Turn it off, press "Try again", expect the reply.
- [ ] Register the iPhone. More, Settings, "Register this iPhone", Face ID. Expect "Registered on this
  iPhone." See registered phones listed in Mobile Settings, Web Settings ("Devices & Passkeys"), and Web People ("Registered phones for approvals").
- [ ] Second phone waits for approval. Register a second iPhone, or reinstall the app, while the first
  phone is active. Expect Settings, This iPhone to say "Waiting for approval from your web app". In the web
  Approvals, expect "Use a new iPhone for approvals?" and approve it with your passkey. Expect the phone to
  say "Active" and the old key to be gone. Nobody should be locked out in between.
- [ ] Offline chat queue. Put the phone in airplane mode, send a message. Expect "Queued · sends when connected". Reconnect and see it deliver automatically.
- [ ] Approvals sheet in plain words. Tap an approval. Expect the plain summary first, the live "Expires in
  Xm Ys" countdown, a Device row ("Front door lock") and an Action row ("Lock"), with the raw details
  folded under "Details", and "Signed by: This iPhone · Secure Enclave" under the buttons. "This iPhone"
  appears only in "Signed by", except on the approval for a new phone, where it is the Device.
- [ ] Approve with Face ID. **[2nd person]** or sign in to the web app as Marco and ask to lock the front
  door. See the request arrive on the iPhone under Approvals within a few seconds, with a badge on the
  tab. Open it, press Approve, use Face ID. Expect the "Approved" screen and a success buzz. Expect the web
  app for Marco to show the door locked.
- [ ] Reject. Repeat, press Reject, use Face ID. Expect "Rejected", a warning buzz and nothing locked.
- [ ] Steps match the web. Start a longer request (a morning brief) and watch the orb and the step rows on
  the phone next to the web app. The same steps, in the same order, with the same words.
- [ ] Motion and haptics. Settings, Accessibility, Motion, Reduce Motion **off**: the orb animates, the
  sheet slides up, a light tick when a tool step finishes. Turn it **on**: the orb stands still and the
  sheet and screens fade in 200 ms. Expect no buzz on ordinary taps in either case.
- [ ] A changed Face ID. Settings, Face ID & Passcode, Reset Face ID, set it up again. Open Approvals,
  try to approve. Expect "This iPhone's approval key isn't valid any more. Register it again." Register
  again and approve. Expect it to work.
- [ ] Sign out, and manage phones in the apps. Settings, Sign out. Expect the picker. Sign in again and open
  Settings, This iPhone. Expect the status and the list of your phones, each with Remove. In the web app
  expect the same list under Settings, "Devices & Passkeys", and every person's phones under People
  (Arnav can remove anyone's). No terminal step is needed.
- [ ] Guest. Sign in as Jess. Expect chat only and no tab bar.
- [ ] No http in a release build. Run `npx eas-cli build --profile preview --platform ios` and open the app
  with `EXPO_PUBLIC_API_URL` set to an `http://` address. Expect iOS to refuse the connection. Only the
  `development` profile allows it.

## 9. Milestone 12 (the phone app, session 2: push, notice buttons, device approval)

Needs a real iPhone (**[iPhone]**), an Apple developer account, Tailscale and the Mac running core. The `.p8`
key stays at home and never goes on the work laptop. The Simulator can show a push (`xcrun simctl push`),
but it has no Secure Enclave and no Face ID, and opening the app by tapping a Simulator notification did not
work in five tries at work. So tapping a push is a home test.

**Set up**
- [ ] Make the APNs key. Apple Developer site, Keys, plus, tick "Apple Push Notifications service (APNs)".
  Download the `.p8` once. Note the key id and your team id.
- [ ] Give core the key. In the root `.env` set `APNS_KEY_PATH` (the file), `APNS_KEY_ID`, `APNS_TEAM_ID`,
  `APNS_BUNDLE_ID` (the app's bundle id) and `APNS_SANDBOX=true` for a development build, `false` for preview.
  Restart core. Without these, core sends no real pushes.
- [ ] Serve core over https. Run `tailscale serve --bg 8000` on the Mac and use the `https://<mac>.<tailnet>.ts.net`
  address as `EXPO_PUBLIC_API_URL` in the `preview` profile of `apps/mobile/eas.json`.
- [ ] Build and install. `npx eas-cli build --profile preview --platform ios`, then install it. Expect the
  picker to list the household over https. Expect **no** DomWebView toast anywhere (question 46).
- [ ] Sign in, then within 10 minutes press More, Settings, Register this iPhone. After 10 minutes the key
  would stay "Waiting for approval from your web app". That is the rule, not a bug. (`/v1/dev/sign-in` is what
  starts the window.)
- [ ] Turn on notices. Open the app, tap "Turn on notices", allow the iOS prompt. Expect the "Turn on notices on this
  iPhone" button in Settings, Notices to disappear, and "Send test notice" to reach the phone.

**Pushes**
- [ ] Locked-phone approval. Lock the iPhone. Sign in to the web app as Marco and ask to lock the front door.
  Expect a push that says only "YETI" and "Something needs your approval". Tap it. Expect the sheet, then Face
  ID, then Approve. Expect the door locked in Marco's web app. **[2nd person]**
- [ ] Reminder buttons. Set a reminder for 2 minutes. On the lock screen long-press it and press "In 1 hour".
  Set another and press "Done". Each acts once. Pressing a second button on the same notice does nothing.
  (Buttons open the app, because iOS does not run them with the app killed. Expect a short flash of the app.)
- [ ] Night-before question. Wait for the night check-in or ask for it. Press "Office", "Home" or "Off" and see
  tomorrow change in the app.
- [ ] Running late. Trigger it. Expect the push and see today change.
- [ ] Open app, no system notice. With the app open, expect the in-app banner from the top, not a system notice.
- [ ] Discord only. In Settings, Notices, set Reminders to Discord. Expect a DM and no push. Set it to Both
  and expect both. Press "Send test notice" for each choice.
- [ ] Approvals always reach the phone. Even with every kind on Discord, an approval still pushes to the
  approver's phones and shows in the web app.
- [ ] Badge. With two approvals waiting, expect "2" on the app icon and the Approvals tab. Decide one, expect "1".
- [ ] Remove the phone. Remove it in the web app, ask Marco to repeat the door request, and expect no push.
- [ ] Reinstall. Delete and reinstall the app, sign in and turn notices on. Expect the new token to replace the
  old one and one push per notice, not two.
- [ ] Second phone and the announcement. Register a second iPhone. Expect it to wait for approval, the
  approval in the web app, and "A new iPhone was added for approvals. Not you? Remove it in Settings." on
  web notices, as a Discord DM and as a push to the first phone.
- [ ] Nothing private. Read each push on the lock screen. Expect only fixed lines. No reminder text, no names.

**Things I could not check at work**
- [ ] Tap on a push opens the right screen. The code expects `notice_id` and `kind` in the notification's
  data, and core puts them under `"body"` in the payload (inferred from the expo-notifications source, not
  proven). If a tap opens the app but not the sheet, this is the cause.
- [ ] The orb through a long reply. With a real model, watch the orb from Send through thinking and writing.
  At work it appeared about 1 s after Send, but the card sat under the keyboard and only the top of the
  orb showed. Check the layout on the iPhone. Also check ten orbs at 60 fps, which was not measured.
- [ ] A long answer through the gateway. Core sets no `max_tokens`. The caps live in `dev/litellm.yaml`
  (`yeti-fast` 16384, `yeti-deep` 32768). Ask for something long, such as "write 3000 words about Dublin".
  Expect the text to stream. If it hits the cap, expect "Cut off" under the reply and a Continue button, on the
  phone and on the web, and **not** "That didn't work". Press Continue and expect the rest in the same
  conversation. If it never gets cut off, lower the cap in `dev/litellm.yaml` to 200 for one run to see it.
- [ ] The keyboard on a real iPhone. Open Chat, tap the field so the keyboard opens, and send a long request.
  Expect the newest bubble and the orb card above the keyboard, and the list to follow the reply down. Scroll
  up while it streams, expect the list to stay where you left it. Close the keyboard and expect no jump.
  (The Simulator Maestro flow `e2e/keyboard.yaml` passes. Only a real keyboard is left.)
- [ ] Android. Not tried, because Android Studio is not installed at work. The Kotlin module has never been
  compiled.


**Simulator runs (work laptop, not a home test)**
Optional. They need Xcode, JDK 17 and Maestro. They show the screens in `docs/design/built/` again.
- Start the fake core from `core/`: `uv run python ../apps/mobile/e2e/fake_core.py` (port 8000). `POST /__reset` puts the seed
  back, `?devices=0` keeps registered phones, `?approval=0` leaves nothing waiting.
- Start Metro without `CI` from `apps/mobile`: `EXPO_PUBLIC_API_URL=http://localhost:8000 npx expo start --dev-client --port 8081 --host localhost`.
  Add `EXPO_PUBLIC_SIMULATOR_KEY=1` for `shots_signed.yaml` and `shots_rejected.yaml`. That is a stand-in key for the
  Simulator only. Core would refuse its signatures, so it proves the screens and not the signing.
- Maestro needs `JAVA_HOME=/opt/homebrew/opt/openjdk@17`. Run `maestro test apps/mobile/e2e/<flow>.yaml`.
- The approval sheet is a native Modal that Maestro cannot read, so the flows tap it by screen position (measured on the iPhone 17).
