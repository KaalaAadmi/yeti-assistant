# Session prompt: finish milestone 12 session 1, then session 2 (push, notice buttons, internal build)

Start the session as `AGENTS.md` section 4 says:
1. `git pull`.
2. Read `AGENTS.md`, `docs/QUESTIONS.md`, the last entry of `docs/PROGRESS.md` and
   `docs/HOME-TESTS.md`.
3. Record the starting commit right after the pull.

I've re-exported the spec (Data model, Connectors and API, Roadmap). It now has your device routes
and migration 22, the decided rule for approving new phones, the session 2 routes, and milestone
12 split in two.

Everything stays on `m12-phone`. Push every commit. Don't merge to `main`: milestone 12 closes
after my home tests.

## My home results for session 1

<!-- Arnav: paste your results for HOME-TESTS.md section 8 here, or write "not run yet". -->
not run yet.

## Part A: finish session 1 (small commits)

1. **Fix anything** that failed in my results above. If I haven't run them yet, do the rest of
   Part A anyway. On top of that, two things from my first try on the iPhone:
   - **Scrolling up.** `b4dab60` fixed messages vanishing, but I also couldn't scroll up.
     - Add a Maestro flow (A8) that sends 15 messages to the fake core, scrolls to the first one
       and checks it's visible.
     - It should also check that the list stays at the bottom while a reply streams in, unless I've
       scrolled up.
     - Fix whatever it finds.
   - **The orb with a real model.** After A7, point `LITELLM_BASE_URL` at a working gateway. Check
     that the orb shows from the moment I send, through thinking and writing, and not only after
     the reply. With no gateway, check that a request that fails in about 70 ms still shows the
     orb, if only briefly, then the failed state.

2. **A new phone must be approved by one the person already has.** Today any session that can
   call `POST /v1/devices` can register a key and then approve things as that person. A stolen
   session, or the dev header on a misconfigured box, would be enough to approve door locks. The
   spec's Data model now has the rule:
   - A key has a status: `pending`, `active` or `removed`. Only an `active` key can sign.
   - A new key, or a key replacing an old one, starts `pending`. It creates an approval of a new
     kind, `add_device`, owned by the same person. The card reads: "Use a new iPhone for
     approvals?", with the device name and when it was added.
   - Only that person's existing passkey or another `active` phone can decide that approval. Not
     Discord, the dev header, the service token, Arnav, or anyone else. The approval records which
     key signed it.
   - **First method:** a person with no passkey and no active phone may activate their first one
     straight away, but only within 10 minutes of signing in. With the dev login, that's the
     login time; with Authentik later, it's the token's `auth_time`. After 10 minutes the key stays
     `pending`, and the app says "Approve this iPhone from the web app with your passkey".
   - **Replacing a key:** the old key stays active until the new one is active, so nobody locks
     themselves out. Then the old one is removed. A key invalidated by a Face ID change can't
     sign anyway, so that person approves the new one from the web app.
   - **Every add and every removal** is announced on the person's other channels: the web app's
     notices, a Discord DM if linked, and, after Part B, a push to their other phones. The
     announcement reads "A new iPhone was added for approvals. Not you? Remove it in Settings."
   - **Removing** needs no approval. The person removes their own phone; Arnav removes anyone's.
     Each removal is logged and announced.
   - **Tests, with mutation checks as in milestone 11:**
     - with a passkey present, a session alone can't make an active key;
     - a `pending` key can't sign;
     - another person's key can't activate it;
     - the first-method window expires;
     - a replacement keeps the old key working until the new one is active;
     - the announcement goes out.
   - **One source of truth:** say whether migration 22 used the milestone 2 seam,
     `devices.approval_pubkey`, or a new `device_keys` table. If both now exist, make one of them
     the source of truth and explain the choice.

