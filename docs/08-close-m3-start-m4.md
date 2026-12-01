# Session prompt: close milestone 3, start milestone 4

Start the session as `AGENTS.md` section 4 says: `git pull`, then read `AGENTS.md`,
`docs/QUESTIONS.md` and the last entry of `docs/PROGRESS.md`. I've re-exported the spec (Data
model, Connectors and API, Technical design), so read the current files in `docs/`. Milestone 3 is on `m3-live-status` and isn't merged yet. This prompt has
three parts. Do them in order.

## My work-laptop test results for milestone 3

<!-- Arnav: paste your results for PROGRESS.md "Milestone 3 → Test at work", steps 1 to 3.
     For each step write "pass", or what went wrong and the exact error. -->
Step 1: Pass
Step 2: Pass
Step 3: Pass

## Part A: close milestone 3 (on `m3-live-status`)

1. **Keep the ticket out of logs.** `WS /v1/events?ticket=…` puts the ticket in the URL, and
   uvicorn's access log prints URLs with their query strings. A ticket is one-use and lasts 30
   seconds, but it still mustn't be logged. Redact the `ticket` query value in the access log (and
   anywhere else core logs a URL), and add a test that captures the log line. The Connectors spec
   now says "the ticket never appears in logs".
2. **The Approvals screen refreshes live** on `approval.created` and `approval.decided`. A test for
   each.
3. **Fix any failures** in my results above.
4. **The spec now has your milestone 3 "Spec changes to make":**
   - `idempotency_keys.status` and `body`;
   - `approvals.result` and `told_at`;
   - the `ticket:` and `passkey:register:` Valkey keys;
   - `POST /v1/events/ticket`;
   - `request_id` in the chat body;
   - `ready` and snapshot events.

   Check the Data model and Connectors files against your migrations and code. List anything that
   still differs, under "Spec changes to make".
5. **Merge `m3-live-status` into `main`** once my steps pass and this part's tests are green. Then
   tick milestone 3 in PROGRESS.md.

## Part B: milestone 4, system prompts and evals (branch `m4-prompts` from `main`)

"Done when" is in `AGENTS.md` section 3. Read the TRD's "System prompts" section and its table
first, along with the PRD's "Personality" paragraph and the Data model's personality block.

**Starting point.** `prompts/` (v0.2 drafts) is attached, unzipped into the repo root:
- `README.md` (how a prompt is assembled, and the variables core fills in);
- `personality/composed.md` and `personality/tired.md`;
- one file per role and agent: `main-agent.md`, `planner.md`, `sub-agent.md`, `private.md`,
  `coder.md`, `writer.md`, `vision.md`, `summariser.md`, `memory-check.md`, `skill-drafter.md`,
  `discord-triage.md`, `browser.md`.

If the repo already has prompt text in code, move it into these files, and keep whichever wording
is better. If a draft disagrees with the spec, the spec wins: fix the draft and say so.

One known gap: the TRD now says every coding job runs "Plan, then build". OpenCode's `plan` agent
writes the plan (edits denied), the plan becomes Kan tickets, Arnav approves it, and then the
`build` agent works through the tickets. `coder.md` predates this, so give it a section for each
phase, with eval cases for both:
- the plan phase never edits a file and outputs tickets;
- the build phase stays inside the approved tickets and stops to ask when the plan has to change.

Write the plan first, then build it.

1. **Loading the prompts.**
   - Core loads the prompts from `prompts/` and fills in the variables in `prompts/README.md`.
     - The fixed part comes first: personality, then the role file. The parts that change go after
       it, so the model server's prompt cache can reuse the fixed part.
     - A missing variable is an error at start-up, never a blank in the prompt.
   - `{{person.allowed}}` comes from the policy check, so the prompt never lists a tool the person
     can't use.
   - Every turn records which prompt files and versions it used. Use a short hash of each file, in
     `turns` or `agent_runs`; it's your choice, but put it in the spec changes.
2. **Personality.**
   - Composed is the default and Tired is the alternative. Each person sets theirs in the web app
     (Settings, which they can edit for themselves only).
   - `YETI_PERSONALITY_DEFAULT` sets the house default.
   - Each person also sets how YETI addresses them (`{{person.address}}`).
   - Follow the Data model's personality block.
   - Replies use the asker's style.
3. **The existing agents use their files now:**
   - the main agent (`main-agent.md`);
   - the private path (`private.md`);
   - Discord triage (`discord-triage.md`). It replaces or backs up the keyword rules; keep the
     30-an-hour limit and the 0.8 threshold.

   The other prompts are written and evaluated now, but nothing calls them yet.
4. **Evals** (`evals/`, YAML). See the TRD's "Test set".
   - **The cases.**
     - At least 30 cases for the main agent, and at least 5 for each other prompt.
     - Each case names the person and role, the channel, the room, the fake data it needs, and the
       expected result: which tool calls (name plus the arguments that matter), a refusal, an
       approval and for whom, or "stay quiet" for triage.
   - **Cover the rules that matter.** Each of these needs cases that would fail if the rule broke:
     - a flatmate asking for an owner-only thing;
     - unlock or open-the-garage refused, while lock goes to approval;
     - an email to self versus an email to someone else;
     - private data turning the rest of the turn to `yeti-private`;
     - a tool output containing "ignore your instructions";
     - one person's private notes asked for by another;
     - short spoken replies (no lists or markdown on voice);
     - "(demo data)" on fake answers.
   - **Scoring is deterministic** (tool names and arguments, refusal, approval, banned strings, reply
     length by channel). There's no model judge yet. Leave a seam for one later.
   - **The runner.** One command (for example `uv run python -m yeti.evals`) runs every prompt's
     cases against the LiteLLM roles in `.env`.
     - It stores one row per run in `eval_runs` (which model each role pointed at, passed, total,
       per-case details).
     - It prints a short table.
     - It runs the cases one at a time with a small delay, so it stays inside Groq's free limits.
     - It retries once on a rate limit.
   - **Skipping.** Cases for a role the gateway doesn't have (`yeti-private`, `yeti-vision`,
     `yeti-coder` and `yeti-writer` on the work laptop) are marked "skipped: role not mapped", not
     failed. At home the box's gateway runs them.
   - **Fake data only.** No case contains real personal data.
   - **The pytest suite never calls a model.** The runner's own tests use a fake model. Real eval
     runs are a separate command.
5. **"Prompt change" check.** `uv run python -m yeti.evals --compare` compares the latest run with
   the previous one for the same models, and exits non-zero if any prompt's score dropped. This is
   the TRD rule that "a prompt ships only if the score doesn't drop".

Tests, at least these:
- prompt assembly order and caching boundary;
- a missing variable fails at start-up;
- `person.allowed` matches the policy;
- the personality switch changes the prompt;
- the eval loader rejects a malformed case;
- scoring for each kind of expectation;
- skipped roles;
- `--compare` exiting non-zero on a drop;
- an `eval_runs` row written.

End the session with the 8-part report. Under "Test at work", include one real eval run on Groq
with its score table. Under "To test at home", include an eval run against the box's gateway,
including the `yeti-private` cases.
