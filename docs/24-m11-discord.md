# Session prompt: milestone 11, Discord finished

Start the session as `AGENTS.md` section 4 says: `git pull`, then read `AGENTS.md`,
`docs/QUESTIONS.md` and the last entry of `docs/PROGRESS.md`. Right after the pull, record the
starting commit (`git rev-parse HEAD`); you need it for the last part of your report.

I've re-exported the spec (TRD, Data model, Connectors and API, Roadmap), so read the current
files in `docs/`. Milestone 10 is closed and the Roadmap ticks it.

Create the branch `m11-discord` from `main`. Push every commit.

## My work-laptop results for milestone 10, session 2

<!-- Arnav: paste your results for the two "Test at work" steps of M10 session 2 here. -->

## What changed at home since the last session (facts)

- The AI box is running. LiteLLM on the K8 Plus now sends `yeti-fast`, `yeti-deep`, `yeti-coder`,
  `yeti-writer`, `yeti-vision` and `yeti-private` to it. The model is Qwen4-35B-A3B for all of
  them except writer (Mistral Small 3.2), with gpt-oss-120b as the second choice for deep and coder.
- Measured on the box: Qwen4 thinks by default. LiteLLM switches it per route with
  `chat_template_kwargs`. Off is `{"enable_thinking": false}`. On is
  `{"enable_thinking": true, "reasoning_effort": "high"}`. `reasoning_effort: "off"` on its own is
  refused by the template with HTTP 500 ("Conflicting thinking settings"). The TRD now says this.
- Measured speeds: 57 to 84 tokens a second for one request, and 19 each for four at once.
  A cached system prompt gives the first token in 0.16 s; a cold 4,400-token prompt takes 5.4 s.
  The first call to gpt-oss-120b or Mistral takes about a minute while it loads.

## Part A: close-out fixes (small commits, before Part B)

1. **Fix anything** that failed in my results above.

2. **YETI sends no thinking setting.** LiteLLM owns it now.
   - Find every place core sets `reasoning_effort`, `chat_template_kwargs`, `extra_body` or a
     thinking flag on a model call, and remove it. A top-level `reasoning_effort` would reach
     llama.cpp and clash with the route's setting, giving the 500 above.
   - Fix the `## Model notes` in `prompts/` (main-agent, planner, private, vision, coder). Since
     milestone 9 they say not to use `enable_thinking`. That's now wrong. Say that LiteLLM sets
     thinking per role and the prompt never asks for it.
   - Add a test: no request body from the gateway client contains those keys.

3. **Long answers aren't cut off.**
   - Never send `max_tokens` below 32,768 for `yeti-deep` and `yeti-coder`; omitting it is fine.
     The server allows 32K.
   - Check the voice summary and the triage call. They may stay short on purpose.

4. **Per-role timeouts.** Milestone 0 gave the model client one 30 s limit. Thinking turns and a
   model that has to load first can take longer than that.
   - Keep 30 s for `yeti-fast` and `yeti-private`.
   - Use 300 s for `yeti-deep`, `yeti-coder` and `yeti-writer`, and 120 s for `yeti-vision`.
   - Read the values from settings, with these defaults, and update the tests that assert 30 s.
   - While a slow turn runs, the live status already shows "thinking". Check Discord's status
     message keeps updating past 30 s.

5. **One list of home tests.** The "To test at home" steps are spread over the PROGRESS entries
   for milestones 1 to 10. With the models up, I'll start running them.
   - Write `docs/HOME-TESTS.md`: every home step not yet marked done, in the order to run them.
     The vault and `.env` come first, then the gateway, then each connector, then the evals.
   - Give each step the exact command and what I should see.
   - Make each step a checkbox that I tick there, so PROGRESS no longer has to.
   - Merge duplicate steps, such as the several "run the evals" ones, into one with the full
     command.
   - Mark which steps need another person or a second Discord account.

6. **AGENTS.md housekeeping.**
   - Section 2, "Where things stand", still says milestone 0 is next. Replace it with a short
     current state: milestones 0 and 2 to 10 are done, milestone 1 and the home tests are open,
     and the AI box serves the roles at home.
   - Add item 9 to section 4's report list, as described in "The last part of your report" below.

## Part B: milestone 11, Discord finished

**Done when (AGENTS.md):** a linked member can do each P0 feature from Discord, private answers
arrive only by DM, and approvals still happen on the owner's device.

Write a short plan first, as `docs/25-m11-plan.md`, and keep to it.

