# Wardrobe Engine API, as YETI uses it

Taken from `KaalaAadmi/wardrobe-engine` at commit `74d795e`: its README's "Service API",
`app/main.py` and `app/schema.sql`. It covers routes, inputs and outputs only. The Engine's
`prompts/` hold Arnav's profile. YETI never reads them, and an agent working on YETI must not
either.

Routes and fields marked **(to add)** or **(changes)** are built on the Engine's `yeti-routes` branch
(commits `5b75f77` to `2e6bac3`, reported 23 and 24 Dec), not merged or deployed yet. Until Arnav merges and redeploys
it, YETI builds against its fake Engine only. The shapes below are the ones that branch returns.

## Where it runs and how YETI authenticates

- **Address:** a FastAPI service on the K8 Plus, at `http://wardrobe-engine:8000` on the
  `homelab` Docker network. It has **no published port**, so YETI can only reach it from a
  container on that network (see "For milestone 13").
- **Auth:** every route except `/health` needs `Authorization: Bearer <API_TOKEN>`. YETI keeps
  the token in its Vaultwarden collection, as the `wardrobe` item.
- **Errors** are `{"error": "..."}`, except 401 and 422 (a bad `limit`, `source` or `kind`), which are
  FastAPI's `{"detail": ...}`. The adapter reads both. The statuses:
  - 400: a bad request;
  - 401: a bad or missing token;
  - 404: an unknown item or check;
  - 422: a bad query value;
  - 502: a model or Immich failure;
  - 503: the Engine has no token set.

## Item

The item is the model's `attrs` with Arnav's `overrides` on top, plus these fields:

```
id                 "T-012"   (T- tops, B- bottoms, L- layers, S- shoes, A- accessories; never reused)
category, subtype, name, colour, colour_family, ...   catalogue fields (top_length, rise, leg and
                   hem_break may be "unknown" on flat lays)
status             active | pending | out | retired | merged
source             album | purchase
asset_id           Immich asset id, or null for an unphotographed purchase
box                [x1, y1, x2, y2] crop in the photo, on a 0-1000 scale
confidence         0..1
uncertain          [field names]
possible_same_as   an item id, or null
merged_into        an item id, or null
product_image      a cached file, for purchase items
cutout             ok | use_crop | none   (to add)
```

YETI passes through catalogue fields it doesn't know, and shows the ones the design names.

## Routes

| Method | Path | Body or query | Returns |
|---|---|---|---|
| GET | `/health` | | `{"ok": true}`. No auth. |
| POST | `/sync` | | `{status: "ok" or "already_running", photos, added: [ids], updated: [ids], retired: [ids], pending, fit_unknown, gaps, errors: [{asset_id, error}], changed, text}` |
| GET | `/catalogue` | `?format=json` (or `md`), `&status=active,out,pending` | `{count, items: [Item]}` |
| GET | `/items/{id}` | | Item |
| PATCH | `/items/{id}` | `{"overrides": {...}, "status": "active" \| "back" \| "out" \| "retired"}`, both optional | Item. Overrides always win over the model and survive re-syncs. |
| POST | `/items/{id}/resolve` | `{"action": "accept" \| "same" \| "discard", "target": "L-003"}` | Item. Only for a `pending` item. `target` defaults to its `possible_same_as`. |
| GET | `/items/{id}/photo` **(to add)** | `?kind=cutout` (default) or `crop` | `cutout`: a PNG with a transparent background, falling back to the crop; `crop`: a JPEG. A purchase item without a photo gives its product image. 404 for an unknown item or one with no image. |
| PATCH | `/items/{id}` **(changes)** | also `{"cutout": "use_crop" \| "redo"}` | Item |
| GET | `/gaps` | `?force=false` | the gap report, plus `text` |
| POST | `/outfits` **(changes)** | as before, plus `"source": "chat" \| "today" \| "brief" \| "screen" \| "discord"` | as before, plus `set_id`, and a `suggestion_id` on each outfit. The set is stored. |
| POST | `/outfits/{set_id}/another` **(to add)** | optional `{"source": ..., "collages": 2}` | a new set for the same request and weather, repeating no item combination already shown in that chain of sets; stored with `previous_set_id`. `outfits` is empty, with a `text` that says so, when nothing new can be made. |
| GET | `/outfit-sets` **(to add)** | `?limit=20` (1 to 100) | `{"sets": [{id, created_at, request, source, previous_set_id, suggestions: [{id, rank, name, item_ids, has_collage, chosen_at}]}]}`, newest first |
| POST | `/wears` **(changes)** | `{"item_ids": [...], "suggestion_id": 12, "occasion": "date", "date": "2026-12-20"}`; give `suggestion_id` or `item_ids` | `{id, worn_on, item_ids}`. A `suggestion_id` marks that suggestion chosen. |
| POST | `/buy-check` **(changes)** | `{"url": "...", "image_urls": ["a Discord attachment URL"], "images_b64": [], "note": "€79"}` | the **local first pass only**: `{status: "ok", id, candidate, notes, first_pass, pairs_check, review: null, second_opinion: "available", text}`. `review_error` is gone. `status` is `"need_images"` or `"blocked"` as before. No cloud call. |
| POST | `/buy-check/{id}/second-opinion` **(to add)** | `?again=true` to run it fresh | `{id, requested_at, review: {agree, verdict, condition, colourway, reason, corrections}, text}`. The stored one comes back unless `again=true`. 400 for an old check made before this change (run the buy-check again). 502 if the reviewer fails or isn't set. **Sends Arnav's profile, the text catalogue and the shop images to a cloud model.** |
| POST | `/buy-check/{id}/decision` | `{"decision": "bought" \| "skipped", "colour": "Rust"}` | `{decision, item?, text?}`. "bought" adds the item at once. |
| GET | `/buy-checks` **(to add)** | `?limit=20` (1 to 100) | `{"checks": [{id, created_at, url, note, product_name, first_verdict, second_opinions: [{requested_at, verdict, agree}], decision, item_id}]}`, newest first, with no images |
| GET | `/files/collages/{file}` **(changes)** | | the collage PNG, a styled flat-lay of cut-outs (1080 × 1350). **Bearer auth**, like every other route. |

