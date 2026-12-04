# Milestone 8 plan: media through Sherpa (branch `m8-media`)

## Goal and done when
A request made in the web app and one made in Discord both reach Sherpa with the right person
attached (AGENTS.md §3). "Right person" means `for: {yeti_user_id, name, discord_id?}` is always
sent, and a person without Discord is never filed under Arnav.

## Sources of truth
- `docs/sherpa-api.md` (the contract) and the Sherpa patch `0001-Sherpa-API-...patch`.
- PRD media rows. TRD "Media through Sherpa". Connectors and API: the `media` and `downloads`
  tool servers. App flows: "Media requests".
- `QUESTIONS.md`: Q37 and Q38 are new (below).

## 1. Architecture

```
Web Media screen / chat / Discord bot
        │  (Discord is chat: the bot speaks as the linked person)
        ▼
 Policy gate ── role check, command log
        ▼
 media tools + /v1/media/* routes ──► Sherpa connector (the only code that builds `for`)
        ▼
 factory.sherpa(): fake Sherpa (ASGI app, same contract) │ live Sherpa (bearer token, URL)
```

Principles. The connector owns `for`, so no caller can forget it (**one place for each rule**). The
fake keeps to the contract and is served through `httpx2.ASGITransport`, so tests exercise real HTTP
shapes with no new dependency (**test the seam, not a mock**). Search results are fenced text, never
instructions (**untrusted content is data**).

## 2. Connector (`connectors/sherpa.py`)
- `Sherpa(open_http, fake, can_request, owner_discord_id)`. A client is opened per call, as the
  Home Assistant connector does, so none leaks.
- `person(user)` builds `for`: `yeti_user_id`, `name` (display name), and `discord_id` as an int
  when `User.discord_id` is set. The owner's Discord id is the `DISCORD_OWNER_ID` setting, because
  his row has no column for it (same rule as `discord_caller`).
- Methods: `search`, `request`, `mine`, `through_yeti`, `downloads`, `space`. Guests are refused in
  all of them. `space` is refused for anyone but the owner.
- `request` refuses a book with no `format` ("Is that the ebook or the audiobook?"). It refuses when
  `can_request` is false.
- `mine` asks `?yeti_user_id=` and, when the person has a Discord id, `?discord_id=` too, then keeps
  only rows that are theirs. Why filter: a Sherpa without the patch ignores `yeti_user_id` and
  answers with everyone's 25 most recent. The filter turns that into an empty list, not a leak.
