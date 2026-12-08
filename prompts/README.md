# YETI system prompts (v0.3)

One file per role or agent. Core builds each model call from these files plus live context.
Nothing here grants a permission: tools, data classes and approvals are enforced by core's
policy engine. The prompts only explain the rules so the model works with them, not against them.

## How a prompt is assembled

```
[personality/<style>.md]      only for prompts that talk to a person (main agent, planner's final answer, writer)
[<role>.md]                   the job: main-agent.md, planner.md, ...
[context block]               filled in by core, see variables below
[rolling summary]             older turns of this conversation, summarised
[recent turns]                word for word, up to the role's token budget
```

The personality and role files come first and change rarely, so llama.cpp's prompt cache keeps
them loaded: only the newest turn is processed on each call. Keep anything that changes per
request (time, room, memories) in the context block at the end, never inside the cached part.

**File layout.** Every role file ends with `## Context` (the variables, filled in per request) and
then an optional `## Model notes`. Core splits on `## Context`: the part before it is the cached
rules and may hold no `{{variable}}` (except `{{person.address}}` in the personality files, which
changes only when the person edits it). The model notes are for people; core drops them. A
variable that is missing or empty at render time is an error, never a blank. The code lives in
`core/yeti/prompts.py`, and `default_prompts()` runs the checks at start-up.

**Which file runs where today.** `main-agent.md` (every normal chat turn), `private.md` (a turn
that has moved to `yeti-private`, after `main-agent.md`), `discord-triage.md` and `voice-summary.md`
(a voice reply too long to say aloud, summarised by the role that wrote it). The others are written
and evaluated but nothing calls them yet.

Every turn stores the files it used and the first 8 hex characters of each file's SHA-256 in
`turns.prompt_versions`.

## Personality styles

| Style | File | Default |
| --- | --- | --- |
| Composed (calm, precise, quietly witty butler) | `personality/composed.md` | yes |
| Tired (YETI's original weary deadpan) | `personality/tired.md` | no |

Set per person in the web app (Settings), for themselves only, or for everyone in core's config:
`YETI_PERSONALITY_DEFAULT=composed`. The voice in a shared room uses the style of the person
YETI is answering.

## Variables core fills in

| Variable | Example |
| --- | --- |
| `{{person.name}}` | Arnav |
| `{{person.address}}` | sir (how the person wants to be addressed; their choice in Settings) |
| `{{person.role}}` | owner, partner, flatmate, guest |
| `{{person.allowed}}` | one line per tool group the person may use, from the policy; "nothing" for a guest |
| `{{now}}` | Friday 20 November 2026, 18:42 (Europe/Dublin) |
| `{{channel}}` | voice, app, web, discord, laptop |
| `{{room}}` | Arnav's room / unknown |
| `{{alone}}` | yes / no / unknown (from room presence) |
| `{{mode}}` | normal, conversation ("stay with me"), quiet (girlfriend staying over) |
| `{{memories}}` | the most relevant memory notes for this request |
| `{{skills}}` | name and one-line description of each active skill |
| `{{data_class}}` | public, personal or private: the highest class already in this turn |

## Other prompts' variables

| Prompt | Variables |
| --- | --- |
| `discord-triage` | `author`, `channel_name`, `message`, `recent`, `already_replied` |
| `voice-summary` | `reply` |
| `morning-brief` | `personality` (the person's voice rules), `facts` (fenced data) |
| `coder` | `brief`, `repo`, `repo_mode`, `time_limit`, `budget_eur`, `phase` (plan or build), `tickets` |
| `sub-agent` | `task`, `tools`, `data_class`, `max_steps`, `max_seconds` |
| `planner` | `person.*`, `now`, `channel` |
| `writer` | `person.name`, `request`, `notes` |
| `vision` | `task_type` |
| `summariser` | `person.name`, `conversation`, `memories` |
| `memory-check` | `changed_note.path`, `changed_note.content`, `related_notes` |
| `skill-drafter` | `observation`, `examples`, `tool_catalogue` |
| `browser` | `task`, `max_steps`, `max_seconds` |

## Testing

Every prompt change runs the test set in `evals/` against the current model for that role and,
for the local roles, against the AI box models too. A prompt ships only if the score doesn't drop.
`cd core && uv run python -m yeti.evals` runs it; add `--compare` to check against the last run.
Model-specific notes live at the bottom of each file under "Model notes".
