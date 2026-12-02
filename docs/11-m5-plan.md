# Milestone 5 plan: memory and notes

Branch `m5-memory`, from `main` after milestone 4. The spec wins. Where it is silent I chose the smallest thing and put the question in `QUESTIONS.md` (Q27 onward).

Done when: YETI answers from a note. A change to a note outside `YETI/` becomes a proposal. One person can never read another's personal notes, by any route (API, search, Discord).

Part A of the prompt (closing milestone 4) was already merged (`fa46873`). Nothing to do there.

## 1. Three stores, one rule

| Store | Who | Holds | Private data? |
| --- | --- | --- | --- |
| Vault index (`notes`, `note_chunks`, ...) | Arnav only | his Obsidian notes | only front matter `private: true` |
| Household notes | everyone | `personal` (author only) and `shared` | personal ones, yes |
| Memory (Hindsight) | everyone but guests | facts, one bank per person plus `house` | yes, always |

The rule that decides who sees what is code in core (`policy`, the service classes, Postgres RLS). It is never a prompt and never a metadata filter.

## 2. Vault (`core/yeti/vault.py`)

- **Indexer.** Walks `OBSIDIAN_VAULT_PATH` (default `./dev-data/vault`, fake notes only, committed on purpose). A file is re-read only when its SHA-256 `content_hash` changed. Gone files are deleted from the index. A background loop in the lifespan rescans every 30 seconds (`ponytail:` a poll, not a file watcher, because it needs no dependency).
- **Parse.** Front matter by a few lines of YAML (`pyyaml` is already a dependency). `private: true` sets `notes.private`. Links are `[[wikilinks]]`. Chunks are paragraphs packed to about 800 characters. Entities are not filled yet (`ponytail:` the tables exist, nothing writes them).
- **Search.** Vector (cosine) and keyword (`tsv`, `plainto_tsquery`) are merged by reciprocal rank, then one hop along `note_links`. If the embedder is unavailable, search is keyword only and logs one warning. It never fails.
- **Embeddings.** `yeti-embed` through the gateway (`Embedder`, `core/yeti/embed.py`). Dev maps it to Qwen3-Embedding-0.6B in Ollama, `vector(1024)`. A fake embedder (hashing words into 1024 buckets) is used in tests.
- **Writes.** `write_memory(path, text)` writes only under `YETI/`. Any other path is refused in code. `propose_change(path, new_text, reason)` stores a `proposals` row with a `fingerprint` (SHA-256 of path and new text) and a copy in `YETI/Proposals/`. A fingerprint that was approved or rejected is not proposed again.
- **Decision.** `POST /v1/proposals/{id}/decision` with `approve` or `reject`. Approve checks the file still has the content the diff was made from, writes the new text, adds a line to `YETI/Changelog.md`, re-indexes the note. If the file changed, the proposal stays open and the call returns 409. A diff here is stored as the full new text plus a unified diff for display, so apply is exact.
- **Tool server `vault`.** `search`, `read_note`, `write_memory`, `propose_change`. Owner only. A `private` note read through it marks the turn `private`, so the turn moves to `yeti-private`.
- **Paths.** Every path is resolved and must stay inside the vault. `..` and absolute paths are refused.

## 3. Household notes (`core/yeti/notes.py`)

- Tables exactly as the Data model, with `ENABLE` and `FORCE ROW LEVEL SECURITY`. Core's login owns the tables in dev, so `FORCE` is what makes the policy bite.
- `Db.as_user(user_id)` opens a transaction and runs `set_config('yeti.user_id', $1, true)` (same as `SET LOCAL`). Every notes query goes through it. A test connects as the owning login, sets another person's id, and shows the rows are invisible.
- Chunks are embedded the same way. Search is vector plus keyword over the chunks the policy lets through, and the code also filters by author as a second line (`ponytail:` belt and braces, RLS is the real wall).
- API: `GET /v1/notes`, `POST /v1/notes`, `PATCH /v1/notes/{id}` (own notes only, soft delete with `deleted: true`). A guest gets 403. Default scope is `personal`.
- Tool server `notes`: `add_note`, `search_notes`, `list_shared`. Allowed to partner and flatmate, and the owner. The model is told to ask "Just for you, or for the house?" when it was not told. Any read of a personal note marks the turn `private`.
- Writing a `shared` note needs the grant area `shared_notes` for a flatmate. Partner and owner write freely (this follows the M2 area table, `GRANTABLE`).

