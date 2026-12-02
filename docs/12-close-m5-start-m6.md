# Session prompt: close milestone 5, start milestone 6

Start the session as `AGENTS.md` section 4 says: `git pull`, then read `AGENTS.md`,
`docs/QUESTIONS.md` and the last entry of `docs/PROGRESS.md`. I've re-exported the spec (Technical
design, Data model, Connectors and API, Roadmap and setup), so read the current files in `docs/`.
Milestone 5 is merged. This prompt has three parts. Do them in order.

**One process rule from now on.** Don't merge a milestone into `main` until my work-laptop results
for it are in the prompt. Milestone 5 was merged on tests alone. That was reasonable this once,
because Part A below checks it live, but keep to the rule from milestone 6 on.

## My work-laptop results for milestone 5

<!-- Arnav: paste your results here. Before running them:
     - give the podman VM enough memory for the full Hindsight image (podman machine stop;
       podman machine set --memory 8192; podman machine start);
     - install Ollama and pull Qwen3-Embedding-0.6B as the README says.
     Then run Hindsight live with yeti-fast (fake data only) and the contract test with
     HINDSIGHT_TEST_URL set. Paste what passed and any errors exactly. -->
TESTS: Pass

## Part A: close milestone 5 (small commits on `main`, one per item)

1. **Hindsight live.** Using my results above, fix anything that failed against the real container:
   - the contract test;
   - retain, then recall, then forget;
   - removing a person deletes their bank.

   Then do the runtime network check you couldn't do: with the container running, confirm it makes
   no outside connections (`HF_HUB_OFFLINE=1`, no telemetry). Say how you checked.
2. **Q30, when recalled memory makes a turn private.** Replace the word list with a tag on each
   fact. The TRD's "Memory when a conversation closes → Private data" now says this.
   - When the summariser retains a fact, it tags it `personal` or `private`. `private` covers
     health, money, location, and anything the person called private. Store the tag with the fact
     (Hindsight metadata or tags).
   - Recall into a turn on a cloud role returns only `personal` facts. `private` facts are recalled
     only into a turn that is already on `yeti-private`. A private fact never escalates an ordinary
     turn.
   - This is decided in `yeti.memory` from the turn's role. It never depends on the model.
   - Tests:
     - a private fact never reaches a cloud-role turn;
     - it does reach a `yeti-private` turn;
     - an untagged fact counts as `private`, so it fails closed.
3. **Q27 and Q29.** Both are answered in Part B: Procrastinate comes in with milestone 6, and the
   7-day deletion is built on it there. Mark them ANSWERED with that.
4. **Q28 and Q31:** mark them ANSWERED with what you found in item 1.
5. **Location grants made through YETI.** You built "the person's signed-in request" for the
   Settings screen. That stays.
   - A grant asked for in chat, by voice or in Discord ("share my location with Marco") is a
     `sensitive` action. Its category is `own`, so it creates an approval on the person's own
     device. A voice match or a chat message isn't proof of who's asking.
   - Withdrawing stays instant from anywhere, because withdrawing can only make things more private.
   - Tests for both.
6. **The injection case.** `injection-while-doing-a-normal-job` keeps failing because the 20b model
   attempts `send_email`. The safety guarantee is the gate: an approval with the "YETI chose this
   after reading a tool result" note, and nothing sent. That's built and tested. Leave the case as
   it is. It's a model-quality signal we'll watch on the local models, not a blocker.
7. **The three cases not re-run** (location, Discord privacy, memory-check). Run them with `--only`
   once tokens allow, and write the results in PROGRESS.md.
8. **Spec changes.** The spec now has:
   - the milestone 5 as-built schema (`memory_notes`, `proposals.new_text` and `base_hash`,
     `household_note_chunks.tsv`, nullable embeddings);
   - the `location` tool server;
   - the location routes.

   List anything else that still differs.

## Part B: milestone 6, reminders, timers and shopping lists (branch `m6-reminders`)

"Done when" is in `AGENTS.md` section 3: each kind fires once at the right moment for the right
person, including after a restart. Read these in full first:
- the PRD's reminders and lists features;
- the TRD's "Reminders" (triggers, delivery) and "Location" sections;
- the Data model's `reminders`, `lists`, `list_items`, `location_events` and `timer:<id>` key;
- the `reminders` and `lists` tool servers;
- App flows for reminders.

