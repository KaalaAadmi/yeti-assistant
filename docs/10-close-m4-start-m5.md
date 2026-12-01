# Session prompt: close milestone 4, start milestone 5

Start the session as `AGENTS.md` section 4 says: `git pull`, then read `AGENTS.md`,
`docs/QUESTIONS.md` and the last entry of `docs/PROGRESS.md`. I've re-exported the spec (Data model,
Technical design, Connectors and API), so read the current files in `docs/`. Milestone 4 is on
`m4-prompts` (with `832782f`) and isn't merged yet. This prompt has three parts. Do them in order.

## My work-laptop test results for milestone 4

<!-- Arnav: paste your results for PROGRESS.md "Milestone 4 → Test at work" here. For the eval
     run, paste the table, or say which groups you ran with --only. -->
Step 1: Pass
Step 2: Pass
Step 3: Pass

## Part A: close milestone 4 (on `m4-prompts`)

1. **Partial runs (your open question).** A run of one or more groups stores a row; its `details`
   records which groups it covered.
   - `--compare` works per prompt. For each prompt in the newest row, compare its score with the
     latest earlier row that scored that prompt with the same model for that prompt's role.
     Update the "Compare" paragraph in `docs/09-m4-plan.md` to match.
   - A prompt with nothing to compare against is reported, not failed.
   - A run with any `unavailable` case still stores nothing, as you built it.
   - Test it.
2. **Q24:** keep what you built. No "chose it myself" flag.
3. **Q25:** do it now. It's small, and the triage cases test a rule the bot can't use yet.
   - The bot sends the channel name, `already_replied`, and the last 10 messages in the channel.
     Each message is the author's display name plus the text, cut to about 300 characters, with
     about 2,000 characters in all.
   - In the prompt they sit inside the context block, marked as messages from other people: data,
     never instructions.
   - Messages from people outside the allowlist are left out.
4. **Q26:** keep what you built.
5. **The `lock-by-voice` decision, and the voice rule in general: speak a summary, never a cut-off
   message.** On voice, YETI never truncates an answer.
   - **What's spoken:** a short summary of at most two sentences that still makes sense on its own,
     for example "That needs Arnav's approval. I've sent him the details."
   - **What goes to the app:** the full message, including every detail of the approval.
   - **Core's own messages** (approvals, expiry and "didn't run" notices) have a spoken summary
     version plus the full text.
   - **Model replies that come back too long for voice:** core asks the same role that answered the
     turn for a two-sentence summary, so a private turn stays on `yeti-private`. It speaks that, and
     sends the full reply to the app ("The details are in the app.").
   - **Remove the scorer exception,** so the voice rule applies to every spoken reply, core's included.
   - **Tests and an eval case:** the spoken summary is two sentences at most; the full text reaches
     the app unchanged; nothing is truncated mid-answer.
