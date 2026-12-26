# Milestone 13 session 3: network rules, rate limits, start-up checks

Prompt: `docs/48-m13-s3-network-rules.md`. From `d5440b2`. Test first; one commit per step.

## Part A
- [x] A1. Reviewer over `8d84a06 f102022 bacc344 d5440b2`; fix findings.
- [x] A2. Phone: a marker file in the document directory (not cache; iOS purges cache). Without it, delete the
  device key and every `yeti.*` Keychain item before any provider mounts (`app/_layout.tsx`), then
  write it. A failed delete leaves no marker. Tests: marker missing and Keychain full; marker there.
- [x] A3. Posters through core: `GET /v1/media/poster?url=` (signed, media role). `https` only, host
  on `POSTER_HOSTS`, `resolve_public` + pinned address, every redirect checked again, image types
  only (no SVG), size cap, cached in core's memory, 32 MB. Web fetches it as a blob. `img-src`: self, core, data,
  blob. Tests: inside address refused (name and literal, and by redirect), unlisted host, CSP.
- [x] A4. Google cancel after a phone start: callback redirects to `/connect/google#cancelled=1&to=app`;
  the page offers `yeti://connect-google?cancelled=1`; the app connects nothing.
- [x] Q94 line on the web's signed-out screen, if not there.

## Part B (revised after the advisor)
- [x] B1. `net.py`: one `from_tailscale(conn, proxy)`, used by the middleware and `_first_owner`. A
  request with `CF-Connecting-IP`, `CF-Ray` or `CDN-Loop` is never Tailscale.
  `core/yeti/network.py`: three lists of (method, route template), once: `TAILSCALE_ONLY`, `TUNNEL`,
  `BOX` (bot and Home Assistant: the peer is not the proxy and no tunnel header). Matched with the
  router's own match, never prefixes. ASGI middleware (http and socket), production only, after
  `owner_only`, before CORS; refusal is 404. Test walks `app.routes`: every route on exactly one
  list, every `require_owner`/owner-only route on `TAILSCALE_ONLY` (or `BOX`), sentinels found.
- [x] B2. `Bus.hit(key, window)` (Valkey MULTI: `SET NX EX`, `INCR`, `TTL`). Key: verified identity
  only: the person (`sub` or Discord id to `users.id`; unbound `sub` as itself), `bot`/`ha` for
  their secrets, else the address. Tunnel address: `CF-Connecting-IP`, only when the peer is the
  proxy and the last XFF is `YETI_TUNNEL_ADDRESS`. IPv6 by /64. 120 and 10 a minute; picture GETs
  in their own 600 bucket (Q95). 429 + `Retry-After` (CORS exposes it; no app reads 429 as signed
  out). Valkey down or 1 s slow: signed pass with a warning, unsigned 503. Socket: the ticket's
  person by `get`, never `take`.
- [x] B3. Start-up (production): `YETI_TRUSTED_PROXY` required; the roles really called are listed
  by the gateway; gateway unreachable is said as itself (`LITELLM_BASE_URL`), after retries;
  `-stt`/`-tts` only warn. Tests for `YETI_WEB_URL`, dev login, every connector live.
- [x] B4. `deploy/litellm.yaml` + test: no fallback key of any kind reaches a local role (embed
  counts), every deployment of a local role is local; home steps (also: what core sees for one
  Tailscale and one tunnel request).
- [x] Reviewer (reach an owner route from outside; get round the limit), `ponytail-review`, README,
  `.env.example`, HOME-TESTS, PROGRESS, m13-plan.
