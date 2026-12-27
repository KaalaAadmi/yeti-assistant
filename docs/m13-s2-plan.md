# Milestone 13 session 2: plan (from `0f08d61`)

Spec: `47-m13-s2-sign-in-apps.md`, `m13-plan.md` S2, TRD "Decided for milestone 13". Each step is
test first, then code, then a commit.

## Part A (core, plus the small app controls)

- [ ] A1 `DELETE /v1/devices/{id}` with a token needs `auth_time` under 10 minutes old
      (`DeviceKeys.remove`). The dev login is unchanged, as for adding.
- [ ] A2 `DELETE /v1/passkeys/{id}` (own, or Arnav any) under A1's rule and `_removed_slot`;
      `GET /v1/passkeys` also lists `items: [{id, created_at}]`. Controls in web Settings and phone
      Settings; removing the last active approval method warns first.
- [ ] A3 `Claims.exp`; the events ticket carries it; the socket closes 4401 at `exp`.
- [ ] A4 `change_person` carries the person's version into the approval and checks it again when
      applied, under a lock. The second of two is refused with the reason, shown in both apps.
- [ ] A5 Times in notice text end with "Dublin": every writer of a time into a notice, push or DM.

## Q92

- [ ] Callback no longer finishes. It 303s to `<web>/connect/google#state&code&to=web|app` (the
      fragment stays out of logs). `start?surface=app` stores where it began in the state.
- [ ] `POST /v1/connect/google/finish {state, code}` (signed in) → `GoogleAccount.finish(signed_in=)`,
      which already burns the state and refuses another person. Tests: starter, other person,
      nobody, expired, reused.
- [ ] Web page finishes; for `to=app` it offers `yeti://connect-google?...`; the phone route
      finishes with its own token.

## Part B

- [ ] B1 Core: unsigned `GET /v1/auth/config` → `{dev_login, issuer, client_id}`. A removed person's
      401 says so (their own token only), so the web can offer the export.
- [ ] B2 `tests/idp.py`: `id_token` with `nonce`, CORS, revocation, a person picker when no
      `login_hint`, `prompt=login`.
- [ ] B3 `packages/api-client/src/session.ts`, one token session for both apps: access token in
      memory, refresh token through a platform store, one refresh at a time, refresh 60 s before
      expiry, retry once on 401, sign out on a refused refresh or a second 401, keep the session on
      a network error. It is a `fetch`, so `createApi`, chat, voice and events take it unchanged.
- [ ] B4 Web: `oidc-client-ts` (redirect, PKCE, state, nonce checked by us), `sessionStorage` only,
      callback page, sign out (revoke, clear), re-sign-in (`prompt=login`) before registering or
      removing when `auth_time` is over 10 minutes, join page signs in first, `/export`, dev picker
      only when core says so and never in a production build.
- [ ] B5 Phone: `expo-auth-session` (+ `expo-web-browser`, `expo-crypto`), refresh token in
      SecureStore `WHEN_UNLOCKED_THIS_DEVICE_ONLY`, same rules, push token and in-app notices
      cleared at sign out, offer to register after first sign-in, `__DEV__` gate on the picker.
- [ ] B6 CSP with nonces from Next's `proxy.ts`, `Referrer-Policy: no-referrer`; a test on the
      headers; a browser run with the policy on.
- [ ] B7 Bad-token cases (wrong audience, expired, tampered) in Vitest and Jest; one Maestro
      sign-in flow against the test issuer and real core on a throwaway database.

## Close

Reviewers (Part A + Q92; Part B as an attacker), Ponytail review per part, docs
(PROGRESS, QUESTIONS, HOME-TESTS, README, `.env.example`, m13-plan, DESIGN).

## Added after the advisor's read of the plan

- **Library:** `oidc-client-ts`'s `OidcClient` only (authorize request and callback), `stateStore` in
  sessionStorage; our session owns every refresh. `nonce` is read from the raw ID token, fail closed.
  `offline_access` is requested.
- **401:** bad token → one refresh, then signed out. Removed person → keep the token, offer export.
  Unknown account → "no access" (the join page never asks `/v1/me` first). Only `invalid_grant` is a
  refused refresh; 5xx and network errors keep the session.
- **Session fetch:** clone the Request before sending, token only to core's origin, drop
  `X-Dev-User`, a generation counter so a late refresh can't revive a signed-out session. Image
  headers (wardrobe) take the token too.
- **Phone:** refresh only while active; keep a new refresh token in memory and retry a failed write;
  a SecureStore read error is not "signed out".
- **Sign in again** is driven by core's answer (a code on register and remove), not the client's clock.
- **Callback pages run once** (module-level promise). The invite token travels in the library's state
  data. Core only peeks at the Google state in the callback. `code` and `state` are redacted in logs.
- **Lockout test:** sign out, remove the old phone, sign in again, register.
- **A2** marks a passkey removed; a waiting card stays and fails as "no longer waiting", as for phones. **A3** closes with its own code and
  reconnects at once, without "offline". **A4** stores core's version for every change. **A5** labels
  sentences, not the structured time fields.
- **Test issuer:** ID token without `azp` (core refuses it as a bearer), refresh only with
  `offline_access`.
- **CSP** is checked on `next build && next start`.
