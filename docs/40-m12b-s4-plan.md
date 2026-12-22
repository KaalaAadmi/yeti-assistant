# M12b session 4 plan: session 3's open points, then the wardrobe

**Goal:** close Q53–Q56 and the Chat routine card, then the wardrobe in core, web and phone, on a
fake Wardrobe Engine.

**Spec:** `docs/39-m12b-s4-wardrobe.md`; App flows "Wardrobe" and "Lights, colours and routines";
Connectors and API (Wardrobe Engine, `wardrobe` tools, `/v1/wardrobe`); Data model `outfit_log`.
Start commit `f31ed6b`.

Each step: failing test, code, mutation check, Ponytail review of the staged diff (behaviour
commits), commit, push. Screens also get a screenshot in `docs/design/built/`.

## Part A

1. **Q55.** `ApprovalService.request(..., minutes=APPROVAL_MINUTES)`. `HomeRoutines.propose` passes
   1440 when the approver is not the asker and only then. Both apps show the day with the time when
   it is not today. Tests: `test_a_routine_waiting_on_someone_else_lasts_a_day`,
   `test_other_approvals_keep_ten_minutes`, `test_a_lapsed_routine_never_runs`.
2. **Q56.** `ChatService.stream` yields SSE `notice {text}` and never adds it to the reply. Web and
   phone show it above the reply. The Discord bot sends it by DM only (the summary may be private,
   and a channel is not). Tests: `test_history_never_holds_another_persons_approval_summary`,
   `test_the_asker_still_sees_the_notice`, bot `test_a_notice_is_sent_by_dm_only`.
3. **Routine card in Chat.** SSE `card {kind: "routine", approval_id, routine_id, own, summary,
   definition, expires_at}` from the `ProposeRoutine` tool. Save signs `approval_id` with the same
   function as the Routines screen; Edit opens the editor pre-filled and sends `replaces:
   approval_id`, which expires the old pending approval so it can't be approved later. Not own: the
   card says who it waits for, no Save. Discord ignores cards. Tests:
   `test_the_card_is_what_the_approval_holds` (card definition and summary equal the stored action
   and summary), `test_an_edit_expires_the_one_it_replaces`, web and phone "Save signs the card's
   approval". Q53, Q54, Q55, Q56 marked ANSWERED.

## Part B: rules and where they come from

| Rule | Source |
| --- | --- |
| Owner only, everything | App flows screen table ("Wardrobe… Arnav"); Connectors `/v1/wardrobe` "Arnav" |
| Engine tags and picks; YETI calls it through the `wardrobe` tools and copies no logic | App flows "Wardrobe" |
| Photos stay in Immich; album "Clothes" | Connectors, Wardrobe Engine row |
| Ask, on office days, before events, every morning; each switchable | App flows step 3 |
| Request carries weather, event, recently worn; "wore this" updates the log | App flows step 3 |
| Events that call for one: dinner, wedding, interview | App flows step 3 |
| Buy-or-skip from a photo against what he owns | App flows step 4 |
| Tags can be corrected | App flows step 2 |
| Photos, body and sizes only on a local role; no fallback | Session prompt; TRD "Private data never falls back" |
| Defaults: office days on, events on, every morning off | `web/Web · Wardrobe.png` |

**Silent or contradictory, filed as questions, built to the recommendation:** the Engine's API
(no contract, so no live adapter); two different tool lists; `yeti-vision` can fall back to cloud,
so only `yeti-private` counts as local; photo upload in Chat; where verdicts are kept; which of
"evening before or that morning".

## Part B steps

4. **Routing** (advisor first). `models.LOCAL_ROLES = {PRIVATE}`; `Gateway.look(prompt, image,
   media_type, role=PRIVATE)` raises `CloudImage` for any other role before anything is sent.
   Tests first: `test_a_wardrobe_image_is_refused_for_every_cloud_role`,
   `test_no_local_role_mapped_says_cant_and_calls_nothing_else`. Chat: a message about body or
   sizes makes the turn private (`closing.BODY`):
   `test_a_message_about_sizes_runs_on_yeti_private`.
