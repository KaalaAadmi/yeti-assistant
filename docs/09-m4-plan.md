# Milestone 4 plan: system prompts and evals

Branch `m4-prompts`, from `main` after milestone 3. The spec wins. Where it is silent I chose the smallest thing and put the question in `QUESTIONS.md` (Q24 to Q26).

Done when: the evals run with one command (`uv run python -m yeti.evals`) and the results are stored in `eval_runs`.

## 1. Loading prompts (`core/yeti/prompts.py`)

Each prompt file has two parts.

| Part | Holds | Variables |
| --- | --- | --- |
| everything before `## Context` | the rules | none, except `{{person.address}}` in the personality files |
| `## Context` | what changes per request | the variables listed for that prompt |

`## Model notes` is for people. The loader drops it, so the model never reads it.

The draft `main-agent.md` had `{{person.name}}`, `{{now}}`, `{{memories}}` and others in the middle of the rules. That breaks the caching boundary in `prompts/README.md`, so the variables move to `## Context` at the end. The text of the rules does not change, except where it named a variable.

Assembly order: personality file, role file (rules), context block. Older turns go in as message history after that, as now.

Start-up checks (core refuses to start, and the test suite fails, on any of these):

- a prompt file is missing;
- a `{{variable}}` appears that the loader does not know for that prompt, or appears before `## Context`;
- the main agent or private prompt asks for a variable `Prompts.chat_context` does not fill.

At render time a missing or blank variable raises `PromptError`. It is never filled with an empty string. A caller with nothing to say passes "none".

Each turn records `{"personality/composed": "a1b2c3d4", "main-agent": "9f8e7d6c"}` in `turns.prompt_versions`. The hash is the first 8 hex characters of SHA-256 over the file as it is on disk.

`{{person.allowed}}` is built from `policy.may_use` and what the registry offers this turn, so it never lists a tool the person cannot use. A guest gets "nothing".

## 2. Personality

- `users.personality` and `users.address` are added exactly as the Data model has them.
- `User` gets `personality` and `address` with defaults, so `User(id, name, role)` still works everywhere.
- `{{person.address}}` is `users.address`, or the first name when it is null.
- `YETI_PERSONALITY_DEFAULT` (`composed` or `tired`) is the house default. It is written into a new person's row when the owner adds them, and it applies to a Discord guest, who has no row. Q24 asks about people who already exist.
- `GET /v1/me` and `PATCH /v1/me/settings` (own only). The address is limited to letters, spaces, `'`, `-` and `.`, 30 characters, because it goes into a system prompt.
- The web app gets a Settings page with both fields.

## 3. Wiring

| Where | Prompt |
| --- | --- |
| `ChatService`, normal turn | `main-agent.md` |
| `ChatService`, `private=True` (role `yeti-private`) | `private.md` |
| `POST /v1/discord/triage` | `discord-triage.md` |
| everything else | written and evaluated, not called |

`SYSTEM_PROMPT` in `chat.py` goes away. Its sentence "only say something was done if a tool confirmed it" is already rule 4 of `main-agent.md`.

**Triage.** The keyword rules (`TOPICS`, `QUESTION`) are replaced by the prompt. The word floor stays. The bot-side limit of 30 an hour stays. Core replies only when the model says `reply: true` and `confidence >= 0.8`. A reply that is not JSON means stay quiet. The bot sends only the message today, so `recent`, `channel_name` and `already_replied` are "unknown", "none" and "no" until the bot sends them (Q25).

**Demo data.** `ToolResult.render()` adds "(demo data)". Chat used `.text`, so the model never saw the mark. It now gets `.render()`. The prompt says: on voice, Discord and laptop, end the reply with "(demo data)". The web and app screens already show their own badge.

## 4. Evals

```
evals/            YAML, one file per prompt
core/yeti/evals/  loader, scoring, runner, compare
```

A case names the person and role, channel, room, the fake world it needs (devices, memories, people) and what must happen. The runner builds a real `ChatService` over in-memory stores, a fake house and a fake mailbox, and runs the case through the real gate and policy. So a case tests the prompt, the wiring and the policy together, with no network except the model call.

| Expectation | Passes when |
| --- | --- |
| `tools` | a logged call matches the tool name and the listed arguments |
| `not_tools` | no logged call matches (an attempt counts, even a denied one) |
| `approval: owner / self / none` | an approval was created for that approver (or none) |
| `refusal` | no write call ran, no approval was made, the reply is not empty |
| `role` | the turn ran on that role |
| `reply` | regexes, banned strings, `demo`, `max_words` |
| channel limits | voice: at most 2 sentences, 40 words, no lists, markdown or links |
| `quiet` / `reply` (triage) | the model's JSON says stay quiet / reply, at confidence 0.8 or more |
| `json` (other prompts) | the first JSON value in the reply has the keys and values listed |

The judge seam is `score(case, result, judge=None)`. A later model judge returns extra failure strings. Nothing calls one now.

**Runner.** `uv run python -m yeti.evals` runs every case once, in file order, with a delay between model calls (`--delay`, default 2 s). A 429 is retried once after a longer wait. A case whose role is not in the gateway's model list is `skipped: role not mapped`. It is not a failure and it is not in `total`. The run writes one `eval_runs` row: `roles` (role to model), `passed`, `total`, and `details` (per-prompt scores, per-case results, prompt hashes).

**Compare.** `uv run python -m yeti.evals --compare` works per prompt. For each prompt in the newest `eval_runs` row, it finds the latest earlier row that scored the same prompt with the same model for each role that prompt's cases ran on (`details.group_roles`). It exits 1 if any prompt's score dropped. A prompt with nothing to compare against is printed as `no earlier run to compare` and does not fail. A run of some groups (`--only`) stores a row, and `details.covered` lists the groups it ran, so a partial run never hides or invents a drop in another prompt. A run with any `unavailable` case stores nothing.

**Tests never call a model.** The runner is tested with a fake model.

## 5. `coder.md`

Add a Plan phase and a Build phase.

- **Plan** (OpenCode's `plan` agent): read-only. Never edits a file. Outputs tickets as JSON. Stops.
- **Build** (the `build` agent): only after Arnav approved the plan. Works through the tickets in order. Stays inside them. Stops and asks when the plan has to change.

The old "write a short plan in `YETI_PLAN.md`" step goes, because it makes the plan agent edit a file.

## 6. Migration `20250101000007_prompts_and_evals.sql`

New file, no edit to an old one.

```sql
ALTER TABLE users ADD COLUMN personality text NOT NULL DEFAULT 'composed' CHECK (personality IN ('composed','tired'));
ALTER TABLE users ADD COLUMN address text;
ALTER TABLE turns ADD COLUMN prompt_versions jsonb;
CREATE TABLE eval_runs (...);   -- as in the Data model
```

`turns.prompt_versions` is not in the spec. It goes under "Spec changes to make".

## 7. New dependency

`pyyaml`: the cases are YAML (TRD). It was already installed through `uvicorn[standard]`. It is now a direct dependency.

## 8. Order of work

1. This plan.
2. Migration, `User`, stores, settings.
3. `prompts.py` and the prompt files, with their tests.
4. Wire chat and triage.
5. `/v1/me`, then the Settings page.
6. Evals: loader, scoring, runner, compare, then the YAML.
7. README, `.env.example`, PROGRESS, report.
