# Session prompt: close milestone 11, then milestone 12 (the phone app), session 1

Start the session as `AGENTS.md` section 4 says: `git pull`, then read `AGENTS.md`,
`docs/QUESTIONS.md`, the last entry of `docs/PROGRESS.md` and `docs/HOME-TESTS.md`. Record the
starting commit right after the pull. I've re-exported the spec (Data model, Connectors and API).
It now has everything from milestone 11's "Spec changes to make".

Part A is on `m11-discord`. Part B is on a new branch, `m12-phone`, made from `main` after the
merge in A7. Push every commit.

## My work-laptop results for milestone 11

<!-- Arnav: paste your results for the milestone 11 work steps here (the three suites, plus
     anything you tried in the web app: link requests in Approvals, Unlink, the blocked list). -->

## Part A: close milestone 11 (small commits)

1. **Fix anything** that failed in my results above.

2. **Remove the nested `core/.git`.** Your mutation check ran `git checkout` inside `core/` and
   it overwrote `policy.py` from a stale repo. That trap shouldn't exist.
   - Confirm it isn't a submodule: no `.gitmodules`, nothing in `git submodule status`. Look at
     what it holds (`git -C core log --oneline -5`).
   - Move it out of the tree, to `~/yeti-core-git-backup-<date>`. Don't delete it.
   - Check that `git status` from `yeti-assistant/` is unchanged and the core suite passes.
   - Remove the "run git from `yeti-assistant`, never from `core/`" warning wherever you keep it,
     since it no longer applies.

3. **Real SQL with pgvector.** The dev Postgres 17 from milestone 0 (port 5433) has pgvector.
   Use a scratch database on it, so `dbmate up` runs every migration, not each file's up half.
   - Run migrations 1 to 21 up, then 21 and 20 down and up again.
   - Report what you measured.

4. **Questions.** Mark these ANSWERED in `QUESTIONS.md`:
   - **Q41:** keep both as built. The block is three rejected rows and clearing deletes them, and
     my Discord id stays a setting.
   - **Q42:** keep it. Never name who declined.
   - **Q43:** your reasoning holds. Under READ COMMITTED, a second `UPDATE ... WHERE status =
     'pending'` waits for the first one's row lock, then checks the row again, sees it's no longer
     pending, and returns nothing. Prove it once on the scratch database from A3: two connections,
     two sweeps at once, one DM row. Use a test gated on the database variable, like the other
     contract tests.

5. **"For Claude" always comes pasted.** Last time the diff was "too long to paste". Paste it
   anyway: one fenced block per file if that's easier. I copy it from your reply, and I can't
   read your `/tmp`. Change item 9 in `AGENTS.md` section 4 to say so.

6. **`AGENTS.md`, two additions.** The spec now has a principle called "Apps for everything", and
   a milestone 12b in the roadmap.
   - **New rule in section 5:** "Every user-facing feature has its screens in both the phone app
     and the web app, or works by asking in Chat. Nobody should need a terminal for anything but
     maintenance: installing, upgrading, changing models or compose files, rotating secrets,
     restoring backups. A feature isn't done until both apps have it."
   - **Milestone 12b in section 3**, after 12, copied from the roadmap: the rest of the phone
     screens; the web app restyled; lights with brightness, colour and white; routines; the
     wardrobe through the Wardrobe Engine; People invites; the Services and System screens. Don't
     start it this session.

7. **Merge.** When the three suites pass and A1 to A6 are done, merge `m11-discord` into `main`
   (no force push) and push. Then make `m12-phone` from `main`.

## Part B: milestone 12, the phone app (session 1 of 2)

**Done when (AGENTS.md, for the whole milestone):** Arnav's iPhone can chat with YETI and approve
a sensitive action, and the request shows the same steps as the web app.

This session builds the app, chat with live status, and approvals with the device key. Session 2
is push notifications, notices with buttons, and the EAS internal build. Write
`docs/27-m12-plan.md` first and keep to it.

### Facts and limits

- **Stack** (TRD): Expo with Expo Router, TypeScript, in `apps/mobile`. iOS first; Android must
  build from the same code, but nothing Android-specific is tested this session.
