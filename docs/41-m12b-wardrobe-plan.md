# Plan: the wardrobe reads Immich, Arnav only (prompt 40, Part A)

- [ ] **Adapter and fake** (`connectors/wardrobe.py`, `connectors/fake_wardrobe.py`): one httpx
  client, the fake an ASGI app behind it, as for Sherpa. Test: the fake's routes equal the route
  table in `wardrobe-engine-api.md`, both ways. Writes only when the registry offers `write`.
- [ ] **Service and routes**: catalogue, sync, resolve, patch, photo, collage, outfits, another,
  worn, history, second opinion, decision, settings. No photo goes in. `outfit_log` dropped
  (migration 28). The brief says only that an outfit is on Today.
- [ ] **Chat**: `get_outfit`, `log_worn`, `buy_check`. The turn moves to `yeti-private` *before*
  the tool runs, so the Engine is called once. Discord sends `dm` and `image_urls`; a missing `dm`
  means a shared channel. Second opinion, Bought and Skipped are buttons, never tools.
- [ ] **Arnav only**: one gate answers 404 for `/v1/wardrobe*` to everyone else; `/v1/today` has no
  `outfit` key; tests for each line of prompt 40 point 5.
- [ ] **Model routing**: remove `Gateway.look`; test that no image reaches a model; a shopping-list
  read-back with a size stays private.
- [ ] **Apps**: screens and cards on the new shapes; remove `expo-image-picker`; prebuild.
- [ ] Questions, HOME-TESTS 2.19, progress, Ponytail review of the whole diff.

**Assumed, not documented (Q65):** the bodies of `POST /outfits`, `/outfits/{set_id}/another` and
`/buy-check`, and how an outfit names its collage. They are read in one place
(`yeti/wardrobe.py`) and served by the fake.