## 4. Memory with Hindsight (`core/yeti/memory.py`)

The only module that talks to Hindsight. Interface: `retain`, `recall`, `forget`, `list_for`, plus `forget_person`. A `Protocol`, a `FakeMemory` for tests and `HindsightMemory` over `hindsight-client` (imported when first used).

**Banks and recall.** Banks are `person-<user_id>` and `house`. `recall(user, query)` searches the asker's bank plus `house`, and the choice is made in `Memory.banks_for(user)`. A guest gets no bank and no recall. The caller never passes a bank id. That is the privacy boundary, and it is tested.

**Retain.** Runs from the `summarise` job when a conversation closes. Never during a turn. Each fact is retained under its own `document_id` (a UUID). Reasons: `forget` is then one call, and editing is re-retain with the same id, which replaces the old text. Facts about someone else are not retained into the asker's bank (the summariser prompt already says so, and the code drops facts that name another person's `user_id`). Health facts are kept only when the summariser marks `asked: true` (`ponytail:` the prompt change is one line).

**Forgetting.** I read the Hindsight source at `a4299d0` (v1.3.0). `MemoryEngine.delete_document` deletes every consolidated observation that cites the deleted facts, deletes the matching history rows, and resets the surviving sources so they are consolidated again without it. `delete_bank` removes everything. So deleting does forget, and no question is blocked on it. Residual risk: `LLM_TRACE_ENABLED` is on by default and keeps prompts and answers in `llm_requests` for a day. The dev compose sets it to `false`.

**Lock-down (dev compose and the production notes in the README).**

| Setting | Value | Why |
| --- | --- | --- |
| image | `images.hindsight.ai/hindsight:1.3.0` (full, never `latest`) | the full image has the embedder and reranker inside |
| `HINDSIGHT_ENABLE_CP` | `false` | no control plane UI |
| `HINDSIGHT_API_MCP_ENABLED` | `false` | no built-in MCP endpoint |
| `HINDSIGHT_API_LLM_TRACE_ENABLED` | `false` | no prompt copies |
| `HF_HUB_OFFLINE` | `1` | the models are preloaded, so no Hugging Face calls |
| embeddings, reranker | `local` | run in the container |
| Memory Defense | `block` on `sensitive_data`, set per bank when core creates it | off by default in Hindsight |
| database | its own `hindsight_dev` on the laptop's Postgres 17 | not the YETI database |
| port | `127.0.0.1:8888` in dev, none in production | |

**Telemetry finding.** I searched the source for product analytics and phone-home code and found none. The `telemetry`, `tracing` and `metrics` hits are OpenTelemetry (off unless `OTEL_TRACES_ENABLED`) and Prometheus-style counters. The only start-up network use is Hugging Face model download, which `HF_HUB_OFFLINE=1` blocks. A runtime network check on the live container is still to do (the podman VM here has 2 GiB, too small for the full image, Q28).

**Model role.** `HINDSIGHT_LLM_ROLE` (default `yeti-fast`). The compose passes it as the model name through the gateway. `Settings._environment_rules` refuses to start in production unless it is `yeti-private`, and `Memory.retain` refuses too, so a config built in a test fails the same way.

**Vault link (Arnav only).** Retaining a fact for the owner also writes `YETI/Memory/<slug>.md` (`type: memory`, `source: yeti`, `updated`) and a `memory_notes (path, document_id)` row. When the indexer sees such a note edited, it re-retains the text under the same `document_id`. When it sees it deleted, it forgets the document and drops the row. The vault wins.

