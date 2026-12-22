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

+ Signals: bed load cells, radar zones, ensuite motion, phone charger, iOS alarm and Sleep Focus, voice reply.
+ Fitbit sleep data only confirms afterwards; it never triggers a change of state.
+ Asleep · in bed, phone charging, · no movement
+ Stirring · alarm stopped, Sleep Focus · off, or phone off charger
+ Up: brief and plan · out of bed 15 min, ensuite · or desk activity, or says yes
+ Back asleep · in bed and still 10 min, · within 90 min of Up
+ Re-wake · office days only: voice, · then the phone alarm
+ Asleep → Stirring
+ Stirring → Up: brief and plan
+ Up: brief and plan → Back asleep
+ Back asleep → Up: brief and plan
+ Back asleep → Re-wake
+ Re-wake → Stirring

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
4. **Approve:** YETI applies the change, notes it in `YETI/Changelog.md` and re-indexes the note. **Edit:** opens the note in Obsidian (comes with the skill proposals in P1, using an OBSIDIAN\_VAULT\_NAME setting; until then the apps offer Approve and Reject only). **Reject:** YETI records the rejection so it doesn't propose the same thing again.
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

Everyone in the house reads a shared note, and only its author edits it. Its author, Arnav, or someone he has granted shared notes may delete it. A personal note is read, edited and deleted by its author only.

## Raising the budget

1. At 80% of the monthly cloud cap Arnav gets a notification. At 100%, cloud fallback stops and YETI stays on local and free models.
2. The Usage screen offers **Raise this month** (a one-off amount that resets on the 1st) or **Change monthly cap** (permanent).
3. Either needs Face ID. YETI updates the LiteLLM budget and records the change in `budget_changes`.

## Wardrobe

1. Arnav photographs each item on its own, with nobody wearing it, with the phone’s own camera. Immich uploads it from his phone, and he adds it to the album "Clothes", which his Wardrobe Engine on the K8 Plus reads and tags. YETI’s Wardrobe screen then shows the new item with the Engine’s tags for him to correct. YETI never takes, picks or uploads photos, so the app asks for no camera or photo-library access.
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
