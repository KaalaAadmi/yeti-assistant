# Session prompt: finish 12b session 1, then session 2 (the web app restyled)

Start the session as `AGENTS.md` section 4 says:
1. `git pull`.
2. Read `AGENTS.md`, `docs/QUESTIONS.md`, the last entry of `docs/PROGRESS.md`,
   `docs/HOME-TESTS.md` and `docs/31-m12b-plan.md`.
3. Record the starting commit right after the pull.

I've re-exported the spec (App flows, Connectors and API). It now has:
- `GET /v1/notes/{id}`;
- `GET` and `DELETE /v1/timers/{id}`;
- the shared-note rule from Q50.

Stay on `m12b-parity` and push every commit.

Last session's report was the kind I can work with: measured, honest about the overstated
entry, and every row with its caveat. The fake-core test and the generated-only client were the
right fixes. Keep doing it that way.

## Part A: finish session 1 (small commits)

1. **Q50: option B.** Mark it ANSWERED in `QUESTIONS.md`.
   - Everyone in the house reads a shared note, and only its author edits it.
   - Its author, Arnav, or someone with the `shared_notes` grant may delete it.
   - A personal note is its author's alone.
   Build the delete side if it isn't there. Test each role, including a grantee and a flatmate
   without the grant.

2. **Test each privacy layer alone.** Your mutation check found that breaking only `Notes.read`
   passes, because `MemoryNotes._seen` scopes too. Two layers are good, but each must be proven
   by itself. Add a unit test on `Notes.read` alone and one on `MemoryNotes._seen` alone, so
   breaking either fails a test.

3. **The core gaps the screens need, all P0 data:**
   - **Timers:** add the total duration to `TimerOut` and draw the progress bar.
   - **A person's phones:** Person detail lists them using the existing `GET /v1/devices`, since
     Arnav can list anyone's, or a person filter on it. Don't add a field to `PersonOut` that
     duplicates it.
   - **Memory:**
     - add the data class (`personal` or `private`) to `MemoryOut`, and the source line ("From
       'Morning plans' · 3 Dec") where core stores one;
     - draw the All, Personal and Private filter and the private styling from the design;
     - if core doesn't store a memory's source, start storing it for new memories, and leave old
       ones without it.
   - **People:** show each person's phones and the Discord handle. Show the Blocked section with
     Allow, which uses the existing discord-blocks routes.

4. **The two hidden screens.**
   - **`voice-skills`: delete it.** It's a routines toggle list, not the design's Voice and
     skills. The milestone 10 routine toggles already sit in Settings → Mornings. Routines get
     their own screen in session 3. Remove the tab registration, the flow step and the
     screenshot.
   - **`discord-link`:** make it reachable from Settings → Accounts → Discord. It shows:
     - the link status from the person's own record;
     - Unlink through `DELETE /v1/me/discord`;
     - "how linking works" from the design.
     It never creates a link. Add a flow step and a screenshot.

5. **The settings gear.** It overlaps the header icons on Home, Note detail and others.
   - Settings belongs under More → Settings, as the design has it. Remove the floating gear from
     every screen.
   - If something only the gear reached would then be unreachable, say what, and where you put
     it.

6. **The design comparison you didn't finish.** Open each screenshot next to its `ios-source`
   design for the screens you compared from code only, or not at all: Today, Lists, Notes,
   Memory, History, Person detail and Media.
   - Fix what is in scope for P0:
     - Today's headings;
     - Notes grouped into personal and shared house;
     - History's filter chips;
     - Lists' swipe to tick and delete;
     - Media's state chips.
   - Write each difference you leave, with its reason, in the table.
   - Note detail keeps "Save" until the proposal flow lands. Say so in Differences.

7. **"Done" is now possible.** A screen is done when:
   - its tests pass;
   - its screenshot is committed;
   - every difference left is listed with a reason that is P1, a later session or a spec gap.

   Redo the table, then run `bash docs/check-m12b-s1.sh` and paste its output.

## Part B: session 2, the web app restyled

**First check:** are there exported pictures of the Figma web screens in `docs/design/web/`?
- **If the folder is empty**, stop Part B and say so. I'll export them. The web designs for People
  with invites, Lights, Wardrobe, Services and System, and Usage and Jobs are in
  `docs/design/ios-source/Web*.dc.html`. The rest of the web design is only in Figma.
- **If the pictures are there:**
  1. **Tokens.** The web imports `packages/design-tokens/tokens.css`. No raw hex values, font
     sizes or durations in `apps/web`. Add the same lint the phone has.
  2. **The shell** from the design:
     - the 248 px sidebar, the logo orb, the groups, the badge;
     - Settings and the person at the bottom;
     - the top bar with a menu sheet below 900 px.
  3. **The web orb** is the reference CSS orb with the tokens' states and glow, and it respects
     reduced motion.
  4. **Every existing web screen** is restyled to its picture, one at a time, each with its tests
     and a screenshot in `docs/design/built/web-*.png`. Use Playwright if it's installed;
     otherwise say how you captured them. No behaviour changes, only the look.
  5. **`packages/api-client`.** Move the web onto the shared client now. This was deferred in
     milestone 12. Do it screen by screen as you restyle each one. No casts on API calls, as on
     the phone.
  6. **A table per screen,** like Part A's: status, the routes it calls, its tests, its
     screenshot, and the differences from its picture.

If the session runs out, stop at a finished screen and say where.

## The report

Follow `AGENTS.md` section 4, with:
- the script output;
- both tables;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md`,
  pasted in full into your final reply. Your tool output never reaches me; only the reply does.