## What YETI maps onto them

| Arnav says or taps | YETI calls |
|---|---|
| "what should I wear tonight, date in town" | `POST /outfits` (the `get_outfit` tool) |
| "wearing number 1", or the Wore this button | `POST /wears` (the `log_worn` tool) |
| "should I get this?" plus a link (any app), or plus a photo (Discord DM only) | `POST /buy-check` (the `buy_check` tool): local verdict only, then Bought or Skipped → `/decision` |
| the **Second opinion** button on a verdict card (Arnav's tap only, never the model) | `POST /buy-check/{id}/second-opinion` |
| the **Another set** button on an outfit card, or "show me something else" | `POST /outfits/{set_id}/another` |
| Wore this on an outfit card | `POST /wears` with its `suggestion_id` |
| Wardrobe screen, History: outfits | `GET /outfit-sets` |
| Wardrobe screen, Sync | `POST /sync` |
| Wardrobe screen, "New from Immich": Accept, Same as…, Discard | `POST /items/{id}/resolve` |
| Wardrobe screen, correct a tag; In the wash / Back | `PATCH /items/{id}` |
| Wardrobe screen, Verdicts | `GET /buy-checks` |

## Facts YETI must respect

- **`POST /sync` and "bought" reply first and make cut-outs afterwards,** so a new item's `cutout` can be
  `none` for a while. `{"cutout": "redo"}` replies with `cutout: "none"`, and the new cut-out appears shortly after. YETI shows
  the crop until then and refreshes the item. No request ever runs the cut-out model. Items bought before this change keep their
  crop.
- **People in photos:** an item whose photo is labelled `on_body` or `mixed` by the vision model is never
  cut out. YETI's "New from Immich" review, with **Use the photo instead**, is the backstop for a wrong label.

- **The Engine reads Immich itself.** It syncs the album "Clothes" every 6 hours, and on
  `/sync`. YETI never talks to Immich and never takes, picks or uploads a photo.
- **The Engine keeps the wear log and the verdicts.** YETI stores neither.
- **Model routing inside the Engine:**
  - cataloguing, outfits, gaps and the first buy-or-skip pass use `wardrobe-vision` or
    `wardrobe-text`: local on the AI box, with no fallback;
  - background removal for cut-outs runs on the K8 Plus's CPU (`rembg`) in a separate, memory-capped
    child process during the sync, with no LiteLLM call;
  - the second opinion uses `wardrobe-review`, a **cloud** model (Gemini Flash).

  Every stage's system prompt starts with `prompts/profile.md`. So a second opinion sends
  Arnav's profile, the text catalogue and the shop's images to the cloud. Arnav has chosen to
  keep that, **only when he taps Second opinion**. No other path calls it (Q60).
- **`FALLBACK_MODEL` must stay empty.** If it's set, the local stages fall back to it, wardrobe
  photos included.

## For milestone 13

The Engine has no published port. Production YETI (core and worker) must either join the K8
Plus's `homelab` network, or the Engine gets a port bound to the Tailscale address only.
Decide this in milestone 13.

## Exact shapes (Q65), read from the `yeti-routes` code

**An outfit** in `POST /outfits` and `POST /outfits/{set_id}/another`:
- `suggestion_id`, `rank` (1 to 5), `name`;
- the slots, as item IDs: `top`, `layers[]`, `bottom`, `shoes` and `accessories[]`. Any of
  them can be `null` or empty;
- `styling`, `needs[]`, `why`, `conditions`;
- `items`: a map from item ID to label, for example `{"T-004": "T-004 ecru boxy tee"}`.

- `item_ids`: the outfit's item IDs in slot order (`top`, then `layers`, `bottom`, `shoes` and
  `accessories`), added by `2e6bac3`;
