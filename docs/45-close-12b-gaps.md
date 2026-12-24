# Session prompt: close 12b's P0 gaps (Q88), so the fakes can't hide a gap again, then merge

## Start

1. `git pull` on `m12b-parity`. Record the starting commit.
2. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md` (Q75 to Q89);
   - the last entry of `docs/PROGRESS.md`, especially the section 11 table;
   - `docs/m13-plan.md`.
3. Tailscale is off. Nothing answers on `localhost:4000` but the dev LiteLLM.

Arnav has re-exported the spec. The TRD now has "Decided for milestone 13", which records the
answers below, the voice cap and `YETI_TTS_VOICE`.

The last session's close-out was the most useful report so far. It refused to merge, and it
found that the fake core and the tests had invented fields core never sends. That is the
pattern this session ends for good.

## Answers to record (mark each ANSWERED in QUESTIONS.md)

- **Q75:** refuse to start, for `YETI_DEV_LOGIN` only.
- **Q76:** A, with three conditions:
  - while there is no owner, the first sign-in with `YETI_OWNER_EMAIL` becomes the owner, but
    only with `email_verified` true and from a Tailscale address;
  - YETI then binds the `sub`, and only the `sub` counts after that;
  - test all three.
- **Q77:** A. **Q78:** as recommended. **Q79:** A. **Q80:** A. Arnav sets AdGuard as the
  tailnet's DNS for that name. **Q81, Q82, Q83, Q84, Q85, Q86:** as recommended.
- **Q87:** as recommended, plus a strict Content Security Policy on the web app, because the
  refresh token sits in session storage.
- **Q89:** C.
- **Q88:**
  - build a to e, plus the phone's room "private to" setting;
  - waive f (the leave-by widget) until after Gate 0, and say so in `DESIGN.md` section 11.

## Part A: make invented fields impossible (do this first)

1. **Real response models for every route the apps call.** Today several routes return
   untyped dicts, so the generated client types them as `{[key: string]: unknown}` and
   anything goes. Give each route a pydantic response model: `brief`, `office_week`, the media
   responses and every other route still untyped. Regenerate `packages/api-client`. List the
   routes you typed.
2. **The fakes answer only in core's shapes.** Add a test that validates every response
   `apps/mobile/e2e/fake_core.py` serves against core's OpenAPI response schema for that
   route, and fails on any field the schema lacks. The web's `dev_core.py` is real core, so it
   needs no test.
3. **App tests use typed fixtures.** In web and phone tests, a response fixture must be typed
   from `packages/api-client`'s generated types, so a made-up field fails `tsc`. Fix the tests
   that invented weather, legs or running-late fields.
4. **Screenshots for the rows Q88 touches** (Today, Reminders, Lists, web research) are taken
   against **real dev core**, on the web and the phone. Point the phone at the web's
   `dev_core.py` with seeded data, not at `fake_core.py`.

## Part B: build Q88 a to e, and the room setting

- **a. Today's weather, Luas and bus legs, and running late, in both apps.**
  - Core already uses these when it writes the brief (the brief's text names Met Éireann).
    Store them in the brief, structured: the weather now and for the day, each leg with its
    times, and a running-late state with its choices.
  - Return them through the typed `brief` model.
  - Both Today screens show them as the design does.
  - Test with the connectors' fakes, through real core.
- **b. In-app notices on the phone.** A reminder, timer, running-late or approval notice that
  arrives while the app is open shows as an in-app notice, with its buttons, as the web's toast
  does. The system banner stays off in the foreground, so nothing shows twice. Test each kind.
- **c. The phone's Reminders:**
  - a place reminder shows its place, and the list has a Places group;
  - a repeating reminder is marked as repeating;
  - the phone's Lists shows a list's place where it has one.

  Match the web.
- **d. Web research sources, in both apps.** An answer that used web research shows its source
  chips, and links are tappable. A link opens in the browser, never inside YETI. Core already
  has the sources (`test_web`); return them on the turn, in a typed field.
- **e. The web can mark today as a day off,** as Chat and the phone can.
- **The room setting on the phone:** Arnav can set a room "private to" someone, as on the web,
  with the same approval rule.
- **The smaller items left last time:**
  - tapping Undo twice makes one approval, not two;
  - an Undo still waiting when the purge runs loses the person's name too;
  - the phone takes "today" and "tomorrow" from the local date, Europe/Dublin, never UTC.
    Test 00:30 Irish summer time.

## Part C: the section 11 check, again, then merge

1. Redo the section 11 table. For every row marked "both", prove it at the **field** level:
   - name the response field each app shows;
   - name the typed fixture;
   - name the real-core screenshot.

   "Rests on test names" isn't enough this time.
2. **If no P0 row is missing from an app** (f is waived):
   - `git merge --no-ff m12b-parity` into `main`;
   - run every suite on `main`;
   - push `main`;
   - tick 12b in `AGENTS.md`;
   - update the roadmap line in `PROGRESS.md`.
3. **Otherwise:** don't merge. List what's left.

## How to work

`AGENTS.md` section 4 applies:
- Superpowers: plan, test-driven-development, one reviewer per part, verification;
- Ponytail's review per part;
- `set -o pipefail`;
- no AI attribution.

Consult the advisor after the plan, before Part A's schema test, on a repeated failure, and
before the merge.

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:
- the checks;
- the routes you typed;
- Part B, with test names;
- the field-level section 11 table;
- whether `main` was merged, with its commit;
- the Ponytail and review results;
- the attribution check;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md docs/m13-plan.md`,
  pasted in full.