- **Sign-in** is the same dev login picker the web app uses (`/v1/dev/users`, the dev header) for
  now. Authentik comes later for the web app and the phone together. Don't build it now.
- **Core's address** comes from `EXPO_PUBLIC_API_URL`.
  - At work: `http://localhost:8000`, with the iOS Simulator.
  - At home: my Mac's Tailscale name, `http://<mac>:8000`, with core listening on that address.
    README says how.
  - iOS blocks plain `http` by default. Allow it only in the development build profile, for the
    dev core's host, never in a release profile.
- **The work laptop has no iPhone and no Apple signing.** Use the iOS Simulator through
  `npx expo run:ios`. Check Xcode is installed; if it isn't, say so and build what you can test
  without it. EAS builds and my Apple account are home steps.
- **The Simulator has no Secure Enclave.** The app must refuse to make an approval key there and
  say "Approvals need a real iPhone". No software-key fallback, not even in development. Test the
  device-key flow in core with software keys, and on the phone at home.
- **Development build, not Expo Go.** The Secure Enclave module is native code, which Expo Go
  can't load.
  - Add `expo-dev-client`.
  - Give `eas.json` three profiles: `development` (with `developmentClient: true`, internal
    distribution), `preview` and `production`.
  - At work, `npx expo run:ios` builds the same dev client for the Simulator.

### B0. The design comes first

The design is approved and lives in `docs/design/`:
- `DESIGN.md` is the source of truth;
- `tokens.json` holds the values;
- `web/` and `ios/` hold pictures of every screen;
- `ios-source/` holds each phone screen's HTML/CSS, for exact sizes. Read the files; don't run
  them. The `Web*.dc.html` files there are web screens.

Read `DESIGN.md` in full before writing any screen. Section 11 maps every spec feature to its
screens. When you build a feature in any later milestone, build it to those screens, in both
apps.

1. **Tokens package.** Make `packages/design-tokens` from `tokens.json`. It exports:
   - TypeScript constants, for the phone;
   - a CSS file of custom properties (`--bg-base` and so on), for the web.
   No screen may hold a hex value, a font size or a duration that isn't a token. Add a lint or a
   test that fails on a raw hex in `apps/mobile`.
2. **Phone foundations.**
   - Fonts: Sora, Geist and Geist Mono via `expo-font`.
   - Icons: `lucide-react-native`, which needs `react-native-svg`.
   - The motion tokens as Reanimated helpers (it comes with Expo).
   - Reduced motion: when iOS Reduce Motion is on, every movement becomes a fade and the orbs
     stand still.
   - Haptics with `expo-haptics`, as section 5 of `DESIGN.md` says.
3. **The orb.**
   - Try to give `thinking-orbs` the states and colours in section 4. If it can't take them,
     draw the reference orb (the `.orb` CSS in `ios-source/`) inside the same `'use dom'`
     component.
   - Say which you did.
4. **The web app is not restyled in this session.** It gets the new look in its own session
   after milestone 12. Only make it import the tokens package if that changes nothing visible.

### B1. The app

1. **Generated API client.** One TypeScript client generated from core's OpenAPI, shared by web
   and mobile (`packages/api-client` in the TRD layout).
   - If moving the web app onto it is a small change, do it. If not, generate a second copy for
     mobile and say why.
2. **Screens.** Build these four this session, each to its picture in `docs/design/ios/`:
   - sign-in (picker);
   - Chat: empty, working, offline;
   - Approvals: the list, the sheet, and the approved and rejected screens;
   - Settings, under More: name, address, personality, the Discord link status, and "Register
     this iPhone".
   Also:
   - The tab bar shows only the tabs that exist: Chat, Approvals, More. Today and Home are added
     when they are built.
   - The Simulator screen and the role differences are in section 8 of `DESIGN.md`. A guest sees
     no tab bar.
   - Copy the web app's behaviour. The layout comes from the design, not from the web app.
3. **Chat:** stream `POST /v1/chat`.
   - React Native's own `fetch` can't stream. Use `expo/fetch`, which can, rather than a new
     dependency.
   - Show "(demo data)" the same way the web app does.
