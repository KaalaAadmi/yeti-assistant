# Sherpa's API (the contract YETI's `media` connector uses)

Sherpa is the household's media request service and Discord bot, in the homelab repo
(`apps/sherpa`). It holds every media app's key and has no delete or settings code. YETI holds only
Sherpa's bearer token: the `sherpa` item in the Vaultwarden `YETI` collection. It reaches Sherpa at
the address in "Connectors and API → Addresses" (box: `http://host.docker.internal:8320`; home
laptop: `http://homelab:8320`). This file is copied from Sherpa's code (`sherpa/api.py`,
`sherpa/models.py`) and is the contract. The fake Sherpa in YETI's tests must match it.

## Auth and errors

- Every call except `GET /health` needs `Authorization: Bearer <token>`. A wrong or missing token
  gets `401 {"error": "unauthorised"}`.
- `400 {"error": "bad request: ..."}` means a missing or invalid field.
- `422 {"error": "<plain words>"}` is something to tell the person, for example
  "The Matrix (1999) was already requested by Priya." or "Search first, then request one of the
  results".
- No route deletes or changes settings. A `DELETE` gets 405.

## Kinds

`movie`, `series`, `anime`, `music` (albums), `book` (ebook or audiobook), `comic`, `manga`.

## `GET /v1/search?kind=<kind>&q=<text>`

```json
{"results": [
  {"kind": "movie", "ref": "movie:603", "title": "The Matrix", "year": 1999,
   "subtitle": "", "overview": "...", "image": "https://...", "in_library": false,
   "display": "The Matrix (1999)"}
]}
```

- `ref` is the item's id in its app. Pass it back unchanged to request it.
- Sherpa remembers search results for 30 minutes. A request for a `ref` it no longer remembers
  needs `query` (the same search text) so Sherpa can search again.
- `in_library: true` means it's already requested or on disk.

## `POST /v1/request`

```json
{"kind": "movie", "ref": "movie:603", "query": "matrix",
 "format": "ebook",
 "for": {"yeti_user_id": "<YETI users.id>", "discord_id": 123456789, "name": "Priya"}}
```

- **Always send `for`.** Without `for`, Sherpa files the request as Arnav's, so YETI must never
  leave it out.
- **`for.name` is required.** Send `for.yeti_user_id` always. Send `for.discord_id` too when the
  person has a linked Discord account (`users.discord_id`), so their Discord and YETI requests are
  one history.
- **Who owns it:** a person with no Discord account is recorded by `yeti_user_id` and name, never
  under Arnav.
- **`format`** is only for books: `ebook` or `audiobook`.
- **The answer** is `201 {"request": <row>}`:

```json
{"request": {"id": 12, "kind": "movie", "title": "The Matrix", "year": 1999, "app": "seerr",
  "app_ref": "movie:603", "details": {"subtitle": "", "image": "..."},
  "requested_by": 123456789, "requested_by_name": "Priya", "yeti_user_id": "<uuid>",
  "source": "yeti", "status": "requested", "size_bytes": 0,
  "requested_at": "2026-12-03T10:00:00+00:00", "available_at": null, "announced_at": null,
  "deleted_at": null, "last_checked_at": null, "already_tracked": false}}
```

- **Statuses:** `requested`, `downloading`, `available`, `failed`, `deleted`.
- **Household requests are never held for approval.** The first person to request an item owns it
  until it's deleted from the library.

## `GET /v1/requests`

- `?yeti_user_id=<uuid>` returns that person's requests through YETI, newest first.
- `?discord_id=<id>` returns their requests made through Discord.
- Neither returns the 25 most recent of everyone's (`?limit=` changes it).

The answer is `{"requests": [<row>, ...]}`. A person sees only their own. The "everyone" form is
for Arnav only, and YETI's policy enforces that, not Sherpa.

## `GET /v1/downloads`

```json
{"downloads": [{"app": "radarr", "title": "...", "progress": 42, "eta": "00:12:30", "state": "downloading"}]}
```

## `GET /v1/space` (Arnav only, enforced by YETI)

```json
{"total_bytes": 0, "used_bytes": 0, "free_bytes": 0,
 "people": [{"requested_by": 123, "requested_by_name": "Priya", "items": 4, "bytes": 0}],
 "delete_first": [<row with "is_owner": false>, ...]}
```

`delete_first` lists other people's items before Arnav's, oldest and largest first. Deleting stays
manual.

## `GET /health`

`{"ok": true}`, with no token needed.