- Errors: 422 becomes `Said` (a `ConnectorError` whose text is Sherpa's own plain words). 401, 400,
  5xx and network failures become fixed safe sentences. Nothing echoes a URL or a token.

### Modes (`MEDIA_LIVE_REQUESTS`)
`registry.resolve` gives `sherpa` mode `LIVE` in development only when `MEDIA_LIVE_REQUESTS=true`,
else `LIVE (read-only)`. Production is always `LIVE`. `factory.sherpa` sets
`can_request = registry.offers("sherpa", WRITE)`, so the tool is not offered and the connector
refuses too. Production ignores the setting (it joins the "ignored in production" list).

## 3. Fake Sherpa (`connectors/fake_sherpa.py`)
A Starlette app with the contract's paths, shapes, status codes and error texts.
- Bearer check on everything but `/health` (401 `{"error":"unauthorised"}`). A bad field is 400
  `bad request: ...`. `DELETE` is 405 (Starlette's own). A request for a forgotten `ref` is 422.
- Search memory for 30 minutes, with an injectable clock, and the `query` fallback.
- `for` rules from the patch: `name` required, and `yeti_user_id` or `discord_id` required. No
  `for` files the request as Arnav's.
- A seeded library (Inception by Priya, Arcane by Marco, Severance by Arnav) so the space report and
  "already requested" have something to say. Two films called Dune make an ambiguous title.
- One fake per app (`app.state.fake_sherpa`), so state survives between a request and "my
  requests" in development and never leaks between tests. The worker is a separate process, so it
  sees an empty fake: the ready notice is tested in-process and checked live at home.

## 4. Tools and policy
| Tool | Server | Risk | Who |
|---|---|---|---|
| `search_media(kind, query)` | `media` | read | owner, partner, flatmate |
| `request_media(kind, ref, format?, query?)` | `media` | write, no approval | same |
| `my_requests` | `media` | read | same |
| `queue_status` | `downloads` | read | same |
| `space_report` | `media-admin` | read | owner only |

- Guests get none (`ROLE_SERVERS["guest"]` is empty, and the tools are not registered for them).
- `space_report` is logged under `media-admin`: the existing rule "a server missing from
  `ROLE_SERVERS` is owner-only" then makes it owner-only in the policy, in the prompt line and in
  the tool list with no special case. The spec lists it on `media` with "(Arnav only)": same
  behaviour, one name different (Q38).
- `request_media` takes an optional `query` beyond the spec. Sherpa forgets results after 30
  minutes and a conversation can outlast that.
- Results are fenced (`<media_result ref=...>`) with `<` replaced, so a hostile title or overview
  can't close the fence. The prompt's new "Media" section says to ask which when several match, and
  "Ebook or audiobook?" for a book.

## 5. Discord
No new route. The bot already acts as the linked person (`users.by_discord_id`) and as Arnav for
`DISCORD_OWNER_ID`. `User` gains `discord_id` (selected in `USER_COLUMNS`) so the connector can send
it. An unlinked Discord account is a guest, so it has no tools.

## 6. "It's ready" (`media_ready.py`, job `check_media`)
Every 15 minutes the worker asks Sherpa for each non-guest person's `?yeti_user_id=` requests. A
row that is `available` and not yet in `media_announced` is claimed with `INSERT ... ON CONFLICT DO
NOTHING RETURNING`, so two workers cannot both send it. The claim wins, then `media.available` goes
to that person's channel and `Notifier.push` logs the kind and id (never the title). Migration
`20250101000015_media_announced.sql` holds `(request_id, available_at)`. Why poll everyone and not
track our own requests: only YETI-made requests carry a `yeti_user_id`, so the list already is "open
YETI-made requests", and a second table to keep in step would add a way to be wrong.

## 7. API (all signed-in non-guests; space is owner-only)
`GET /v1/media/search?kind=&q=`, `POST /v1/media/requests`, `GET /v1/media/requests`,
`GET /v1/media/downloads`, `GET /v1/media/space`. A 422 from Sherpa is a 422 with its words. The
write is logged in the command log like `/v1/home/actions`.

## 8. Web
`Media.tsx` in the shell for non-guests: search by kind with posters, a Request button (a book asks
ebook or audiobook first), My requests, Downloads, and Space for Arnav only. `Toasts` and
`api/events.ts` learn `media.available`.

## 9. Evals (8, main agent) and tests
Evals: request a film, ambiguous title, book format, already requested, what's downloading, a
flatmate's space report, a poisoned `overview`, a guest. They need a model, so they run on request
(`yeti.evals`), and the suite only checks that they load.

Tests (no network, no keys): `for` always sent from API, chat and Discord; a no-Discord person goes
under their own id and never Arnav's; `my_requests` shows only the asker's, even against an
unpatched Sherpa; `space_report` owner-only (tool absent, route 403, connector refuses);
`MEDIA_LIVE_REQUESTS` gates a live request in development and not in production; fake Sherpa
matches the contract (401, 400, 405, 422 texts, 30-minute memory, `query` fallback); the ready
notice is sent once across two runs; one contract test against the real Sherpa when
`SHERPA_TEST_URL` and `SHERPA_TEST_TOKEN` are set.

## Open choices
- **Q37.** The contract's 422 "was already requested by Priya" is the only already-tracked path it
  shows, so the fake files any repeat as a 422 naming the first requester. The patch's
  `already_tracked` flag may also mean a 201. The connector handles both.
- **Q38.** `space_report` lives under the server name `media-admin` (above).
