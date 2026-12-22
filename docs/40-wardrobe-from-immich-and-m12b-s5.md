# Session prompt: the wardrobe reads Immich, Arnav only; then 12b session 5

## Start

1. `git pull` on `m12b-parity`. Record the starting commit.
2. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md`;
   - the last entry of `docs/PROGRESS.md`;
   - `docs/31-m12b-plan.md`, session 5;
   - `docs/wardrobe-engine-api.md`, written from the Wardrobe Engine's README and `app/main.py`:
     its routes, inputs and outputs, nothing else. You have no access to the Engine repo, and
     you must not look for its prompts.
3. Tailscale is off. Nothing answers on `localhost:4000` but the dev LiteLLM.

Arnav has re-exported the spec:
- App flows: YETI takes no photos. Arnav photographs clothes with the phone's own camera,
  Immich uploads them, he adds them to the album "Clothes", and the Engine reads and tags them.
- The PRD: the wardrobe is Arnav's alone.
- Connectors and API: the tools are `get_outfit` and `log_worn`.
- Data model: there is no `wardrobe_items` table.

Session 4's output was strong, and its privacy tests were the right ones. Two process failures
are fixed below:
- A test command piped into `tail` hid a failing exit code, so a red commit went in.
- Ponytail's review ran on 1 of 11 behaviour commits.

## Process rules (write both into AGENTS.md section 4)

- **Never trust a piped test result.** Run test commands with `set -o pipefail`, or with no
  pipe at all. A commit is made only after a run whose exit code is 0.
- **Ponytail, per part.** Run the `ponytail:ponytail-review` skill on each part's whole diff
  before that part's report, and act on it or say why not. Reading the diff yourself doesn't
  count. This replaces "before each commit", which wasn't kept.

## Part A: the wardrobe, done Arnav's way

1. **YETI takes and uploads no photos.**
   - Remove `expo-image-picker`, its plugin config, the camera and photo-library permissions,
     and every add-a-photo and photo-upload path, in both apps and in core: the photo
     upload, `POST …/tags` from a photo, and `POST …/items` with a photo.
   - Rebuild the dev client, and say the native module is gone.
   - Ponytail: delete the dead code. Don't keep it "for later".
2. **The live Engine adapter (Q57: A).** Write it from `docs/wardrobe-engine-api.md`, which
   lists every route, body and response. Three of the routes are marked "to add": the Engine
   repo is getting them on a branch in parallel.
   - Build to the documented shapes.
   - The fake Engine must serve exactly the documented routes. Add a test that fails if they
     drift, as with the fake core.
   - The adapter never runs against the real Engine in this session. `CONNECTORS_LIVE` stays
     empty.
3. **Map YETI onto the Engine, and delete what duplicates it:**
   - **Wardrobe screen:**
     - `GET /catalogue` (active, out, pending);
     - "New from Immich" lists the `pending` items, with Accept, "Same as…" and Discard
       (`/resolve`);
     - tag corrections and In the wash / Back (`PATCH /items/{id}`);
     - a Sync button (`POST /sync`);
     - photos through core from `GET /items/{id}/photo` (Arnav only);
     - Verdicts from `GET /buy-checks`.
   - An empty state and the add hint say how to add clothes: take a photo, then add it to
     "Clothes" in Immich.
   - **Chat tools:**
     - `get_outfit` → `POST /outfits`, with `source`;
     - `log_worn` → `POST /wears`, with the card's `suggestion_id` when there is one;
     - `buy_check` → `POST /buy-check`, from a link in any app, or from a photo sent to YETI by
       Discord DM (pass the attachment URL as `image_urls`). It returns the **local** verdict
       only. Bought or Skipped then go to `/decision`.
     - A shared Discord channel never gets a buy check.
   - **The outfit card** (Chat, Today, Wardrobe):
     - the collage, fetched by core from the Engine and served to Arnav only;
     - the outfits;
     - **Wore this** (`POST /wears` with `suggestion_id`);
     - **Another set** (`POST /outfits/{set_id}/another`), which shows the new set in place;
     - when the Engine says nothing new is left, the card says so.

     Replace the session 4 "Another option" with Another set.
   - **The verdict card:**
     - the local verdict;
     - Bought and Skipped;
     - a **Second opinion** button. Under the button, one line: "Sends your profile and these
       photos to a cloud model."
     - A tap calls `POST /buy-check/{id}/second-opinion` and shows the result under the local
       verdict, with "agrees" or "disagrees".
   - **Only Arnav's own tap calls the second opinion.** It is a button route in core, not a chat
     tool. Test both:
     - no tool the model can call reaches `/second-opinion`;
     - the route refuses anyone but Arnav.

     On Discord, the button exists only in Arnav's DM.
   - **History on the Wardrobe screen,** two tabs:
     - **Outfits** (`GET /outfit-sets`): each set with its occasion, date and source, its
       "another set" chain, and which one he wore;
     - **Verdicts** (`GET /buy-checks`): first verdict, any second opinions, and the decision.
   - **Item pictures** use `GET /items/{id}/photo?kind=cutout`.
     - The "New from Immich" list shows each new item's cut-out, with **Use the photo
       instead** (`PATCH {"cutout": "use_crop"}`) and **Cut out again** (`{"cutout": "redo"}`),
       so Arnav checks each cut-out once.
     - The fake Engine serves generated transparent PNGs and collages, never real photos.
   - **Delete YETI's `outfit_log`** with a new migration. The Engine keeps the wear log, and
     "recently worn" comes from it. Delete any YETI-side verdict storage too.
   - Engine `text` fields are the Engine's chat format. Show YETI's own cards from the
     structured fields. Use `text` only as the plain-text fallback, as on Discord.
4. **Model routing after the change.** Core no longer sends any wardrobe image to any model.
   - Remove the image path from `Gateway.look` if nothing else uses it.
   - Keep a test that no wardrobe photo ever reaches a model through core.
   - **Q64: A, plus one rule:** a turn that calls `get_outfit` or `log_worn`, or shows a
     wardrobe item, is `private`. That closes the "jeans W32 read back later" gap. Test it.
5. **Arnav only, proven everywhere.** Arnav means the owner. Marco, Priya, Jess and any future
   person must not see that the wardrobe exists. Add the tests that are missing, so all of
   these hold:
   - no Wardrobe entry in either app's navigation or More, and a direct `/wardrobe` URL on the
     web shows nothing;
   - every `/v1/wardrobe` route answers as if it didn't exist (the same status as an unknown
     route);
   - `/v1/today` has no outfit field at all for anyone else, not an empty one;
   - the wardrobe connector is absent from `/v1/health/connectors` and from the Services and
     System screens for anyone else;
   - the chat tools aren't offered to anyone else;
   - no push, notice, brief or Discord message names an item;
   - a shared Discord channel never gets an outfit, even when Arnav asks there.
6. **The other questions:**
   - Q58: keep the names. Q59: A. Q61: A. Q62: the morning, as built. Q63: the spec now says
     so. Mark them ANSWERED.
   - Q60: ANSWERED. The second opinion runs only when Arnav taps the button. It sends his
     profile, catalogue text and shop images to the cloud reviewer, and he keeps it that way.
     Everything else in the Engine stays local. Fix
     HOME-TESTS 2.19, which wrongly says every Engine route must be local: it's the vision and
     text routes that must be local with no fallback, plus `FALLBACK_MODEL` empty.
   - Add a question for milestone 13: the Engine has no published port, so how does
     production YETI reach it?
7. **The flaky `push.test.tsx`.** Use systematic-debugging. Find the cause or show why it can't
   be found.
8. **Update HOME-TESTS 2.19** for the Immich flow:
   - take a photo with the iPhone camera, let Immich upload it, add it to "Clothes";
   - expect it in YETI's Wardrobe as new, with a clean cut-out and tags. Also try a mirror
     selfie: expect no cut-out of you;
   - ask for an outfit, and expect a styled collage;
   - tap Another set twice, and expect no repeated outfit;
   - wear one, and expect History to show the chain and the one worn;
   - run a buy-check and expect no cloud call in the LiteLLM log until you tap Second
     opinion;
   - as anyone else, expect no trace of the wardrobe.

## Part B: 12b session 5 (People invites, Services, System, Usage)

Scope is `docs/31-m12b-plan.md` session 5, the designs in `docs/design/web/`
(People and inviting someone, Services and System, Usage) and the matching `ios-source`
screens. Write the plan first, citing the spec for each rule.

Rules:
- **Owner only:** Services, System and Usage are Arnav's alone, with the same "as if it
  doesn't exist" tests as the wardrobe.
- **The `AGENTS.md` limits hold:**
  - no Docker socket, Portainer or Authentik admin;
  - System and Services show health only from the read-only sources the spec names;
  - a restart or any other action goes through an approval, or isn't offered.

  Where the design shows something only those tools could give, it's a listed difference,
  not a workaround.
- **Invites:** follow the plan. The Authentik account part lands in milestone 13, so an
  invite here must not create an account, password or token outside the spec.
  - An invite is single-use and expires.
  - Only Arnav creates one, approved on his device.
  - Test that a used or expired invite is refused.
- **Usage:** read-only figures from the dev LiteLLM. Never per-person message text.
- **Both apps.** Each screen gets tests, a mutation check, a screenshot, a commit, then a push.

The advisor points are the same as last time: after the plan, before the invite and owner-only
code, on a repeated failure, and before the report.

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:
- the check numbers (every suite's exit code was 0);
- Part A, with test names, especially every "Arnav only" test;
- the Part B table (screen, status, routes, tests, screenshot, differences with reasons);
- the Ponytail review results for each part;
- the attribution check;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md`,
  pasted in full.