- `collage`: its own collage URL (`<PUBLIC_BASE_URL>/files/collages/<name>.png`), or `null` when
  it has none or its collage failed (`2e6bac3`).

`chosen_at` is only in `GET /outfit-sets`. The top-level `collages` list is still there for the
chat text. It only grows when a collage succeeds, so **never match collages to outfits by
position**. Read `outfit.collage`. Core fetches it with the token and serves it to Arnav only.

**The rest of the outfits response:**
- `request`: `{occasion, location, when, date, start, end}` as resolved;
- `weather`: its `source` is `seasonal_normals` beyond the forecast;
- `rejected`: `[{idea, reason}]`;
- `dropped`: `[...]`;
- `set_id`;
- `text`.

**A buy-check** (`POST /buy-check`, `status: "ok"`):
- **`candidate`:**
  - `source`: `link` or `photo`;
  - `colourways`;
  - `fetch_status`;
  - `my_note`;
  - `product`: the shop's data, for example `name`, `brand`, `offers` and `material`. It can
    be `{}` for a photo-only check. **The name is `candidate.product.name`**, not
    `candidate.name`. Show "This item" when it is missing.
- **`first_pass`:**
  - `verdict`: `BUY`, `SKIP` or `BUY_ONLY_IF`;
  - `condition`, which is the text after "only if";
  - `reason`;
  - `colourway`: `{pick, ranked: [{colour, works, note}]}`;
  - `decided_by`: `[{check, finding}]`;
  - `pairs`: `[{items, occasion}]`;
  - `redundant_with`, `fills_gap`, `beats_it`, `buy_instead`, `unassessed_colours`.
- `pairs_check`: `{valid_pairs, dropped, notes}`.

**A second opinion's `review`:** `{agree, verdict, condition, colourway, reason, corrections[]}`.
Its `verdict` uses the same three values. Here `colourway` is a plain string.

## The outfit request and the stored request (Q72), read from `yeti-routes` `app/main.py` and `app/outfits.py`

**`POST /outfits` body** (FastAPI's `OutfitRequest`; extra fields are ignored, and a missing
`occasion` is a 422):

```json
{"occasion": "dinner", "location": "Dublin", "when": "tonight", "date": "2026-12-24",
 "start": "19:30", "end": "23:00", "collages": 2, "source": "today"}
```

- `occasion` is the only required field.
- `when` is free text: `today`, `tonight`, `tomorrow`, `tomorrow night`, `this morning` and so
  on.
- `date` (YYYY-MM-DD) overrides the day in `when`. `start` and `end` are HH:MM.
- `location` defaults to Dublin.
- `source` is one of `chat`, `today`, `brief`, `screen` or `discord`.
- YETI never sends weather. The Engine fetches its own forecast.

**`POST /outfits/{set_id}/another` body** (optional): `{"source": "screen", "collages": 2}`.
The request and the weather come from the stored set.

**`request` in `GET /outfit-sets`** is the resolved object, not text:

```json
{"occasion": "dinner", "location": "Dublin", "when": "tonight", "date": null,
 "start": null, "end": null, "window": "Thu 24 Dec, 18:00-23:00", "season": "winter"}
```

`window` is a readable label made by the Engine. Show `occasion` and `window`.
