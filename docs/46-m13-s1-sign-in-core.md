# Session prompt: milestone 13 session 1, sign-in in core

## Start

1. `git pull` on `main`. Milestone 12b is merged (`b0336ef`).
2. Create the milestone branch `m13-production` from `main`, and push it. Record the starting
   commit.
3. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md` (Q75 to Q90);
   - the last entry of `docs/PROGRESS.md`;
   - `docs/m13-plan.md`, session S1;
   - the TRD's "Decided for milestone 13" and "Security model".
4. Tailscale is off. Nothing answers on `localhost:4000` but the dev LiteLLM.

Prompt 45 was excellent. It ran the phone against real core, compared what each app *sends*,
not only what it shows, and found and fixed gaps nobody had listed. Keep that habit: for
sign-in, the requests and the refusals are what count.

## Part A: small things first

1. **Q90: B.** Both apps warn "Running low on space" below 10% free, with the used and free
   figures. Test both sides of the line. Mark Q90 ANSWERED.
2. **A stale People page.** A grant or role change is sent with the version of the person it
   was based on. Core refuses it with 409 if the person changed since, and the app reloads and
   says why. That replaces "the approval names the removal". Test it.
3. **Times shown in the apps.**
   - History, notices, approvals and the chat greeting show times in the household's zone,
     Europe/Dublin, as Today already does.
   - When the device is in another zone, the time gets a short "Dublin" label.
   - Test it with the device in Asia/Kolkata. Arnav is there now.

Commit, then run Ponytail's review on Part A's diff.

## Part B: milestone 13 S1, sign-in in core

Build S1 as `docs/m13-plan.md` describes, with these rules:

1. **Token checks.** Verify Authentik access tokens against its JWKS.
   - Allow only the asymmetric algorithms Authentik signs with (RS256, or ES256 if configured).
     Refuse `none`, every HMAC algorithm, and a token whose header names a key that isn't in
     the JWKS.
   - `iss` must match exactly. `aud` must contain YETI's client id. `exp`, `nbf` and `iat` are
     checked with 60 seconds of leeway, and no more.
   - JWKS: cache it, refresh it on an unknown `kid` (rate-limited), and never trust a key
     embedded in the token.
   - Use `pyjwt[crypto]`, which is already a dependency for APNs. Pin it if it isn't pinned.
     Add no other JWT library.
2. **Who the person is:** `users.authentik_sub`. A token whose `sub` belongs to nobody gets
   401, with no auto sign-up, except in the two cases below. Write the binding into the
   database with a unique index on `authentik_sub`.
3. **The first owner (Q76).** Only while YETI has no owner: the first token whose verified
   email (`email_verified` true) equals `YETI_OWNER_EMAIL`, from a Tailscale address, becomes
   the owner, and their `sub` is bound. After that, only the `sub` counts. Test:
   - an unverified email;
   - the right email from a non-Tailscale address;
   - a second sign-in after an owner exists, even with the same email;
   - a changed email on the bound `sub` still being the owner.
4. **Joining (Q77).** The join link's one-use, 24-hour invite binds the signed-in `sub` to the
   invited person. Test a `sub` that's already bound, a used invite and an expired invite.
5. **The client address.** Build the helper S3 will reuse:
   - core believes `X-Forwarded-For` only from Caddy's address, set in settings;
   - Tailscale means `100.64.0.0/10` and Tailscale's IPv6 range.

   Test a forged header from a non-Caddy address.
6. **Removed people (Q78, Q89).**
   - A removed person's token gets 401 everywhere except their export route, for the 7 days.
   - The export gives their notes and memories as a download, to them only.
   - Then nothing.
7. **Device registration (API `POST /v1/devices`).** The 10-minute window opens from the
   token's `auth_time`, which replaces `/v1/dev/sign-in` in production. In dev, the dev sign-in
   keeps working.
8. **Production start-up refuses (Q75 and the plan):**
   - `YETI_DEV_LOGIN` on;
   - no issuer or client id;
   - `YETI_OWNER_EMAIL` unset while there is no owner;
   - WebAuthn's RP id or origin still on localhost.
9. **The test identity provider** in `core/tests`: its own RSA key, discovery, JWKS, and
   authorize and token with PKCE, so S2 can use it as a script.
   - It can mint every bad token above: wrong `iss`, wrong `aud`, expired, `alg: none`, HMAC
     signed with the public key, unknown `kid`, unverified email.
   - Each one has a test that gets 401.
10. **Every existing permission test** runs with real tokens from the test issuer as well as
    the dev login. Use a fixture parameter, not copied tests.

Done when it matches S1's "done when" in the plan, and every bad token above gets 401.

Consult the advisor:
- after your S1 plan;
- before the token-verification code;
- before the owner-bootstrap code;
- on a repeated failure;
- before the report.

Use the requesting-code-review skill on Part B with a reviewer told to try to break sign-in.

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:
- the checks;
- Part A, with test names;
- the S1 table: each rule above, with its tests;
- the list of bad tokens and their results;
- what the attacking reviewer tried, and what it found;
- the Ponytail result;
- the attribution check;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md docs/m13-plan.md`,
  pasted in full.