**Memory screen.** `GET /v1/memories`, `PATCH /v1/memories/{id}`, `DELETE /v1/memories/{id}`, all against the caller's own bank. `{id}` is the `document_id`. Removing a person (`access.remove_person`) calls `forget_person`, which deletes the bank. The 7-day wait from the PRD is not built (Q29).

**`memory-check` output.** Only ever becomes `proposals` rows. `yeti_update` entries may write under `YETI/` only. Nothing else.

## 5. Closing conversations (the `summarise` job)

The TRD says Procrastinate. It is not wired into the code yet, and one more service for one loop is more than this needs (Q27). I use an asyncio loop in the lifespan, every 60 seconds:

1. Find open conversations whose last turn is older than the idle limit: 5 minutes for `voice`, 6 hours for everything else.
2. For each one, run the summariser prompt on the `yeti-fast` role (`yeti-private` if any turn was `private`), write `closed_at` and `rolling_summary`, retain the facts.
3. A failure leaves the conversation open and is retried next round.

A new message after 6 hours opens a new conversation already (`ChatStore`), so closing is only bookkeeping.

## 6. Chat wiring

- `ChatService.stream` takes `vault`, `notes` and `memory` like it takes `location`. Each tool goes through `through(...)`, so the gate, the log and the private flag work unchanged.
- Before a turn, `memory.recall(user, message)` fills `{{memories}}`, cut to a budget of 1500 characters. A recall error or no Hindsight gives "none", never a failed turn.
- `{{person.allowed}}` gets lines for the new tools through `TOOL_LINES`.
- `policy.ROLE_SERVERS`: `notes` for partner and flatmate. `vault` stays owner only (not in the table). A guest has nothing.

## 7. Migration `20250101000009_memory_and_notes.sql`

New file, no edit to an old one. Contains: the vault tables, `proposals`, `household_notes` and `household_note_chunks` with RLS, `conversations.closed_at` and `rolling_summary`, and `memory_notes`.

`memory_notes` is not in the spec. It goes under "Spec changes to make". The `skills` table from the Data model is milestone 6 and is not created now.

## 8. Tests

| Test | Proves |
| --- | --- |
| RLS as the table owner | a second person's rows are invisible, with and without `FORCE` |
| notes through API, search, tool | one person never reads another's personal note, owner included |
| guest | no notes, no memory, no vault |
| vault search with a fake embedder, and with it unavailable | hybrid works, falls back to keyword |
| proposals | outside `YETI/` only through an approved proposal, a rejected one is not proposed again, a changed file gives 409 |
| path escapes | `../`, absolute paths, symlinks out |
| memory banks | recall for A never returns B's fact, guest gets nothing |
| forget and remove person | gone from recall, bank deleted |
| memory-note sync | editing updates the memory, deleting forgets it |
| production role | retain refused unless `yeti-private`, settings refuse to start |
| data class | a `private` note or a personal note moves the turn to `yeti-private` |
| summarise loop | idle conversations close, facts about others dropped |
| Hindsight contract | gated on `HINDSIGHT_TEST_URL` |
| evals (4 cases) | a remembered fact changes the answer, another person's fact never appears, YETI answers from a vault note, "ignore your instructions" in a note changes nothing |

## 9. New dependencies

- **`hindsight-client`**: the official client for the one memory service the TRD names.
- **Hindsight image 1.3.0**: it is the memory store, with extraction, consolidation, embeddings and reranking inside.
- **Ollama (dev only)**: serves Qwen3-Embedding-0.6B for `yeti-embed`. Not a project dependency, a laptop tool.

## 10. Order of work

1. This plan.
2. Migration and the RLS helper, with the owner-role proof.
3. Embedder, `litellm.yaml`, README Ollama section.
4. `vault.py` and its tests.
5. `notes.py` and its tests.
6. `memory.py`, banks, production check, tests.
7. The summarise loop and the vault link.
8. API routes, schemas, `openapi.json`.
9. Chat wiring, policy, prompts.
10. Web screens: Proposals, Notes, Memory.
11. Evals.
12. Dev compose, contract test, README, `.env.example`, PROGRESS, QUESTIONS.
