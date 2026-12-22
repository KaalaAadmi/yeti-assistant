# Session prompt: close the web restyle loose ends, then 12b session 3 (lights and routines)

## Start

1. `git pull` on `m12b-parity`. Record the starting commit.
2. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md`;
   - the last entry of `docs/PROGRESS.md`;
   - `docs/HOME-TESTS.md`;
   - `docs/31-m12b-plan.md`, session 3.

   Arnav has re-exported the spec. The PRD now carries the History rule from Q52. App flows
   marks proposal Edit as P1.

3. **Tailscale is off, and Arnav has confirmed it.** VS Code's port 4000 forward is closed.
   If anything answers on a homelab address or on `localhost:4000` with something other than
   the dev LiteLLM, stop and say so.

Last session was good work: measured claims, a real bug found (CORS with no `PUT`), real-core
screenshots, and an honest "not done" list. Two notes:

- `GRAPH_REPORT.md` doesn't exist. A code-only graphify build writes only `graph.json`. My
  prompt was wrong there.
- Installing gitleaks and pre-commit was fine, but say so before you change Arnav's Mac, not
  after.

## How to work: Superpowers and Ponytail (put this in AGENTS.md, so it holds from now on)

Both plugins are installed. Use them as follows, and write these rules into `AGENTS.md`
section 4 as standing rules.

**Superpowers.** Its skills shape how you work:

- **brainstorming:** only where the spec is silent or contradicts itself. Never re-open what
  the spec, `QUESTIONS.md` or `AGENTS.md` already decides. If Arnav isn't answering in the
  session, a question goes into `QUESTIONS.md` with a recommendation instead of blocking.
- **writing-plans:** write the session's plan into `docs/` before writing code. Keep it short,
  steps you can check.
- **test-driven-development:** for every behaviour change, write a failing test first, then
  make it pass. The mutation checks stay as well.
- **systematic-debugging:** for any failing or flaky test. Find the cause; don't retry until
  it's green.
- **verification-before-completion:** before any "done", "passes" or "fixed" claim, in a
  commit message, `PROGRESS.md` or the report.
- **requesting-code-review:** once per part, on its diff, before the report.
- **Never use:** using-git-worktrees, or finishing-a-development-branch's merge and PR steps.
  The branch rule in `AGENTS.md` wins.

**Ponytail:**

- the smallest diff that meets the step;
- reuse what exists;
- no speculative abstraction.

Validation, error handling, security, privacy and accessibility are never cut. Run Ponytail's
review on the staged diff before each commit, and act on what it finds or say why not.

**The advisor.** This session runs on Sonnet with Opus as the advisor. Consult it at these
points, and say in the report what it changed:

1. after writing the session plan, before any code;
2. before writing the `home.light_set` validation and the routine approval path;
3. when a test fails twice for the same reason;
4. before the final report, on the whole diff.

Don't consult it for routine steps. Every call re-reads the whole conversation.

**Graphify:**

- **Finding code:** use `graphify query "<question>"` or `graphify explain "<name>"` against
  `graphify-out/graph.json`. It covers code only.
- **Report whether it helped.** If it didn't, say so, and Arnav will drop it.

## Part A: the loose ends from the web restyle

1. **Q52: answer A.** Mark it ANSWERED.
   - Core masks another person's `private` turn for every reader but its author, Arnav
     included, in `GET /v1/history` and the conversations routes.
   - What stays: who, when, from where and the outcome. What becomes "Private request": the
     request, the reply and any tool output.
   - Do it in core, in one place that both routes use.
   - Tests:
     - Arnav reading Marco's private turn gets the mask;
     - Marco reading his own gets the text;
     - a non-private turn is unchanged for Arnav;
     - one test calls the masking function alone.
   - Both apps show the mask with the private styling from the design.
2. **Q51: answer A** (Edit comes with the skill proposals in P1, with an
   `OBSIDIAN_VAULT_NAME` setting). Mark it ANSWERED. Nothing to build now.
3. **The phone:**
   - delete Media's "Waiting for approval" branch. Media needs no approval (PRD);
   - check the phone's expired-approval behaviour against the web's ("Expired at", no
     Approve), fix it the same way if needed, and test it;
   - find the cause of the flaky mobile suite (5 failures in 3 suites on the first run), fix
     it, and say what it was.
4. **The design pictures that disagree with the PRD.** Don't redo the pictures. Add a short
   "Where the spec overrides the pictures" list to `docs/design/DESIGN.md`:
   - Media needs no approval, so no flatmate caption;
   - People's guest length is 7 days, not 30. Check the PRD and give the number it states;
   - Settings has the PRD's two styles;
   - Home has no polling note.
5. **`.env` and the skipped SQL tests.** Arnav has checked `DATABASE_URL` in `.env`. Rerun the
   four SQL tests that skipped. If they still skip, say exactly which variable they look for
   and what form it must take, without reading `.env`.

## Part B: 12b session 3, lights and routines

Scope is `docs/31-m12b-plan.md` session 3. The designs:

- `docs/design/web/` (Bedroom light and routines);
- the matching `docs/design/ios-source/*.dc.html` phone screens.

Write the session plan first (writing-plans), with the steps listed below.

The rules that apply:

- **Home Assistant only through `/api/mcp/assist`.** No other HA endpoint.
- **`home.light_set`** covers on and off, brightness, colour and colour temperature.
  - Validate every value in core: ranges, and only the light entities HA exposes.
  - A light in a private room can be set only by the people in that room, through the same
    room-privacy check the Home screen uses. Test it with Marco against Arnav's bedroom.
  - Anything outside lights is refused. `lock.unlock`, garage opening and alarm disarming are
    never reachable, whatever the input. Test that a crafted request for each is refused.
- **Routines** follow App flows. One that touches only your own room is saved with your
  device approval (passkey or Face ID), and that save is the approval. One that touches a
  shared space follows the spec's approval rule.
  - Write down in the plan where the spec says this. If it doesn't, add a question with a
    recommendation.
  - Never let Discord or chat approve.
- **The routines tool server** is built as the plan describes, against the fake HA connector
  only. Nothing runs against the real house in this session.
- **Both apps.** Each screen gets tests, a mutation check, a screenshot (web against real dev
  core; phone in the simulator), a commit, then a push.

If the session runs out, stop at a finished, pushed step and say which.

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:

- the check numbers (core, web, mobile, api-client, tokens, `check-m12b-s1.sh`);
- the Part A results, with test names;
- the Part B table (screen or tool, status, routes, tests, screenshot, differences with
  reasons);
- the security tests by name: private room, the refused lock, garage and alarm actions, and
  routine approval;
- which Superpowers and Ponytail steps you used, and where they changed something;
- whether graphify helped;
- the attribution check output (it must be empty);
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md`,
  pasted in full.