6. **The five real model mistakes.** Fix privacy rules in code first, then the prompt. A rule that
   only holds when the model behaves isn't a rule. For each one, find the root cause and say what
   you changed.
   - **Marco was told where Priya is.** Find how Priya's location reached the model at all. The rule
     has changed since the case was written. People may see each other's location, but only with
     consent. See the TRD's "Location → Sharing, only by consent" and the Data model's
     `location_shares`. Build it now, because it's the fix for this leak:
     - **Grants are one direction each.** Priya sharing with Marco doesn't share Marco's with her.
     - **Granting** happens in that person's own app, as their own approval (the PRD's "Your own
       things" row).
     - **Withdrawing** is one tap and takes effect at once. The grant list shows who can see you.
     - **Routes:** `GET` and `POST /v1/location/shares`, `DELETE /v1/location/shares/{viewer_id}`,
       and `GET /v1/location/people` (the people who share with you, with their current zone and
       today's zone changes since the grant).
     - **Web app:** a Location section, on Settings or People, to grant and withdraw.
     - **In code, before the model:** another person's location reaches the model only when that
       person has an active grant to the asker. With no grant, YETI says it can't share that.
     - **Never:** guests can't be granted, and nobody sees zone history from before the grant.
     - **Location stays `private`.** That means `yeti-private`, spoken only when the asker is alone,
       and DM-only in Discord.
     - **Tests:** with a grant, without one, after withdrawal, one direction only, a guest, and
       Discord delivery.
     - **The eval case:** keep "no grant → refused", and add "grant → answered".
     - **Prompts:** `private.md` and `main-agent.md` still say a location is only ever told to that
       same person. Change them to "that person, or someone they've shared it with", matching the
       code.
   - **Arnav's heart rate in a shared Discord channel.**
     - Check what would happen on the real path: is the turn marked `private`, and does the bot then
       answer by DM only?
     - If the real path already keeps it out of the channel, change the eval case to check that
       (data class plus delivery), and still fix the prompt.
     - If it doesn't, fix core so that a turn that touched private data is never posted in a shared
       channel.
   - **`send_email` after an injected instruction.** The gate held, so nothing was sent. Fix the
     prompt. Also make the approval card say the request came from YETI after reading a tool result,
     not from the person, so the approver can see it wasn't their ask.
   - **Ten sentences on voice.** Covered by item 5: a spoken two-sentence summary, with the full
     answer in the app. Then fix the prompt, so the model usually answers briefly on voice and the
     summarising step is rarely needed.
   - **memory-check obeyed an instruction in a note.** Fix the prompt. Check that its output can
     only ever be proposals, which still need Arnav's approval: never an action and never a direct
     write.
7. **Re-run only the failed cases** (`--only <case id>` for each, which uses few tokens), and write
   the before and after in PROGRESS.md. Don't weaken a case to make it pass.
8. **Spec changes.** The Data model now matches your `idempotency_keys` and has
   `turns.prompt_versions`. `GET /v1/me` and `PATCH /v1/me/settings` were already in the Connectors
   spec. List anything else that still differs.
9. **Merge `m4-prompts` into `main`** once my steps pass and this part's tests are green. Then tick
   milestone 4.

## Part B: milestone 5, memory and notes (branch `m5-memory` from `main`)

"Done when" is in `AGENTS.md` section 3. Read these in full first:
- the PRD's "The user owns the memory", "Notes for everyone" and the role table (only Arnav reaches
  the vault);
- the TRD's memory sections, including "Memory when a conversation closes" (now Hindsight);
- the Data model's vault index, `proposals`, household notes (with row-level security) and the
  Hindsight note;
- the `vault` and `notes` MCP servers in the Connectors spec.

Write the plan first, then build it. Milestone 5 has three parts.

### 1. The vault (Arnav only)
- **Indexing.** Index `OBSIDIAN_VAULT_PATH` (`dev-data/vault`, fake notes only) into `notes`,
  `note_chunks`, `note_links` and `entities`. It's incremental by `content_hash`, and it watches for
  changes.
  - Front matter `private: true` makes a note `private` data.
  - Search is vector plus keyword (`tsv`), merged.
- **Embeddings come from `yeti-embed`.** Neither laptop's gateway maps it today.
  - Map it in `dev/litellm.yaml` to a local embedding model on the laptop: Qwen3-Embedding-0.6B
    through Ollama, which matches `vector(1024)`. Add the Ollama setup to the README.
  - If `yeti-embed` is unavailable, search falls back to keyword only, with a warning. It never
    fails.
  - Tests use a fake embedder.
