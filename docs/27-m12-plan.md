# Milestone 12 plan: the phone app, session 1 of 2

Branch `m12-phone`, started from `main` at `ddc4a66`. This file is written first and the work keeps
to it. Where the work had to leave it, the last section says so.

## What gets built

Order matters. Each line is one commit or a few.

1. **Core (B2).** The phone approval path, tested with software P-256 keys. Done first because the
   app is built against it.
2. **`packages/design-tokens` (B0.1).** TS constants and a CSS file, both generated from
   `docs/design/tokens.json`. A test fails on a raw hex in `apps/mobile`.
3. **`packages/api-client` (B1).** The generated types for core, the SSE reader and the live-status
   socket, all taking the base URL as an argument.
4. **`apps/mobile` (B0.2, B0.3, B1).** Expo, Expo Router, TypeScript, `expo-dev-client`, three EAS
   profiles. Fonts, icons, motion helpers, haptics, the orb. Then the four screens.
5. **`apps/mobile/modules/device-key` (B2).** A local Expo module. Swift for iOS, Kotlin for
   Android, one interface.
6. **Tests and screenshots (B3).** Jest on the app, Simulator screenshots at 390 wide.
7. **Docs.** `HOME-TESTS.md` section 8, `PROGRESS.md`, `README.md`, `.env.example`.

## Decisions made before writing code

### The device key protocol (core)

| Step | What happens |
|---|---|
| Register | `POST /v1/devices/approval-key` with `{platform, name, public_key}`. The key is a P-256 public key, X9.63 uncompressed point (65 bytes), base64url. A person has at most one key per platform `ios` or `android`. Registering again replaces the old key and gives a new device id. |
| List and remove | `GET /v1/devices` lists the caller's phones. Arnav sees all with the owner's name. `DELETE /v1/devices/{id}` works for the owner of the device and for Arnav. |
| Challenge | `GET /v1/approvals/{id}/device-challenge?decision=&device_id=`. A random 32 byte nonce, kept in the bus for 120 s under a key that holds the approval id, the decision and the device id. It is returned with the exact message to sign. The same route exists for link requests. |
| Sign | The phone signs the message with ECDSA P-256 SHA-256 after Face ID. The message is `yeti.approval.v1\n<approval id>\n<decision>\n<device id>\n<nonce>`. |
| Decide | `POST .../decision` with `proof = {kind: "device_key", device_id, nonce, signature}`. Core takes the nonce from the bus (a take is a single use), rebuilds the message from the approval id, the decision and the device id it was issued for, and verifies against that device's stored key. The signature is DER, base64url. |

Why random nonce plus bus and not the stateless HMAC the passkeys use. The spec asks for a
single-use challenge valid 2 minutes. HMAC is reusable until the approval ends. The nonce is spent
the moment a decision is tried, right or wrong.

Refusals, all with the same 403 so a caller learns nothing: no nonce, spent nonce, expired nonce,
nonce issued for another approval, decision or device, device not this person's, device removed,
bad signature, signature over another message.

`devices.approval_pubkey` already exists and holds a JSON string for passkeys. For phones it holds
`{"alg":"p256","public_key":"..."}` with `platform` `ios` or `android`. No migration is needed.
`passkeys_of` already filters on `platform = 'web'`, so web and phone keys cannot mix. A phone name
is not stored (no column). The list shows the platform and the last seen time. A name column is a
later change if it is wanted.

### The orb

`thinking-orbs` 0.3.2 draws monochrome dotted canvases in nine states with no colour props. It
cannot take the section 4 colours or the eight states. So the orb is the reference CSS from
`ios-source/*.dc.html`, drawn inside a `'use dom'` component. Said again in the report.

### The shared client

`packages/api-client` holds the generated `schema.d.ts`, `createApi(baseUrl, devUser)`, the SSE
reader and `watchEvents`. All take the base URL, fetch and WebSocket as arguments. The web app is
not moved onto it this session. It reads `process.env.NEXT_PUBLIC_*` at module load and imports from
`@/` aliases in 40 files. Moving it needs a root workspace and a Next transpile setting, which
changes the web lockfile. That is a bigger change than "small". The web keeps its copy. The mobile
app uses the package.

### Mobile stack

- `apps/mobile` is its own npm project. It depends on the two packages with `file:` links, and
  `metro.config.js` watches `packages/`.
- Plain http is allowed by an iOS ATS exception that only the `development` profile enables
  (`EXPO_PUBLIC_ALLOW_HTTP=1` through `app.config.ts`). Release profiles build without it.
- Sign-in is the dev picker. The role is the `X-Dev-User` header, kept in `expo-secure-store`.
- Sign-out deletes the stored key reference and cached state.
- The device key module has two entry points on the JS side. `isSecureHardwareAvailable()` and
  `createKey(label)`, `sign(label, message)`, `deleteKey(label)`. On the Simulator `createKey`
  throws `NeedsRealDevice`. No software fallback exists in the module.

## Out of this session

Push notifications, notice buttons, the EAS internal build, Android on a device, Authentik, voice.
Those are session 2 or later.

## Where the work left this plan

Session 1 is done as planned, with these changes.
- The orb is a `'use dom'` component because `thinking-orbs` 0.3.2 has no colour props. It needed `@expo/metro-runtime` and `react-native-web`, which the plan did not list. It shows a faint square and a clipped glow in the Simulator (question 45).
- `packages/api-client` is used by the phone only. The web stays as it is (reasons in `PROGRESS.md`).
- The device-key module is local. `expo-secure-enclave` 0.2.0 exists and matches the design (question 44).
- Eight screens have Simulator screenshots in `docs/design/built/`. The sheet, the done state, Chat working and the offline state could not be reached without a tap, and the Jest tests cover them.
- Not run anywhere: the Swift module on a real device, the Kotlin module at all.
- Session 2 picks up push, notice buttons, the EAS internal build and real sign-in.