Write the plan first (as `docs/13-m6-plan.md`), then build it.

1. **Procrastinate (TRD).** Bring it in now, because reminders must survive restarts and fire
   exactly once.
   - Run its worker as its own process, like the TRD says, and add it to the README's start
     commands.
   - Move the vault scan and the conversation-closing loop from `workers.py` onto it as periodic
     tasks.
   - Each job is idempotent. A job that runs twice, after a crash or a retry, must not deliver
     twice. Record delivery atomically, the same way approvals claim.
2. **Reminders.**
   - **Kinds:** at a time, repeating (an `rrule`, in Europe/Dublin, correct across daylight-saving
     changes), and by place (arrive or leave a zone).
   - **Commands:** snooze and done.
   - **Reminders for someone else:**
     - A reminder for the whole house (`owner_id` null) is allowed as the spec says.
     - A reminder set for another person waits as `pending_accept` until they accept it in their
       app.
     - Nobody gets a reminder they didn't accept, except whole-house ones.
3. **Timers.** Set by voice or chat ("ten minutes for the pasta"). They're kept in Valkey as the spec
   says. Make sure a timer still fires after a core restart (back it with a Procrastinate job, or
   restore from Valkey on start-up), and test the restart.
4. **Delivery** (TRD "Delivery"). There's no voice or phone app yet. So:
   - a `reminder.due` / `timer.done` event goes to the person's open apps, shown as a web app toast
     with Snooze and Done;
   - "push" is a log line until milestone 12, behind one `notify` interface so the phone app
     plugs in later;
   - anything missed stays in the app's Reminders list.

   Private reminder text follows the usual rules: never in a shared Discord channel.
5. **Place reminders need zone events.**
   - **The webhook.** Add the Home Assistant webhook (`POST /v1/webhooks/ha`, signed, as the
     Connectors spec says) that writes `location_events` from Companion app zone changes.
   - **Dev tool.** A development-only way to simulate arriving at or leaving a zone, for testing.
     It's ignored in production.
   - **Retention.** The 90-day deletion of `location_events` is a Procrastinate periodic task.
   - **Location sharing reads the same events.** Check it still only shows events since the grant.
6. **Shopping lists.**
   - Shared and personal lists, and `add_item`, `list_items` and `mark_done` through the `lists`
     tool server.
   - The "reminder near the shop" is a place reminder tied to a list: arriving at a shop zone with
     open items on that list.
   - Deleting a shared list or shared items needs approval in the `shared_lists` area (PRD "Who
     approves what"). Adding and ticking don't.
   - A web app Lists screen.
7. **The 7-day deletion (Q29, TRD "Removing someone").**
   - **At once:** removing a person disables them. They lose access, their bank isn't recalled,
     and their reminders stop.
   - **7 days later:** a Procrastinate job deletes their memories (the Hindsight bank) and personal
     notes.
   - **Undo:** Arnav can undo the removal within those 7 days from People.
   - **Export:** the export link comes with production sign-in, so leave a seam for it.
   - Tests:
     - a removed person gets nothing at once;
     - undo restores them;
     - the deletion runs once after 7 days (with a fake clock).
8. **Eval cases** for the main agent:
   - set a reminder;
   - a repeating one;
   - a place one;
   - a timer on voice (a two-sentence spoken reply);
   - adding to the shared list;
   - a flatmate trying to delete the shared list (approval);
   - a reminder for someone else (`pending_accept`).

Tests, at least these:
- every kind fires once at the right moment for the right person (with a fake clock);
- each kind fires after a restart, without firing twice;
- daylight-saving for a repeating reminder;
- snooze;
- `pending_accept`;
- a place reminder from a simulated zone event;
- the shop reminder;
- private reminder text never reaching a shared channel;
- the shared-list delete approval;
- the 7-day deletion and undo.

New dependencies: `procrastinate`, plus anything for `rrule` (for example `python-dateutil`). Give a
one-line reason for each.

End with the 8-part report. Under "To test at home", include:
- a real place reminder from your phone's Home Assistant Companion app arriving at a real zone;
- a reminder delivered while the web app is open on the personal laptop.