3. **Devices in both apps.** `AGENTS.md` now says nobody needs a terminal except for
   maintenance. `HOME-TESTS.md` section 8 has two `curl` steps for this, and they have to go.
   - **Phone, Settings → This iPhone:** the status ("Active", "Waiting for approval from your
     web app" or "Not registered") and a list of the person's phones, each with Remove.
   - **Web, Settings → Devices and passkeys:** the same list with Remove. The `add_device`
     approval shows in web Approvals with the passkey.
   - **People → a person:** their phones, which Arnav can remove.
   - Replace the two `curl` steps in `HOME-TESTS.md` with these screens.

4. **The Approvals sheet must show what is being signed.** Show the summary, then the Device and
   Action rows from the approval's stored action, as in `docs/design/ios/`. Add the screenshot
   when there is one, and the expiry countdown. A person must see exactly what Face ID signs.
   "Signed by" alone isn't enough.

5. **The Settings rows left out.** These use the same routes as the web app:
   - Address: the home address the commute uses, wherever the web app keeps it.
   - Mornings: the brief, and "Ask about tomorrow".
   - Calendars.
   - Location sharing.
   Notices comes in Part B.

6. **Offline queue.** A message sent while offline shows "Queued · sends when connected".
   - Queued messages are kept in memory only, never on disk, because they may be private.
   - They are sent in order when `expo-network` reports the connection is back.
   - If the app is killed, they're gone.
   - Test both cases.

7. **The orb, drawn natively (answers questions 45 and 46).** Draw it with `react-native-svg`
   and Reanimated. Both are already installed, so there's no new dependency.
   - **Why:** each orb is a whole web view today. That gives the lighter square, the clipped glow,
     the DomWebView toast (now seen on the real iPhone too), and an orb that appears only after its
     page loads, often after a fast request has already ended. Later screens show many orbs at
     once (sub-agent rows, History, the chat list), and a web view each doesn't scale.
   - **One component:** `Orb({ state, size })`, built from three radial gradients:
     - the body: highlight, body and edge colours;
     - the glow: the body colour at the state's glow strength, fading to fully transparent at its
       edge;
     - a small white highlight, fading out at its edge.
     Use gradients that fade to transparent, not blur filters, so the look doesn't depend on
     filter support.
     The reference CSS stays the source of the look. Put a comment in the component that points
     to it, and to `DESIGN.md` section 4.
   - **Glow room:** draw in an area twice the orb's size, with the orb centred. Use negative
     margins so the layout still sees only the orb's size, and the glow is never clipped.
   - **Motion:** from the tokens: breathe 2.4 s, swirl 1.6 s for tools, one pop on done, still on
     failed. With Reduce Motion on, every state stands still.
   - **Colours:** from `tokens.json` `orbStates`. `writing` is already there (#FFD0B8, #FF8A65,
     #FF4F8B), so nothing is invented.
   - **Glow strength:** add an `orbGlow` object to `tokens.json` with the glow's opacity per
     state: idle 0.25, thinking 0.6, tools 0.65, writing 0.55, waiting 0.5, done 0.4, failed 0.45,
     private 0.45. The glow uses the body colour (the middle one) at that opacity. Write the same
     values into `DESIGN.md` section 4, and remove the "invented" note from `build.mjs`.
   - **Clean up:** remove the `'use dom'` orb and the packages only it needed (`@expo/dom-webview`,
     `@expo/metro-runtime`, `react-native-web`). Before removing each one, check nothing else uses
     it, and say what you removed.
   - **Tests:**
     - each state's colours come from the tokens;
     - Reduce Motion stops the animation;
     - with ten orbs on one screen, measure with the Performance Monitor whether the Simulator
       holds 60 fps, and report the number.

8. **The screens you couldn't capture.** `simctl` can't tap, but Maestro can.
   - Install the Maestro CLI as its documentation says. Write flows in `apps/mobile/e2e/` that run
     against the fake core, tap to each screen and `takeScreenshot`.
   - **Capture:**
     - Chat working;
     - Approvals with items;
     - the sheet;
     - approved and rejected;
     - the Simulator refusal;
     - offline with a queued message;
     - the full Settings;
     - This iPhone with the device list.
   - **Retake** the eight existing screenshots after the orb change.
   - **Keep the flows:** they are the phone's end-to-end tests from now on.
   - **If Maestro can't be installed** on the work laptop, say so. Instead, add a development-only
     screen gallery route that shows each screen with fake data. It must never be in `preview` or
     `production` builds, and a test must check that.

9. **Questions.** Mark these ANSWERED in `QUESTIONS.md`:
   - **Q44:** keep your module (option A) and revisit `expo-secure-enclave` at 1.0. Put the key
     label, the message format and the error names in one shared constants file. Add a test that
     the Swift and Kotlin sides and core all use them.
   - **Q45:** option B. Draw the orb natively with `react-native-svg` and Reanimated (A7).
   - **Q46:** option C, now. Don't wait for the gateway: the orb goes native in A7 whatever the
     gateway shows. Once the web views are gone, check on the iPhone that the toast is gone too.
     If it isn't, the cause lies somewhere else: find which native call hits the removed view and
     report it.

10. **Small fixes.**
    - **Test counts:** your reply says core passed 1018 and skipped 13. `PROGRESS.md` says 1017
      and 14. Run the suite again and correct whichever is wrong.
    - **Real sign-in:** your notes put it in session 2. It is milestone 13, together with the web
      app. Correct that wherever you wrote it.
    - **Attach and Voice missing from phone Chat:** that's build status, not a spec change. Keep
      it in `PROGRESS.md` under "Where the build differs from the designs".

## Part B: milestone 12, session 2 of 2

**Done when:**
- Marco asks to lock the front door. The request reaches my locked iPhone as a push.
- Tapping it opens the sheet, and Face ID approves.
- A reminder arrives as a push, and Done and "In 1 hour" work from the notification.
- The `preview` build runs on my iPhone over https.

The whole household installing the app waits for milestone 13, because flatmates reach core
through the Cloudflare Tunnel, which comes with production.

Write `docs/28-m12-session-2-plan.md` first and keep to it.

### Facts and limits

- **Push goes straight to Apple (APNs) from core**, over HTTP/2 with token auth: the `.p8` key,
  its key id, my team id and the bundle id.
  - Those secrets exist only at home. Never put them on the work laptop.
  - Put it behind a `PushSender` interface, with a fake for every test.
  - Choose a small library or plain HTTP/2 client and say why.
  - Android (FCM) comes later through the same interface.
- **The app sends the native APNs token**, from `expo-notifications`
  `getDevicePushTokenAsync()`. Not Expo push tokens: Expo's push service is not in the path.
- **A push carries no content.**
  - The title is "YETI".
  - The body comes from a fixed list, one line per kind:
    - "Something needs your approval";
    - "Reminder";
    - "Your morning brief is ready";
    - "Office or home tomorrow?";
    - "You're running late".
  - Besides that, it carries only the notice id, the kind and the badge count. No names, rooms,
    amounts or wording.
  - The app fetches the details with the session after the person opens it.
- **Buttons:**
  - **Reminders:** Done, "In 1 hour".
  - **Night-before question:** Office, Home, Off.
  - **Running late:** "Go in", "Work from home".
  - Every button needs the phone to be unlocked (`isAuthenticationRequired`).
  - **Approval notices have no buttons.** Tapping one opens the sheet. A button can never decide
    an approval, and core refuses an action on an approval id.
- **Running a button's action without opening the app:** check in the `expo-notifications`
  documentation whether a button that doesn't open the app can still run JavaScript that calls
  core.
  - If it can, use that.
  - If it can't, open the app and run the action straight away.
  - Say which you did.
- **Which channel gets a notice:** a notice goes to one place, so nothing arrives twice.
  - If the person has an active phone with a token, it goes there. If not, it goes as a Discord DM,
    as built in milestone 11.
  - Settings → Notices lets each person choose iPhone, Discord or both, for each kind.
  - Approvals always go to the approver's phones, as well as the web app.
- **The app in the foreground** shows the in-app banner from the design (`InAppNotices`), not the
  system banner.
- **Permission:**
  - Show the design's "Turn on notices" screen (`NotifyPermission`) before iOS's own prompt.
  - Show it the first time a notice would matter: after registering for approvals, or after the
    first reminder is set.
- **The token's lifecycle:**
  - Send it on every launch if it changed.
  - Clear it when Apple answers 410 Unregistered.
  - Delete it on sign-out.
- **The `preview` build uses https only.** At home, core is reached through `tailscale serve`,
  at `https://<mac>.<tailnet>.ts.net`. Set that address for the `preview` profile at home. Keep
  `development` as it is.

### B1. Core

1. **Pushes go through the outbox.**
   - Add a new outbox kind, `push`, with retries and backoff as the other kinds have.
   - Add the routing rule above.
   - Add `PUT /v1/devices/{id}/push-token`.
   - Add `POST /v1/notices/{id}/actions/{action}`. Each action works once: pressing Done twice
     acts once.
   - Add the per-kind notice settings.
2. **Badge:** the number of approvals waiting for that person.
3. **Tests, with mutation checks:**
   - Every kind's body is one of the fixed lines. A property test over all kinds must fail if any
     field carries anything else.
   - A 410 clears the token.
   - An action on an approval is refused.
   - Only the notice's owner can act on it.
   - An action runs once.
   - Nothing arrives twice under the routing rule.
   - The fake sender records exactly one push per notice.

### B2. The phone app

1. The "Turn on notices" screen, then iOS's prompt.
2. Registering the token, and the categories with their buttons.
3. **Where a tap goes:** an approval opens the sheet. A reminder or other notice opens a simple
   notice screen with its details and the same buttons. Today and Home aren't built yet.
4. The in-app banners in the foreground: they drop in from the top, at most three, swipe up to
   dismiss.
5. **Settings → Notices:** the choices per kind, and a "Send a test notice" button.
6. The badge on the Approvals tab and on the app icon.

### B3. The web app

Settings → Notices, with the same choices. Web push isn't part of this.

### B4. Android, if there's time

If Android Studio is on the work laptop:
- build the Kotlin module and the app on an emulator;
- enrol a fingerprint in the emulator;
- run register and approve against the fake core.

The emulator's keystore is software-backed and has no StrongBox, so say that this tests only the
flow, not the hardware.

If Android Studio isn't there, say so and leave it.

### B5. Tests

- **Core:** B1.
- **Mobile Jest:** the handlers, with `expo-notifications` mocked.
- **Maestro in the Simulator:** `xcrun simctl push <device> <bundle id> <file>.apns` delivers a
  payload with no Apple account involved. Keep one payload file per kind in `apps/mobile/e2e/`.
  Flows:
  - each kind appears with its fixed line;
  - tapping an approval opens the sheet;
  - Done acts once;
  - a foreground notice shows the banner.
- **No test touches Apple, a real device or the network.**

### To test at home (`HOME-TESTS.md` section 9)

The exact steps:
- create the APNs key in the Apple Developer site (Keys, Apple Push Notifications service), and
  give core the `.p8` file, key id and team id the way the README says;
- `tailscale serve` for core over https, and a `preview` build pointed at it;
- lock the iPhone. As Marco, ask to lock the front door. Expect a push that says only "Something
  needs your approval". Tap, Face ID, approve, and see the door lock;
- set a reminder for 2 minutes. On the lock screen, press "In 1 hour", then Done the next time;
  each acts once;
- answer the night-before question from the notification;
- with the app open, expect the banner instead of a system notice;
- set Notices to Discord for reminders and expect a DM, not a push;
- remove the phone in the web app and expect no more pushes;
- reinstall the app and see the token replaced;
- check the badge;
- register a second iPhone, or reinstall, and see the new key wait for approval from the web app
  with the passkey, and the announcement arrive.

## Not in this session

- Authentik sign-in, and the household installing the app (milestone 13).
- Android on a real device.
- Voice, and Attach in Chat.
- Today, Home and the rest of milestone 12b.
- Quiet mode.

## The report

As `AGENTS.md` section 4 says, ending with "For Claude": the diff from the starting commit of
`docs/PROGRESS.md`, `docs/QUESTIONS.md`, `docs/HOME-TESTS.md` and `AGENTS.md`, pasted in full
into the reply.