### B1. The feature matrix

- List every P0 feature from milestones 2 to 10, with what a linked member can do in the web app.
- For each one, check what happens from Discord, as a linked partner and as a linked flatmate.
  Run it through the fake Discord in tests, not by reading code.
- Put the table in the plan, with these columns: feature, web app, Discord today, gap, fix.
- Fix every gap in this milestone. These three are known; check them first:
  1. **The result after an approval.** App flows says Discord "shows that it's waiting, then the
     result". Today the bot follows a request only until `done`, so the result of an approved
     action never reaches Discord.
     - When an approval from a Discord turn is decided and the action runs (or fails, is
       rejected or expires), post the outcome where the request was made.
     - Use the outbox, with a new kind for a channel reply (channel id, the message to reply to)
       next to the existing DM kind.
     - A private outcome always goes by DM.
     - Delete the stored channel and message ids along with the outbox row.
  2. **Buttons on routine notices.** The night-before question and the other `routine.notice`
     messages with answers have buttons in the web app. As a DM they're plain text today.
     - Send them as Discord buttons.
     - A press posts the same answer as the web button would, for the person who owns the DM.
     - Check that the pressing user's Discord id matches that person, and ignore anyone else.
     - A typed answer ("home tomorrow") still works.
  3. **Reminder and timer delivery** to Discord, for a linked member who isn't on the web app.
     Check it reaches them by DM.

### B2. `/link` for household members (App flows, "Linking a Discord account")

The table `discord_link_requests` and the route `POST /v1/discord/link` are in the spec.

1. **The command.** `/link` is a slash command, registered for the allowlisted guild only.
   - The bot answers with a select menu of the household's names: active people only, no guests,
     no one removed. The answer is ephemeral, so only the person who typed it sees it.
   - Picking a name calls `POST /v1/discord/link` with the service token, the Discord user id and
     the chosen person.
2. **The request.**
   - One pending request per Discord account (the partial unique index).
   - A request expires after 1 hour.
   - A Discord account already linked to someone gets "That account is already linked", with no
     request made.
   - Three rejected requests for the same Discord account block it from asking again. Only Arnav
     can clear that, from People.
3. **The approval.** The chosen person sees "Link Discord account <name> to you?" in their web
   app (event `link.requested`). They approve with their passkey, as with any approval. On
   approve, `users.discord_id` is set.
   - If they had another Discord account linked, it's replaced, and the old one becomes a guest.
   - Picking someone else's name does nothing until that person approves.
4. **Confirmation.** The bot tells the Discord user by DM: linked, rejected or expired. Never say
   in a channel who someone linked to.
5. **`/unlink`.** The linked person runs it in Discord, or uses a button in their web Settings. It
   acts at once, because it only removes access.
   - Arnav can unlink anyone from People.
   - Removing a person already deletes their link; keep that.
6. **Registration.** The bot registers its commands at start-up, for the guild in its settings.
   README: the bot's invite needs the `applications.commands` scope. Say how to re-invite the
   existing bot.

### B3. Privacy and approvals in Discord (re-check with tests)

- Private answers by DM only. A channel never sees a private answer, a tool name or a person's
  data. Also check the approval outcomes from B1.
- Discord never approves. No button in Discord approves or rejects anything, including link
  requests.
- An unlinked user is a guest with no tools, in channels and in DMs.
- One linked person can't act as another. The service token plus the Discord id is the only
  identity.

### B4. Tests and evals

- Test each rule in B1 to B3 with the fake Discord and the fakes core already has. Cover the
  three-refusals block, expiry, the already-linked case, the one-pending index, the button
  identity check, and a private approval outcome going by DM.
- Add eval cases for Discord-only behaviour where a model is involved (`evals/main-agent.yaml`
  with `channel: discord`). Evals run at home now: say so in "To test at home", and don't try them
  on the work gateway unless it's up.

## The last part of your report (item 9, new)

After the 8 parts from AGENTS.md section 4, end your reply with **"For Claude"**: one fenced
block holding the output of

```
git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md
```

That's everything those files gained or lost this session. I paste that block instead of the
whole files. Add the same instruction to `AGENTS.md` section 4 as item 9, so it holds for every
future session.

## Not in this milestone

- Calendar writes (`create_event`, `move_event`) and incremental consent.
- The phone app (milestone 12).
- Images sent in Discord, unless the web app already takes images in chat. If it does, add
  Discord attachments to the matrix.
- Voice.
