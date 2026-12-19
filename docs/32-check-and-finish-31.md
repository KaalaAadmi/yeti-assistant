# Session prompt: check and finish prompt 31

Start the session as `AGENTS.md` section 4 says:
1. `git pull`.
2. Read `AGENTS.md`, `docs/QUESTIONS.md`, the last entry of `docs/PROGRESS.md` and
   `docs/HOME-TESTS.md`.
3. Record the starting commit right after the pull.

Keep `docs/31-m12b-start.md` open: this session is checked against it. If it isn't in the repo,
it is the prompt you were given last session, and committing it is step A1.

## Why this session

The last session's reply lists 14 phone screens and 84 passing mobile tests. That may be good
work, but I can't accept it:
- **Part A wasn't done.** `QUESTIONS.md` and `PROGRESS.md` are unchanged. Nothing says whether:
  - my re-exported docs and prompts were committed;
  - Q47 to Q49 were answered;
  - `AGENTS.md` got the new home-test rule;
  - `HOME-TESTS.md` was rewritten as one end-to-end run.
- **B0 is missing.** There's no `docs/31-m12b-plan.md`.
- **No screen is shown as finished the way B1 defines it.** There's no Maestro flow or
  screenshot per screen, and no line on where it differs from its design. 16 tests for 14 screens
  plus the role rules is thin.
- **Some claims need checking:**
  - `connectors.tsx` is said to monitor "Plex". YETI has no Plex: media is Seerr and Jellyfin
    through Sherpa.
  - `media.tsx` shows "active downloads" and a low-disk banner. Do those come from routes core
    really has?
  - `today.tsx` doesn't mention the night-before question, "coming up", the loading state or the
    running-late card.
  - The commands now use `pnpm --filter`. Until now the repo used `npm` and `npx`.
- **No branch, no commits, and no "For Claude".**

Same as session 2 of milestone 12: none of this means the code is wrong. It means I can't see
what's right.

## Part A: what prompt 31 Part A asked (on `main`)

Do each step that isn't done, and say which ones already were.
1. Commit my re-exported docs, `docs/30-close-m12.md` and `docs/31-m12b-start.md`.
2. Mark Q47, Q48 and Q49 ANSWERED, exactly as prompt 31 A2 says. Fix the line in milestone 12's
   closing entry that read my result as a home pass.
3. Add the home-test rule to `AGENTS.md` sections 2, 3 and 4, as prompt 31 A3 says.
4. Rewrite `docs/HOME-TESTS.md` as one end-to-end run, as prompt 31 A4 says:
   - set up once;
   - journeys;
   - failure and security checks;
   - each step tagged with the milestones it proves;
   - a results block at the end.
   List every step you merged or dropped, and why.

## Part B: make the record true (on `m12b-parity`)

1. **Branch.** Say which branch last session's work is on, and its commits. If it went to `main`,
   say so. Don't move commits around without telling me: from now on, 12b work goes on
   `m12b-parity`.
2. **The plan.** Write `docs/31-m12b-plan.md`, as prompt 31 B0 says: the sessions and each one's
   "done when".
3. **A checklist against prompt 31 B1 and B2.** One row per screen and per rule. Each row has:
   - **Status:** done, partly done or not done.
   - **Where:** the file.
   - **Routes:** the core routes it calls.
   - **Proof:** the test names, the Maestro flow and the screenshot file.
   - **Differences:** where it differs from its design in `docs/design/ios-source/`.
   "Done" needs all of these. Without them it is "partly done".
4. **No invented APIs.** For each screen, list every core route it calls and confirm each exists
   in core's OpenAPI.
   - If a screen shows data no route provides (the "Plex" connector, active downloads, the
     low-disk banner, anything else), remove that part.
   - Then list it as a gap, as B1 asked.
5. **The package manager.** Did you add `pnpm` or a workspace file? If so, say why. Remove it
   unless the README, CI and every earlier command still work with it, and I agree. Until then the
   repo uses `npm` and `npx`, as before.

## Part C: finish the screens

For every screen in the Part B table that isn't done, in prompt 31's order:
- the missing parts of its design (Today: the night-before question, coming up, loading, running
  late);
- Jest tests that cover its states and the role differences;
- a Maestro flow and a screenshot in `docs/design/built/`;
- its line on where it differs from the design.

Add the rule test from prompt 31 B2, against the fake core: a flatmate's phone never shows a
private room, or another person's notes or memory.

If the session runs out, stop at a finished screen and say where.

## The report

Follow `AGENTS.md` section 4 exactly:
- the Part B table near the top;
- `PROGRESS.md` and `QUESTIONS.md` updated;
- "For Claude", the diff text pasted in full into the reply.

File links with line numbers aren't needed. Plain sentences are.
