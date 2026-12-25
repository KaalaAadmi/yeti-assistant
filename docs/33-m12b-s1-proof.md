# Session prompt: milestone 12b session 1, commit, fix six routes, prove the screens

Start the session as `AGENTS.md` section 4 says:
1. `git pull`.
2. Read `AGENTS.md`, `docs/QUESTIONS.md`, the last entry of `docs/PROGRESS.md` and
   `docs/HOME-TESTS.md`.
3. Record the starting commit right after the pull.

Work on `m12b-parity`.

## What I measured

I ran `bash docs/check-m12b-s1.sh` myself. It reads only, and it checks routes against the real
core's OpenAPI, not the fake. It printed:

- **Prompt 31 Part A is done.**
  - The plan exists.
  - Q47 to Q49 are answered.
  - `AGENTS.md` has the rule.
  - `HOME-TESTS.md` is one run, in three parts with a results log.
  Thank you. Next time, say so in the report.
- **No `pnpm` files.** Good.
- **Only one commit on `m12b-parity`**, the plan. All 14 screens and the other changes are
  uncommitted, and 13 screen files are untracked:
  - the modified files are `_layout.tsx`, `more.tsx`, `fake_core.py`, `theme.ts`, `ui.tsx`,
    `tests/fakeCore.ts` and `PROGRESS.md`;
  - the untracked screens are connectors, discord-link, history, home, lists, media, memory,
    note-detail, notes, people, person-detail, proposals and reminders.
  `today.tsx` and `voice-skills.tsx` appear in neither list. Say where they are.
- **6 of the 30 routes the screens call don't exist in core:**
  - `DELETE /v1/timers/{id}`
  - `GET /v1/notes/{id}`, `PUT /v1/notes/{id}`, `DELETE /v1/notes/{id}`
  - `GET /v1/people/{id}`
  - `POST /v1/discord/links`
- **One cast on an API call:** `apps/mobile/app/(app)/reminders.tsx` line 113, `as never`.
- **No screenshots** committed for 12b.

## Step 1: commit what exists, now

Commit the work as it stands, in small commits by concern (one per screen where you can), and
push. Nothing else until the work is safe on the branch. Then run `bash docs/check-m12b-s1.sh`
and paste its output in full.

## Step 2: why `tsc` passes with six routes that don't exist

If the screens use the typed client, `tsc` should fail on these routes. Find out why it doesn't:
- Regenerate the client in `packages/api-client` from core's current OpenAPI.
- Run `tsc` in `apps/mobile` and `apps/web`, and report what fails.
- If the schema file was edited by hand, or was stale, say so.
- Remove every cast on an API call, starting with `reminders.tsx:113`.
- From now on the client is only ever generated, never edited.

## Step 3: the six routes, one decision each

Read the spec section for each before deciding:
- **`POST /v1/discord/links`: remove it.** The app must never create a Discord link. Linking is
  `/link` in Discord followed by the person's own approval (App flows, "Linking a Discord
  account"); a route that links from the app would skip that approval. The Discord page uses only
  what exists:
  - the link status from the person's own record;
  - Unlink through `DELETE /v1/me/discord`;
  - pending link requests, which already show in Approvals.
- **`DELETE /v1/timers/{id}`.** Cancelling a timer is P0 (Reminders and timers). If core can't
  cancel one, add the route: a person may cancel only their own timers. Add tests per role.
- **`GET /v1/people/{id}`.** If the person detail screen can take everything from `GET /v1/people`
  (Arnav only), use that and add nothing. If it needs more, add the route, Arnav only, with tests
  showing every other role is refused.
- **`GET`, `PUT` and `DELETE /v1/notes/{id}`.**
  - Find how core already names one note (by id or by vault path) and use that.
  - Reading one note is P0. Add the route if it's missing: a personal note only for its owner, a
    shared note for the household.
  - For editing and deleting, follow the spec's notes rules: YETI writes freely only inside
    `YETI/`, and other changes are proposals.
  - If the spec doesn't say who may edit or delete a shared note, build reading only, and add the
    question to `QUESTIONS.md` with your recommendation.

Every route you add gets tests that each role sees only what it may see. Name the spec section in
the commit.

## Step 4: the fake core matches the real one

Add a core test that loads `apps/mobile/e2e/fake_core.py`. It fails on any route the fake serves
that core's OpenAPI doesn't have, ignoring `/__reset`. Fix the fake until it passes.

## Step 5: privacy is proven in core

Name the core tests, or add them:
- a flatmate never gets a private room;
- a partner gets a private room shared with her;
- nobody gets another person's notes or memory, by any route, including any you add in step 3.

The phone tests only show that a screen draws what core returns.

## Step 6: the honest table and the screenshots

Redo the table for the screens. Each row has:
- **Status:** done, partly done or not done.
- **Routes:** the real routes it calls.
- **Tests:** the test names.
- **Screenshot:** the file in `docs/design/built/`, committed.
- **Differences:** compared with its `ios-source` design (states not drawn, rows missing,
  different words).

"None" in Differences needs one line on what you compared. A screen without a committed
screenshot is "partly done".

## Step 7: run the script again

Run `bash docs/check-m12b-s1.sh` at the end and paste the output. Add to the script any routes
your screens now call that it doesn't list. It should show zero MISSING, zero casts, everything
committed, and the screenshots.

## The report

Follow `AGENTS.md` section 4:
- the two script outputs;
- the table;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md`,
  pasted in full. Not a code diff.
