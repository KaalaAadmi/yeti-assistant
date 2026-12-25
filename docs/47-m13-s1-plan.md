# Milestone 13 S1 (sign-in in core) and prompt 46 Part A: plan

Branch `m13-production`, starting commit `6fd6a32`. Spec: `46-m13-s1-sign-in-core.md`,
`m13-plan.md` S1, TRD "Security model" and "Decided for milestone 13". Test first, small commits.

## Part A

- [x] Q90 B: `lowSpace()` in `packages/api-client` (free < 10% of total); both Media screens warn
      with used and free. Test just below and at 10%. Mark Q90 ANSWERED.
- [x] Stale People page: `PersonOut.version` (digest of role and grants); `PATCH /v1/people/{id}`
      needs it for a role or grant change, else 409. Both apps send it, reload on 409 and say why.
- [x] Dublin times: one formatter in `api-client/src/day.ts`, "Dublin" added when the device's
      clock differs; History, notices, approvals, chat greeting. Tests with `TZ=Asia/Kolkata`.
- [x] Commit, `ponytail-review`.

## Part B

- [x] `tests/idp.py`: own RSA key, discovery, JWKS, authorize + token (PKCE S256), `mint()` for every
      bad token; runs as `python -m tests.idp`.
- [x] `yeti/oidc.py` `Verifier`: algorithm from the JWKS key (RS256 or ES256), never from the header;
      `kid` required; `exp iat iss aud sub` required, `nbf` checked, leeway 60 s; JWKS cached,
      one refetch per unknown `kid` per cooldown (failures count); issuer unreachable = 503.
      `OIDC_JWKS_URL` optional. Pin `pyjwt[crypto]`.
- [x] `yeti/auth.py`: a Bearer token never falls back to `X-Dev-User`. The bot is told apart by
      `X-Discord-User-Id`. `users.by_sub` (unique index already in migration 1). CORS allows
      `Authorization`. Removed person: 401, also on the hidden owner routes and open sockets.
- [x] `yeti/net.py`: `client_ip` (rightmost XFF, only from `YETI_TRUSTED_PROXY`) and `is_tailscale`.
      Uvicorn runs with `--no-proxy-headers`.
- [x] Owner bootstrap: no owner + `email_verified is True` + `YETI_OWNER_EMAIL` + Tailscale;
      atomic (advisory lock); the vault memory link starts without a restart.
- [x] Join: verified token required (dev login keeps tokenless); `sub` bound in the redeem
      transaction; a bound `sub` leaves the invite unused.
- [x] `GET /v1/export`: removed person, 7 days by the clock, own notes and memories; `export_link`.
- [x] Approval methods: `auth_time` from the token (never `iat`, never the dev slot, never future);
      with a token, a passkey is first-and-fresh or else pending behind an `add_device` approval.
- [x] Production start-up refuses: dev login, no issuer or client id, no owner and no
      `YETI_OWNER_EMAIL`, WebAuthn on localhost.
- [x] Permission tests run twice through a fixture parameter: dev login, and real tokens, where the
      `X-Dev-User` header is taken off the request before core sees it.
- [x] Attacking review, `ponytail-review`, HOME-TESTS, PROGRESS, QUESTIONS (Q91 JWKS address).

Left for later sessions: app sign-in and the export page (S2), Tailscale-only routes and rate
limits (S3).