4. **Live status:** `WS /v1/events` with the one-use ticket, as the web app does. One orb per
   running request and one row per sub-agent, using `thinking-orbs` inside a DOM component
   (`'use dom'`), as the TRD says.
   - Reconnect when the app comes back to the foreground. The `ready` snapshot puts the orbs
     back.
5. **The app behaves like a phone app:**
   - The keyboard doesn't cover the input.
   - Safe areas are respected.
   - A long reply scrolls.
   - Losing the network shows a plain error and retries, instead of hanging.

### B2. Approvals with the device key

The seam is from milestone 2: `devices.approval_pubkey` and the proof `kind`.

1. **The key.** P-256, made inside the Secure Enclave, never exportable, and every use needs
   Face ID: access control `.biometryCurrentSet`, so a new enrolled face invalidates it.
   - Build it as a small local Expo module (Swift `SecKeyCreateRandomKey` with
     `kSecAttrTokenIDSecureEnclave`), not a third-party package, unless you find a maintained
     one that does exactly this. Say which, and why.
   - Write the Android half now with the same interface: Keystore, StrongBox when available,
     otherwise TEE, user authentication required. Don't test it on a device yet.
2. **Registering a device.**
   - After sign-in, Settings has "Use this iPhone for approvals". It makes the key, then calls a
     route that stores the device (`platform ios`) with its public key, for the signed-in person
     only.
   - Re-registering replaces the old key.
   - Arnav can remove any device from People. A person can remove their own.
3. **Approving.** Approvals lists what this person may approve, including Discord link requests.
   Approve or Reject:
   - fetches a challenge that is single use, bound to the approval id and this device, and valid
     for 2 minutes;
   - signs it after Face ID;
   - posts the decision with `kind: device`.
   - Core verifies the ECDSA signature against that device's stored key. Use `cryptography`,
     which is already installed through `webauthn`.
   - Reject is signed too, so nobody can reject on someone's behalf.
4. **Core rules, tested with software P-256 keys:**
   - Another person's device can't decide.
   - A challenge is spent once.
   - An expired challenge is refused.
   - A signature over a different approval id is refused.
   - A removed device is refused.
   - A passkey still works from the web app.
   - The service token and the dev header alone never decide.
   - The approval still runs exactly once.
   - Add mutation checks as in milestone 11.

### B3. Tests

- **Core:** the B2 rules.
- **Mobile:** Jest with `jest-expo` and React Native Testing Library. Cover:
  - the picker;
  - a streamed reply split across chunks;
  - "(demo data)";
  - the error state;
  - Approvals rendering with a faked key module;
  - the Simulator's "needs a real iPhone" message;
  - a guest seeing no tab bar;
  - every icon-only button having an accessibility label.
- **Design check.** Take Simulator screenshots of each built screen at 390 wide (iPhone 16 or
  17). Put them in `docs/design/built/` and list in the report where each differs from its
  picture, and why.
- **No test touches a real device, the network or Apple.**

### To test at home (put this in `HOME-TESTS.md` as section 8)

The exact steps:
- create the EAS project;
- register my iPhone (`eas device:create`);
- make a development build with the `development` profile and install it;
- point it at my Mac's core over Tailscale;
- sign in as Arnav and chat;
- register the iPhone for approvals;
- as Marco, in the web app, ask to lock the front door, then approve on the iPhone with Face ID;
- check that the request's steps match the web app;
- check the orb animation, the sheet's slide-up and the haptics on the real phone, with Reduce
  Motion both off and on;
- re-enrol Face ID, or add an appearance, and check the old key is refused and re-registering
  fixes it.

## Not in this session

- Push notifications (APNs direct, content-free payloads), notice buttons, Snooze and Done, the
  internal build for the whole household, Android on a device. All of these are session 2.
- Authentik sign-in.
- Voice and push-to-talk.

## The report

As `AGENTS.md` section 4 says, ending with "For Claude": the diff from the starting commit of
`docs/PROGRESS.md`, `docs/QUESTIONS.md`, `docs/HOME-TESTS.md` and `AGENTS.md`, pasted into the reply.
