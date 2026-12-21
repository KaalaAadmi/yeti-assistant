# Handoff from the prompt 34 session (budget ran out, 21 Dec 2026)

This is the previous agent's own summary, written on the IBM laptop just before its budget
ran out. It is the agent's claim, not verified. Process ids, ports and /tmp paths are from that
machine and are stale. Since it was written, two more commits landed on m12b-parity:
77ff780 (Media restyle) and e2e2fab ("wip: before budget exhaustion", contents unchecked).

Prompt 36 folds this into docs/PROGRESS.md and deletes this file.

---

Previous conversation summary:

Goal
The user is building YETI, a personal home assistant, in /Users/arnavbhattacharya/Documents/helpful-useless-stuff/yeti-assistant. The session prompt is docs/34-finish-s1-start-web.md. It has two parts:

Part A: finish milestone 12b session 1 (phone app parity). This is done and pushed.
Part B: session 2, restyling the Next.js web app (apps/web) to the pictures in docs/design/web/*.png. This is in progress. B1 to B3 are done, plus 8 of about 20 screens. The next screen is Media.
Instructions
The user invoked /ponytail /using-superpowers /poteto-mode. In effect that means:

Minimal diffs, and reuse what exists.
Verify with real runs, and run mutation checks on new tests.
Write short declarative sentences with no long dashes and no colon connectors.
Cite the principles that shaped a decision.
Rules from the prompt and AGENTS.md section 4:

Stay on branch m12b-parity. Push every commit. Run git commit and git push as separate commands, wrapped in timeout.
The starting commit is 88bf4ab.
The final reply must contain all of these:
Output of bash docs/check-m12b-s1.sh pasted in. A saved copy is at /tmp/check-s1.txt. Re-run it before the end.
Both per-screen tables:
Part A: status, routes, tests, screenshot, differences.
Part B: the same columns for the web.
The "For Claude" section with git diff 88bf4ab..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md pasted in full. Tool output never reaches the user, so only the final reply counts.
Measured claims, an honest caveat on every row, and overstated entries called out.
"Done" for a screen means its tests pass, its screenshot is committed, and every remaining difference is listed with a reason (P1, a later session, or a spec gap).
Part B steps:
Tokens only in apps/web, with a lint. Done.
Shell. Done.
Web orb. Done. It is a hand-drawn CSS orb, and thinking-orbs was uninstalled.
Restyle every existing web screen to its picture, one at a time. Each gets tests and a screenshot at docs/design/built/web-*.png. No behaviour changes.
Move the web onto packages/api-client with no casts on API calls.
Write a per-screen table.
If the session runs out, stop at a finished screen and say where.
Do not stop on a single command rejection without a reason.
Discoveries
Tooling

Core: uv run pytest and uv run ruff check .. The last run was 1100 passed, 13 skipped. Core has not changed.
Mobile checks, from apps/mobile: npx tsc --noEmit and npx jest. 95 tests passed. They have not been re-run since the web work, and the shared packages have not changed.
Web checks, from apps/web: npx tsc --noEmit and npx vitest run.
Now 84 tests pass in 15 files. tsc is clean.
Shell commands over about 30 seconds time out, so wrap long ones in timeout.
Scratch Postgres: port 5544. Use export PATH=/opt/homebrew/opt/postgresql@17/bin:$PATH DATABASE_TEST_URL="postgresql://yeti_dev@localhost:5544/yeti_scratch". To restart: pg_ctl -D /tmp/yetipg -o "-p 5544 -k /tmp" start.
Background servers:
Next dev server: pid 21599, port 3100. Start it with execute_command using background: true and cd apps/web && npx next dev -p 3100.
Fake core: now pid 50782, port 8000. It was restarted after fake_core.py was edited. It must be restarted after every edit, because it does not hot reload.
Start it with background: true and cd core && uv run python ../apps/mobile/e2e/fake_core.py.
Metro: pid 560. Kill all three at the end.
Fake core contents:
It has CORS enabled and three dev users (Arnav the owner, Marco the flatmate, Jess the guest). There is no Priya.
It serves these routes:
/v1/today, with office_week.days dated 12–16 Oct, so no "today" circle shows.
/v1/reminders, which now serves a repeating reminder, a shared reminder and a place reminder.
/v1/timers, which returns one "Pasta timer" due in about 3 minutes.
/v1/notes, /v1/memories and /v1/media/{requests,downloads,space,search}, plus POST /v1/media/requests.
/v1/proposals.
It has no /v1/passkeys, /v1/history, /v1/connect/google*, /v1/conversations or /v1/health/connectors. Check route coverage before each of those screens. Add routes only when needed, and note it.
Screenshot harness: apps/web/e2e/shoot.mjs, using playwright-core with the system Chrome. Playwright itself is not installed, and the report must say so.
Usage, from apps/web: timeout 100 node e2e/shoot.mjs <role> ../../docs/design/built web- 1440 <Screen>.
The output file is docs/design/built/web-<screen lowercased>.png.
picker is a special screen name that skips the sign-in.
Below 900 px width it opens the Menu first.
Lint: apps/web/src/no-raw-values.test.ts bans hex, rgba(, font-size, line-height and time literals in .ts, .tsx and .css under src. Use the var(--space-*), --type-web-*, --state-* and --motion-* tokens. Tokens exist for --state-private, --state-private-subtle, --state-warning(-subtle), --state-success(-subtle), --state-danger(-subtle), --accent-primary, --accent-text, --accent-subtle, --text-on-accent, --surface-card, --surface-elevated, --bg-raised, --border-subtle and --border-strong.
Shared CSS classes in globals.css (reuse these):
Page pieces: .page-head, .tabs, .split, .cards, .card, .card.pending, .chip, .chip.ok, .chip.warn-chip, .warn, .notice, .caption, .acts, button.danger.
Added this session:
button.primary and button.icon.
Rows: .rows, .row, .grow, .row .mono.
Today: .today-grid, .week, .big, .mono.
Lists: .list-grid, .add-row, .items.
Reminders: .timer, .bar.
Notes: .notes, .notes-list, .notes-detail, .note-row, .search.
Memory: .fact, .fact.private, button.forget.
Test patterns:
Tests stub fetch with vi.stubGlobal and build a Request. They mock @/api/events as vi.mock("@/api/events", () => ({ watchEvents: () => () => undefined })) when a screen is rendered alone.
Accessible names matter. A regex like /Gift ideas/ also matches the Delete note Gift ideas button, so anchor with ^.
Mutation checks: cp the file to /tmp/*.bak, sed -i '' a break, run the test, then restore it and re-run everything. A mutation that breaks all tests does not isolate a single test, so mutate one behaviour at a time.
Nav buttons stay <button>s. The Approvals button also contains the badge text, so tests match /^Approvals/.
Role rules:
Guests see only Chat.
Today, Approvals, Home, Lists, Reminders, Notes, Memory and Media are hidden from guests.
History shows to all non-guests. The design puts History under "House", but there is no behaviour change, so this stays a noted difference.
People, Connectors and Proposals are owner-only.
Settings is hidden from guests.
Casts and raw fetch still in web (for "no casts on API calls"):
People.tsx:~38: devs.data as Device[].
Settings.tsx:~37 and ~42: data as Device[] and data as NoticeSetting[].
Home.tsx and Media.tsx use raw fetch with CORE_URL. They need migrating to api(me.role).
Approvals.tsx has a local Approval type, left as is.
Done: the Lists delete cast was replaced with res.data?.waiting_approval === true, and the Today office_week cast was replaced with a narrowing helper weekOf. A cast w.days as Day[] remains inside weekOf after an Array.isArray check.
Media design (picture docs/design/web/Media.png, just viewed; nothing edited yet):

Layout:
h1 "Media", a muted subtitle "Requests go through Seerr. Everything else is on Jellyfin.", and a pink "+ Request" button at the top right.
A wide search bar "Search films and shows".
A "Requests" heading, then a grid of poster cards.
Each poster card has a gradient placeholder poster (about 250×375), a title ("Dune: Part Three"), a meta line "Film · requested by Arnav" and a status chip:
Available (green).
"Downloading 64%" (grey).
"Waiting for Arnav" (amber).
"Not released yet" (grey).
A caption underneath says flatmate requests need the owner's approval.
Current Media.tsx:
The root is <main> with <h2>Media</h2>.
It has a Kind <select> (movie, series, anime, music, book, comic, manga), a Search input and button, and a results list.
Each result has a Request button labelled Request {display}, and "Already requested" if in_library.
Books ask "Ebook or audiobook?" with Ebook and Audiobook buttons before the POST.
There are sections "My requests" ({title} ({year}): {status}), "Downloads" ({title}: {progress}%, about {eta} left) and, for the owner only, "Space" (aria-label "Space", "Used X of Y, Z free", per-person rows, "Delete first" list filtered to non-owner items).
It uses raw fetch to /v1/media/requests, /downloads, /space, /search and POST /requests, with the X-Dev-User header. It listens for the yeti:media window event. It shows "(demo data)" if body.fake.
Existing Media.test.tsx assertions to keep satisfied:
The Kind label and Search label (the input). The button named "Search" must also exist.
Request Dune (2021), "Requested Dune (2021).", and no Request button plus "Already requested" for in_library.
"Ebook or audiobook?", and the Audiobook button posting format: "audiobook".
The Matrix (1999): requested, Arcane: 42%, the Space label, Inception (8 GB), no Severance (, and no /v1/media/space call for a non-owner.
If the layout changes these, update the tests with a reason.
The raw fetch is migrating. packages/api-client/src/schema.d.ts has paths at lines ~1006 to 1060 (/v1/media/downloads, /requests, /search, /space) and a MediaRequest schema at ~2012. Check whether the response types are typed or {[key:string]:unknown} before using api(me.role).
Known gaps:
Core's requests give {id, kind, title, year, status}. There is no requested-by, no poster and no "Needs you" or "Not released yet" signal. List these as differences.
The Space and search/request flows are not in the picture.
Posters can use image from search results, with a gradient fallback.
Accomplished
Part A is done and pushed. Commits 25e07d6 through 48ea941 and 7a5f92e, with 15 phone screenshots and the check script at 0 missing routes, 15 screenshots and 0 unlisted routes.

Part B, all pushed to origin/m12b-parity:

7c92c52: the web moved onto packages/api-client.
3a6e9f6: B1 to B3.
Tokens-only globals.css.
The lint.
Orb.tsx and its tests.
The Shell.tsx sidebar with the Approvals badge and person card.
3bb5ab2: Chat and sign-in restyled (web-chat.png, web-sign-in.png).
0a408e5: Approvals restyled (web-approvals.png).
c75298d: Today.
It is now a card grid: Weather, Commute with leg rows, Office week with day circles, Morning brief, a Shopping and reminders card, and a "Tomorrow" card with an Office/Home/Off control that issues PUT /v1/office-days/{tomorrow} with {planned}.
New Today.test.tsx has 4 tests, and the mutation check was seen to fail.
Screenshot web-today.png.
7301253: Lists.
Two-column cards with Shared or Only-you chips, an add row, ticked items sorted below, and delete icons.
New Lists.test.tsx has 2 tests, and the sort mutation check was seen to fail.
Screenshot web-lists.png.
c635d84: Reminders.
Grouped rows (Today, Repeating, Places) plus a "Went off" section. A Timers card (live countdown, progress bar, Cancel timer via DELETE /v1/timers/{id}) and a "New reminder" toggle for the add form.
New Reminders.test.tsx has 4 tests, and mutation checks failed as expected.
fake_core.py was updated, as above.
Screenshot web-reminders.png.
916350b: Notes.
A list and detail layout with search, Personal and Shared house groups, a delete icon on your own notes, and a detail pane. The new-note form shows when nothing is picked.
New Notes.test.tsx has 3 tests, and the search mutation failed as expected.
Screenshot web-notes.png.
3af5ad6: Memory.
Tabs All, Personal and Private with counts, rows with a source and date line, private rows styled purple, and Edit and Forget buttons.
New Memory.test.tsx has 2 tests, and mutation checks failed as expected.
Screenshot web-memory.png.
Known differences so far (for the per-screen table):

Chat:
No mascot asset, and no mic or plus buttons.
No conversation search, TODAY and YESTERDAY grouping, subtitles, or Web and Personal tags.
The greeting wording differs.
The status card has no timer or sub-step icons.
Sign-in: no mascot, and the subtitle wording differs.
Approvals:
No "Marco asked in Base Camp · 2 min ago" meta, because core gives no requester or channel.
The "Passkey registered" chip is unverified, because the fake core has no /v1/passkeys.
No browser name.
The category chip shows the raw category.
Today:
No calendar events card, "feels like", wind warning, source count or leg times, because the API lacks them.
The Tomorrow card shows at all hours, not only at 21:30.
It does not read the current plan, so the pressed state only appears after a click in the session.
The extra Shopping and reminders card is not in the picture.
The greeting uses browser time.
The fake core's week days are October, so no "today" circle shows in the screenshot.
Lists:
No "New list" button, per-item person attribution, 220 ms slide or Undo.
The chips read "Shared with the house" and "Only you" instead of "Shared · 4 people" and "Personal".
The delete icon sits slightly high.
The screenshot shows fake data (Groceries, Hardware store).
Reminders:
The chips say "Repeats", not "Weekly", because there is no frequency in the API.
There is no "rings in the kitchen" text.
"Went off" and the Cancel text buttons are extras not in the picture.
Times use browser-local time.
The Timers card only shows when timers exist.
Notes:
No "Saved 2 min ago" autosave, no YETI "Review" proposal banner, no vault search, no private Health log lock row, and the detail pane is read-only.
Search is client-side over title and body.
The New pane keeps the old textarea form.
Memory:
No Search button.
No Forget confirmation ("Forget this? It can't be undone.") or 220 ms collapse, because the prompt says no behaviour changes.
Edit is kept although the picture has none.
The subtitle wording differs.
Relevant files / directories
Docs and spec

docs/34-finish-s1-start-web.md (the prompt)
AGENTS.md
docs/QUESTIONS.md (re-read before editing)
docs/PROGRESS.md
docs/HOME-TESTS.md
docs/check-m12b-s1.sh
docs/design/DESIGN.md
docs/design/web/*.png (the pictures)
docs/design/built/web-{chat,sign-in,approvals,today,lists,reminders,notes,memory}.png (done)
Web app (apps/web)

next.config.mjs, package.json, vitest.config.ts, e2e/shoot.mjs
src/app/globals.css, src/app/layout.tsx, src/no-raw-values.test.ts
src/api/client.ts (exports api(devUser) and CORE_URL), src/api/events.ts, src/session.ts (Me = {role, name}), src/passkey.ts
src/components/:
Done (with tests): Shell, Orb, Requests, Chat, LoginPicker, Approvals, Today, Lists, Reminders, Notes, Memory.
To do:
Media.tsx (next; raw fetch) and Media.test.tsx.
Home.tsx (raw fetch) and Home.test.tsx.
People.tsx (cast), Connectors.tsx, History.tsx, Proposals.tsx, Settings.tsx (casts), and the sub-sections Calendars.tsx, Location.tsx and Mornings.tsx.
Toasts.tsx is not yet restyled. Its CSS classes .toasts, .toast, .toast .acts, .toast .x and .toast.problem exist, but the component still uses <aside className="toasts" aria-label="Reminders and notices"> with <div role="status"> and no .toast class. Keep that aria-label, because Daily.test.tsx uses it.
Older tests that cover other screens: Screens.test.tsx (notes, memory, proposals, history, location and similar flows), Daily.test.tsx (toasts, reminders, lists, people and night-check flows), Shell.test.tsx, Approvals.test.tsx, Chat.test.tsx, Requests.test.tsx, Orb.test.tsx.
Shared and other

packages/design-tokens/tokens.css
packages/api-client/src/schema.d.ts
apps/mobile/e2e/fake_core.py (modified for CORS and reminders)
apps/mobile/src/useApprovalCount.ts
Temporary

/tmp/check-s1.txt, /tmp/Rem.bak, /tmp/Notes.bak, /tmp/Mem.bak, and /tmp/cur-*.png (stale old-style screenshots).
What's next
Media:
Rewrite as the poster-card grid with the "+ Request" button, a search bar, a "Requests" heading, status chips and a caption.
Keep the Kind select, the Search label and button, and the book format prompt behind the Request action.
Migrate the raw fetches to api(me.role) with no casts.
Update Media.test.tsx with a reason if labels change, and add tests with a mutation check.
Then restart nothing (the fake core already serves the media routes), take the screenshot to docs/design/built/web-media.png, then commit and push separately.
Then, one at a time:
View each picture first. Restyle with the shared CSS classes. Remove casts and raw fetches in that file. Keep behaviour and accessible names.
Run npx tsc --noEmit and npx vitest run. Add tests with a mutation check. Take the screenshot, commit, and push.
The screens: Home, People, Connectors, History, Proposals, Settings, then Toasts.
The sub-sections (Calendars, Location, Mornings) and the Web · pictures (Wardrobe, Services and System, Usage and Jobs, Bedroom light and routines, People and inviting someone) only if they map to existing screens.
Before each screen, check the fake core's route coverage. Pictures not yet viewed: Home, People, Connectors, History, Proposals, Settings, Toasts and notices, the chat loading, offline and failed states, the Role matrix and Role pictures, and the Web · set.
Final steps:
Re-run the web lint, tsc and vitest, and re-run the mobile jest and tsc.
Re-run bash docs/check-m12b-s1.sh and consider adding a web section.
Update docs/PROGRESS.md with a new entry, docs/QUESTIONS.md (re-read first), docs/HOME-TESTS.md and AGENTS.md if warranted.
Kill the background servers (pids 21599, 50782 and 560).
Final reply contents:
The check-m12b-s1.sh output.
The Part A table (rows: Today, Notes, History, Lists, Media, Memory, People, Person detail, Reminders, Note detail, Home, More, Proposals, Connectors, Discord link).
The Part B table (columns: status, routes, tests, screenshot, differences), using the differences above and the screens still to do.
The "For Claude" git diff 88bf4ab..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md, pasted in full.
The principles cited.
The caveats:
The web screenshots use playwright-core with the system Chrome, because Playwright is not installed.
The fake core is a simulator aid and does not test core.
The scratch Postgres was used for real-SQL tests.
The phone Maestro results come from the iPhone 17 only.
The Lists swipe is tested through a mocked Swipeable.
The gear was hidden with defaults write, and the app.config.ts fix is unverified until a native rebuild.
The Media "Needs you" and "Not released yet" chips and the History "Needs you" state have no core signal.
The web differences listed above, plus: no mascot asset, History visible to non-owners, and the fake core has only three users.