5. **Connector and service.** `connectors/fake_wardrobe.py` (`FakeWardrobe`: a dozen items with
   plain-colour PNGs built in code; `items`, `outfit(date, occasion, weather, event, recent,
   option)`, `add(photo)`, `retag`, `worn`, `verdict(photo)`, `verdicts`; tagging goes through
   `look`). Registry entry `wardrobe`; live has no adapter, so it is off. `yeti/wardrobe.py`
   (`Wardrobe`): owner check on every method, builds the outfit request. Migration 27: `outfit_log`
   as in the Data model (item ids as text: the Engine's).
6. **Routes** `GET /v1/wardrobe`, `POST /v1/wardrobe/items`, `PATCH /v1/wardrobe/items/{id}`,
   `POST /v1/wardrobe/worn`, `POST /v1/wardrobe/verdicts`; toggles in `/v1/wardrobe` +
   `PATCH /v1/wardrobe/settings` (stored in the routine settings table). Tests: Marco gets 403 on
   each.
7. **Chat tools** `outfit_today`, `log_worn` (data class `personal`, never offered to anyone but
   the owner), with a `card {kind: "outfit"}`. `add_item` and `shop_verdict` need a photo, which
   chat cannot carry: screen only.
8. **Brief and Today.** The morning brief and `GET /v1/today` carry the outfit when a toggle says
   so (office day from the plan, matching calendar event, or every morning).
9. **Web** Wardrobe page, Today card, chat card. **Phone** wardrobe screen, add item
   (`expo-image-picker`: the camera, which no installed package gives), Today card, chat card.
10. PROGRESS, QUESTIONS, HOME-TESTS, DESIGN.md differences. Reviewer per part, advisor, report.

## Review Focus

| Failure | Test | Step |
| --- | --- | --- |
| Another person reaches the wardrobe by chat, route or brief | `test_marco_cannot_reach_arnavs_wardrobe` | 5–8 |
| A photo goes to a cloud role when private is unmapped | `test_no_local_role_mapped_says_cant_and_calls_nothing_else` | 4 |
| A huge or non-image upload | `test_an_upload_must_be_a_small_jpeg_or_png` | 6 |
| Engine down: the brief must still go out | `test_the_brief_goes_out_without_an_outfit` | 8 |
| Sizes in a verdict or item name enter a cloud turn | `test_sizes_from_the_engine_escalate_the_turn` | 7 |

## Amendments from the advisor review (they override the text above)

- **No `replaces` field.** Edit re-sends the card's `routine_id`. A new proposal for an id settles
  the asker's own pending approvals for that id as `rejected` (never `expired`, so no notice). The
  route accepts an id that is saved and theirs or in their own pending approval; `change` comes from
  whether the store has it. Test: two pending changes, only the newest can save.
- **Save button** shows when `approver_id` is the asker, not when `own`. The card is built from the
  stored approval, never from the model's arguments. Test: card, sign, saved routine equals the card.
- Test that a removed or demoted person's waiting routine saves nothing.
- **Notice:** the interrupted line too. Check the bot is not told twice (`Outcomes.closed`), and the
  voice and held-web-read paths.
- **Photos:** `GET /v1/wardrobe/items/{id}/photo`, owner only, `Cache-Control: private, no-store`.
  Web fetches a blob.
- **Add item** is two calls: `POST /v1/wardrobe/tags` (tags, writes nothing), then
  `POST /v1/wardrobe/items` with the photo and the corrected tags. `look` raises on failure.
- **Engine data** is passed through a field allowlist; `closing.BODY` is narrow, checked in
  `ChatService.stream` before recall, with negative tests. Check `triage.py`.
- The outfit line is appended to the brief after phrasing, so no model sees it.
- Tool names start `Get…` for reads (`GetOutfit`, `LogWorn`). `wardrobe` stays out of `ROLE_SERVERS`.
- The fake's pick depends only on the request; recent wear comes from `outfit_log`.
- Phone: photo library as well as camera (the simulator has none).
- Questions: the Engine's own routes are outside core's guard (HOME-TESTS: confirm they are local
  before going live); `wardrobe_items` is not built; `outfit_log.item_ids` is text.
