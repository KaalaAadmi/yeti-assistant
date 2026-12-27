# Session prompt: milestone 13 session 2, sign-in on the web and the phone

## Start

1. `git pull` on `m13-production`. Record the starting commit.
2. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md` (Q91, Q92);
   - the last entry of `docs/PROGRESS.md`;
   - `docs/m13-plan.md`, session S2 and the items S1 added to it;
   - the TRD's "Decided for milestone 13". It now records what S1 built, and Q92.
3. Tailscale is off. Nothing answers on `localhost:4000` but the dev LiteLLM.

S1 was excellent. The test of the tests (a deliberately broken token) caught a first version that
never used a token. That habit matters even more now: for each app flow, prove it fails when
the token is wrong, not only that it works when it's right.

## Answers (mark them ANSWERED)

- **Q91: B, as built.** Arnav supplies `OIDC_JWKS_URL` at home. It is usually
  `http://<authentik container>:9000/application/o/<app slug>/jwks/` on the `homelab` network.
  Write that example into `.env.example` and HOME-TESTS 1.10.
- **Q92: A.**
  - Google's callback hands `code` and `state` to a page of the web app. That page finishes
    through a signed-in call, and core refuses if the signed-in person isn't the one who
    started.
  - When Connect was started on the phone, the page offers "Finish in the YETI app" through the
    app's link scheme, and the app finishes with its own token. The same check applies.
  - Tests:
    - the starter finishes;
    - another signed-in person is refused;
    - nobody signed in is refused;
    - an expired or reused `state` is refused.

## Part A: what S1 left open

1. **Removing an approval device needs a recent sign-in.** Deleting a phone or passkey needs a
   sign-in less than 10 minutes old (`auth_time`), as adding one does, so a stolen old token
   can't strip your devices. Test an old token refused and a fresh one accepted.
2. **Removing a passkey.** Add the route and a control in both apps, under the same rule as 1.
   Removing the last approval method warns first.
3. **The live-event connection** closes when its token expires. The app reconnects with a fresh
   token. Test a connection left open past `exp`.
4. **People changes** re-check the person's version when the approval is applied, not only when
   it is asked for. Of two waiting changes made from the same version, the second is refused
   when approved, and the app says why. Test it.
5. **Times core writes into notice text** carry the "Dublin" label, like the apps.

## Part B: S2, sign-in in the apps

Build S2 as the plan describes, with these rules.

1. **The flow:** authorization code with PKCE (S256 only), `state` and `nonce` checked.
   - **Web:** `oidc-client-ts`. The access token is kept in memory. The refresh token is kept
     in the tab's session storage (Q87), never in local storage or a cookie that JavaScript can
     read.
   - **Phone:** `expo-auth-session`, with the refresh token in SecureStore, readable only while
     the device is unlocked (`WHEN_UNLOCKED_THIS_DEVICE_ONLY`, so it never leaves in a backup).
   - Pin both new dependencies. List any others in the report, with the reason.
2. **Tokens:** refreshed in the background before expiry. Each refresh token is used once
   (rotation). A refused refresh shows "Signed out", clears everything and returns to sign-in.
   Test:
   - an expired access token being refreshed once, with a retried request;
   - a reused refresh token refused;
   - two requests at once causing a single refresh.
3. **Sign out:** clears the tokens and the push token (core removes it too), and the phone's
   in-app notices. Test that a request after sign out isn't signed.
4. **Registering an approval device:** when the sign-in is older than 10 minutes, the app signs
   in again first, with `prompt=login` or `max_age`, then registers. This works for the passkey
   on the web and for the phone key.
5. **The join page:** signs in first, then calls `POST /v1/join`. It is served on the tunnel
   (Q79). Test a used link and an expired one.
6. **The web `/export` page,** for a removed person. Only the export works for them, and the
   rest of the app tells them so.
7. **The dev picker** shows only when core says dev login is on. In production builds, the dev
   code path is absent or unreachable. Test it.
8. **Web hardening (Q87):**
   - **CSP header:** a strict Content Security Policy from Next: no `unsafe-inline` scripts
     (use nonces) and no `unsafe-eval`. `connect-src` lists only core and the issuer,
     nothing else. `frame-ancestors 'none'`.
   - **Other headers:** `Referrer-Policy: no-referrer` on the auth pages.
   - **Tests:** a test reads the headers and fails on a loosened policy. The app runs with the
     CSP on: no inline handler breaks.
9. **Tests against the test issuer** (`uv run python -m tests.idp`):
   - web: Vitest, with the issuer faked at the HTTP level;
   - phone: Jest;
   - one Maestro flow that signs in on the Simulator against the real test issuer and real
     core;
   - each flow gets a bad-token case: wrong audience, expired, tampered. The app must end up
     signed out, never stuck.

Done when it matches S2's "done when" in the plan, plus Part A.

## How to work

`AGENTS.md` section 4 applies:
- plan;
- test-driven-development;
- a reviewer per part. For Part B, the reviewer's job is to steal or replay a token in the apps
  (XSS reach, storage, logs, deep-link hijack of the redirect and the "Finish in the YETI app"
  link);
- Ponytail per part;
- `set -o pipefail`;
- no AI attribution.

Consult the advisor after the plan, before the token-storage code, before the Q92 flow, on a
repeated failure, and before the report. (The advisor switches off on 5 January. This session
runs before that.)

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:
- the checks;
- Part A and Q92, with test names;
- the S2 table: each rule, with its tests;
- the bad-token cases, with what each app does;
- what the attacking reviewer tried, and what it found;
- the new dependencies, pinned;
- the Ponytail result;
- the attribution check;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md docs/m13-plan.md`,
  pasted in full.
