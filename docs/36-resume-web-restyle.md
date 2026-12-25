# Session prompt: resume 12b session 2 (the web restyle) on the new machine

## Context

This is the first session on Arnav's personal Mac, in Claude Code. The previous agent ran
out of budget partway through `docs/34-finish-s1-start-web.md` Part B. Its own summary,
unverified, is in `docs/handoff-34.md`. Two commits came after it:
- `77ff780`, the Media restyle;
- `e2e2fab`, "wip: before budget exhaustion", whose contents nobody has checked.

## Rules for this machine and this tool

- **This Mac can reach the homelab over Tailscale.** Never call a homelab host, read `.env` or
  any credential, or run `tailscale` or `ssh`. Development runs only against the dev stack on
  localhost. The end-to-end run with real services and local models is Arnav's, in
  `docs/HOME-TESTS.md`, once the apps are complete.
- **Stay on `m12b-parity`.** No git worktrees, no new branches, no PRs, even if a skill (for
  example Superpowers' worktree or finishing-a-branch skills) suggests one. Commit small, then
  push as a separate command.
- **Commits carry no AI attribution:** no `Co-Authored-By`, no `Claude-Session`, no
  "Generated with" line. Arnav is the only author.
- **Never `git add .` or `git add -A`.** Add files by name.
- **Don't create a `CLAUDE.md`.** Claude Code reads `AGENTS.md` only while no `CLAUDE.md`
  exists.
- **Use the code graph to find code.** `graphify-out/GRAPH_REPORT.md` exists. Use
  `graphify query "<question>"` and `graphify explain "<name>"` before searching the tree by
  hand. It covers code only, so read `docs/` directly.
- **Write short, declarative sentences.** Mark every claim as measured, inferred or a guess.
  Name the principle behind each design decision.

## Start

1. `git pull`. Record the starting commit.
2. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md`;
   - the last entry of `docs/PROGRESS.md`;
   - `docs/HOME-TESTS.md`;
   - `docs/31-m12b-plan.md`;
   - `docs/34-finish-s1-start-web.md`;
   - `docs/handoff-34.md`.
3. `git show --stat e2e2fab`, then its diff. Say what it holds. If it contains anything secret,
   stop and tell Arnav before going on.

## Part A: set up, then prove where things stand

1. **Set up the dev stack on this Mac** from the repo's dev setup notes: Postgres on 5433 with
   pgvector, Valkey, dbmate migrations, the local LiteLLM on Groq, the pnpm install and uv
   sync. Write every difference from the IBM laptop into the setup notes. Don't read or edit
   `.env`. If a value is missing, name the variable and Arnav fills it in.
2. **Run every check,** and paste the numbers:
   - core: `uv run pytest` and `uv run ruff check .`;
   - web: `npx tsc --noEmit`, `npx vitest run` and the raw-values lint;
   - mobile: `npx tsc --noEmit` and `npx jest`;
   - `packages/api-client` and `packages/design-tokens` (`node build.mjs --check`);
   - `bash docs/check-m12b-s1.sh`.

   Something that fails only because of this machine is a setup fix. Something that fails for
   real is a finding.
3. **Media and the WIP commit.**
   - Check that Media's tests have a mutation check, that its screenshot is committed, and
     that it has no raw fetch and no casts.
   - Finish whatever `e2e2fab` left half done.
4. **Write the `PROGRESS.md` entry for prompt 34,** from `handoff-34.md` and what you measured.
   Part A of prompt 34 was never shown with proof, so say what you verified and what you
   didn't. Then delete `docs/handoff-34.md`.
5. **Update `AGENTS.md`:**
   - replace the old "work laptop, fakes only" wording with the machine rules above
     (homelab reachable, never called, Tailscale off during agent sessions, the dev `.env`
     holds dev values only);
   - add the no-attribution rule and the stay-on-the-branch rule;
   - say that Claude Code reads `AGENTS.md` directly, and that a `CLAUDE.md` must start with
     `@AGENTS.md` if one is ever added.

## Part B: fixes Arnav's screenshots show (current build, 21 Dec)

- **People:** "Something went wrong on the server", and an empty table.
- **Settings → Location:** the same error.

  For both, decide whether the fake core is missing a route or it's a real bug. If it's the
  fake, the screenshot rule below covers it.
- **The nav active state is inconsistent:** a pink fill, a faint fill, or a pink outline ring
  (a focus ring left by the mouse click). Use `:focus-visible` for the ring, and one active
  style from the design.
- **Greetings use the full name.** Use the first name, or the design's form. If the "Call me"
  setting is meant to apply, check the spec and say which.
- **Media:**
  - "(demo data)" sits inside the title. Make it a small chip next to it.
  - The status chip shows the raw `pending`. Map core's statuses to the design's words. A
    status with no core signal stays a listed difference.
- **Home:**
  - the scene row says "Scening". A scene shows only Activate;
  - "Polled every 5 s" is a developer detail. Use the design's subtitle;
  - the private chip wraps into two lines.
- **Approvals:**
  - an expired approval ("Expires 17:38:35" at 20:35) still offers Approve. Show it as
    expired, with no Approve, and test it;
  - the category chip is the raw `house`. Use readable words.
- **Notes:** the new-note pane is broken, with the label beside a small textarea. Make it the
  editor pane from the design. The behaviour stays the same.
- **History:**
  - dates are US format. Use en-IE;
  - "via phone, ok" is raw. Show it as the design does.
- **Settings:**
  - raw keys ("reminder:", "morning:", "bedtime");
  - "ANDROID";
  - browser-blue checkboxes. Use `accent-color` from the tokens.
- **Proposals:** the title is smaller than other pages'. The visible button labels repeat the
  file path. Keep the accessible name with `aria-label`, and make the visible label
  "Approve" or "Reject".

## Part C: finish the restyle

Go one screen at a time, as in prompt 34 Part B step 4. After each screen: tests, a mutation
check, the screenshot, a commit, then a push.

The screens left, in order:
1. Home (finish);
2. People;
3. Connectors (states as chips, using the documented state strings);
4. History;
5. Proposals (check its approve flow against Spec → App flows → "Skill and memory
   proposals", and report any mismatch; don't change behaviour silently);
6. Settings, with Calendars, Location and Mornings;
7. Toasts. Keep `aria-label="Reminders and notices"`.

Remove the remaining casts as you reach each file:
- `People.tsx`, `devs.data as Device[]`;
- `Settings.tsx`, the two casts;
- `w.days as Day[]` in `weekOf`, if a type guard can replace it.

**The screenshot rule.** Web screenshots so far ran against `apps/mobile/e2e/fake_core.py`, a
phone simulator aid that is turning into a second core. From now on, take web screenshots
against the **real dev core**, seeded with dev data. Add a seed script if there isn't one:
fake people (Arnav, a partner, Marco, Jess), rooms, lists, notes, memories and an approval.
Then retake the earlier web screenshots the same way.

Keep the fake core for Maestro only. Don't add routes to it for the web.

If the session runs out, stop at a finished, pushed screen and say which.

## The report

Follow `AGENTS.md` section 4, and put all of this **in your final reply**:
- the Part A numbers and the `check-m12b-s1.sh` output;
- what `e2e2fab` held;
- the Part B table: screen, status, routes, tests, screenshot, differences (each with its
  reason);
- each fix from Part B, and the test that proves it;
- the output of `git log origin/main..HEAD --format=%b | grep -iE 'co-authored|claude-session'`,
  which must be empty;
- "For Claude": `git diff 88bf4ab..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md`,
  pasted in full.
