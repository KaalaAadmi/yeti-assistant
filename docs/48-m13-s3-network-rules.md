# Session prompt: milestone 13 session 3, network rules, rate limits and start-up checks

## Start

1. `git pull` on `m13-production`. Record the starting commit.
2. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md` (Q93, Q94);
   - the last entry of `docs/PROGRESS.md`;
   - `docs/m13-plan.md`, session S3 and the items S1 and S2 added;
   - the TRD's "Decided for milestone 13". It now has what S2 built, the tunnel paths (Q93) and
     sign-out (Q94).
3. Tailscale is off. Nothing answers on `localhost:4000` but the dev LiteLLM.

S2 was strong. The attacking reviewer found a real class of bugs, one person's state leaking to
the next on a shared device, and every one was fixed with a test.

## Answers (mark them ANSWERED)

- **Q93: A.** The tunnel serves exactly the paths now in the TRD, and nothing else of the web app.
- **Q94: A.** YETI's sign-out leaves Authentik's own session alone. After sign out, the web shows
  one line: "On a shared computer, sign out of Authentik too."

## Part A: S2's leftovers

1. **An independent check of S2's late fixes.** The fixes made after S2's two reviews had no
   second review. Run one reviewer, told to break them, over those commits only, before
   anything else. Fix what it finds.
2. **A reinstall on iOS resumes the old sign-in.** iOS keeps the Keychain when the app is
   deleted. On the first launch after an install, detected by a flag in storage that a delete
   wipes, clear YETI's Keychain tokens and keys before anything reads them. Test it with the
   flag missing and the Keychain full.
3. **The web's image policy allows any `https:` address,** which after an XSS could carry data
   out. Media posters go through core instead:
   - core fetches them, through the existing outside-content guard, with an allowlist of the
     poster hosts Sherpa really uses (list them from the code), and caches them;
   - `img-src` becomes `'self'`, core, `data:` and `blob:`;
   - the CSP test fails on `https:` in `img-src`;
   - test that a poster URL pointing at an inside address is refused.
4. **Cancelling at Google after starting on the phone** lands on a web page with no way back.
   That page offers "Back to the YETI app" through the app's link, and connects nothing.

## Part B: S3, network rules and start-up checks

Build S3 as `docs/m13-plan.md` describes, using S1's client-address helper. Rules:

1. **Tailscale-only routes** (Q81): people, invites (but not join), services, system, usage,
   budget, wardrobe, `/metrics` and `/healthz`.
   - Write the list once, in one place in core, and enforce it there. Never per route by hand.
   - A test walks the whole route table and fails on:
     - any owner or admin route missing from the list;
     - any listed route answering a non-Tailscale address;
     - any route not on the tunnel list (Q93) answering a request that isn't from Tailscale.

     A new route is refused from outside until it's added to one list or the other.
2. **What counts as Tailscale:** only `100.64.0.0/10` and Tailscale's IPv6 range, after the
   trusted-proxy rule. The home network doesn't count. A request that came through the tunnel
   (from cloudflared, through Caddy) must never count as Tailscale.
   - Test the address core sees for a tunnel request.
   - Test a forged `X-Forwarded-For` from cloudflared's address.
   - Test a Tailscale address in the header from a non-Caddy address.
3. **Rate limits** (Q82), in core with Valkey:
   - 120 requests a minute per person, chat included;
   - 10 a minute per address for anything unsigned;
   - a sliding or fixed window that is atomic in Valkey, with no read-then-write race;
   - a 429 with `Retry-After`;
   - Tailscale requests from Arnav aren't exempt, but the limit should never bite in normal use.
     Say why the numbers are safe.
   - Test: the limits, the reset, one person's limit not affecting another's, and the
     unsigned-address limit.
   - If Valkey is down, the limiter fails **closed** for unsigned requests and **open** for
     signed ones, with a logged warning. Test both.
4. **Start-up checks in production.** Each failure stops core with a message naming the
   setting:
   - `YETI_WEB_URL` unset;
   - the dev login on;
   - `CONNECTORS_LIVE` ignored, with every connector live (API "Settings per machine");
   - every model role the code uses must be listed by LiteLLM. Missing `yeti-private` is an
     error. Missing `yeti-stt` or `yeti-tts` turns voice off, with a warning;
   - `YETI_TRUSTED_PROXY` unset or not a single address.
5. **No fallback for local roles (Q85).** Core can't read LiteLLM's fallbacks, so add:
   - an example LiteLLM config in `deploy/`, with the local roles (`yeti-private`, `yeti-stt`,
     `yeti-tts`, and `yeti-vision` if local) and no fallbacks for them;
   - a test that parses it and fails if a local role gains a fallback;
   - a home step that stops the local model and expects a refusal, never a cloud answer.
6. **The event socket and the voice upload** go through the same address and rate rules.

Done when it matches S3's "done when" in the plan, plus Part A.

## How to work

`AGENTS.md` section 4 applies:
- plan;
- test-driven-development;
- a reviewer per part. For Part B, the reviewer's job is to reach an owner route from outside
  Tailscale, or to get around the rate limit;
- Ponytail per part;
- `set -o pipefail`;
- no AI attribution.

Consult the advisor after the plan, before the address and route-list code, before the rate
limiter, on a repeated failure, and before the report. The advisor switches off on 5 January.

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:
- the checks;
- Part A, with test names;
- the S3 table: each rule, with its tests;
- the final Tailscale-only and tunnel lists, as core has them;
- what the attacking reviewers tried, and what they found;
- the Ponytail result;
- the attribution check;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md docs/m13-plan.md`,
  pasted in full.