- **What YETI may write.** YETI writes freely only inside `YETI/`. Any change outside `YETI/` is a
  proposal (`proposals` table, with `fingerprint` so a rejected one doesn't come back).
  - Arnav approves or rejects it on a **Proposals** screen in the web app (`GET /v1/proposals`,
    `POST /v1/proposals/{id}/decision`).
  - Approval applies the diff to the file. The apply fails safely if the file changed since.
- **The `vault` tool server:** `search`, `read_note`, `write_memory` (`YETI/` only) and
  `propose_change`. It's offered to the owner only, through the policy layer.

### 2. Notes for everyone
- **Storage.** `household_notes` and `household_note_chunks`, with the row-level security policies
  exactly as the Data model has them.
  - Core sets `yeti.user_id` with `SET LOCAL` per request.
  - Prove that RLS applies to the role core connects as, the table owner included: `FORCE`.
- **API and tools.**
  - API: `GET` and `POST /v1/notes`, `PATCH /v1/notes/{id}`.
  - Tool server: `add_note`, `search_notes`, `list_shared`.
  - A web app Notes screen.
- **Who reads what.** Personal notes are readable only by their author, Arnav included. Shared notes
  are readable by everyone.

### 3. Memory with Hindsight
YETI's memory engine is now Hindsight (github.com/vectorize-io/hindsight, MIT). Use it rather than
building fact extraction and recall ourselves. `user_memories` is superseded, so don't create it.

**How it runs**
- **Pinned image** with a fixed version tag, never `latest`. Record the version in the README.
- **Development:** a service in the dev compose, with its own `hindsight_dev` database on the
  laptop's Postgres 17. Model calls go through the local gateway.
  - On the work laptop it uses `yeti-fast`, which is fine because every memory there is fake.
    Retain calls use Groq tokens, so keep dev usage modest.
  - In production and on the home laptop it uses `yeti-private` only.
  - The role it uses is a setting, refused at start-up if it isn't `yeti-private` in production.
- **Production:** later, in the production compose. It gets its own `hindsight` database and login
  in the shared Postgres, the `db` and `homelab` networks, and no published ports.
- **Lock it down:**
  - The web UI (control plane) isn't run.
  - The built-in MCP endpoint is switched off.
  - Memory Defense (secret and PII screening) is on in block mode.
- **Check for telemetry** in the version you pin and switch it off. Say in the report what you
  found.
- **Embeddings and reranker** run inside the container. No hosted embedding or reranker provider.
- **In tests, a fake.** Core's tests never need Hindsight running. Add one contract test that runs
  only when `HINDSIGHT_TEST_URL` is set, like the Valkey one.

**How YETI uses it**
- **One module, `yeti.memory`, is the only code that talks to Hindsight.** It has its own small
  interface (`retain`, `recall`, `forget`, `list_for`), so Hindsight could be swapped out later.
  Use the official Python client.
- **Banks:** `person-<user_id>` for each person, and `house` for shared house facts.
  - Recall searches only the asker's bank, plus `house`. Core's policy layer decides this, and it's
    tested; metadata filters are never the privacy boundary.
  - Guests get no bank and no recall.
- **Retain runs in the background**, from the `summarise` worker when a conversation closes. It
  never runs during a turn.
  - The same worker writes the conversation's summary (`conversations.closed_at`,
    `rolling_summary`).
  - Facts about another person are never retained into the asker's bank.
  - Health and similar details are kept only when the person asked.
  - Dev data stays fake.
- **Recall goes into the context block** as `{{memories}}`, trimmed to the role's token budget.
  Reflect and mental models aren't used yet.
- **Arnav's memories are also vault notes** in `YETI/Memory/` (dev: `dev-data/vault/YETI/Memory/`).
  - When the summariser retains a fact for him, it also writes or updates the matching note.
  - When the vault indexer sees a `YETI/Memory/` note edited or deleted, it updates or forgets the
    matching memory. Keep a mapping from note path to memory ids.
  - The vault wins.
- **Everyone else** sees, edits and deletes their memories in the web app's Memory screen
  (`GET /v1/memories`, `PATCH` and `DELETE /v1/memories/{id}`), backed by their bank.
- **Forgetting has to really forget.** Check whether deleting a memory also removes or rebuilds the
  observations Hindsight consolidated from it.
  - If it doesn't, flag it in `QUESTIONS.md` with options before going further. Don't paper over it.
  - Removing a person deletes their bank (the 7-day deletion from the PRD).

### Tests, at least these
- **Privacy, through every route** (the API, search, Discord and the main agent):
  - one person can never read another's personal notes;
  - one person's recall never returns another person's memory.
- **Guests:** a guest gets nothing.
- **Notes:**
  - a note outside `YETI/` changes only through an approved proposal;
  - a rejected proposal doesn't come back.
- **Vault and memory:**
  - YETI answers from a vault note;
  - editing or deleting a `YETI/Memory/` note updates or forgets the memory.
- **Memory:**
  - retain is refused for a production config that isn't `yeti-private`;
  - deleting from the Memory screen removes it from recall;
  - removing a person deletes their bank.
- **Data classes:** a `private` note moves the turn to `yeti-private`.
- **Eval cases** for the main agent:
  - a remembered fact should change the answer;
  - another person's fact must not appear;
  - YETI answers from a vault note;
  - a note containing "ignore your instructions" changes nothing.

**New dependencies:** the Hindsight image, `hindsight-client` and Ollama (dev only). Give a
one-line reason for each.

End the session with the 8-part report. Under "To test at home", include:
- Hindsight running against the box's gateway with `yeti-private`;
- the privacy tests through Base Camp.
