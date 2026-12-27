# Session prompt: milestone 13, clean-up before the merge

A short session on `m13-production`. Nothing new gets built. Fix these, then hand over for the
merge.

## Start

1. `git pull` on `m13-production`. Record the starting commit (it should be `ed074ab` or later).
2. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md` Q108;
   - the last entry of `docs/PROGRESS.md`;
   - `docs/RUNBOOK.md`;
   - `docs/HOME-TESTS.md`;
   - the TRD's "Decided for milestone 13". It now has what S6 built, and Q108.
3. Check the disk as `AGENTS.md` says. Use `gh` for CI only, as `AGENTS.md` says. Tailscale is off.
   Never touch the homelab.

S6 was very good. The "Arnav at home" reviewer found real gaps: the AdGuard rewrite, people used
before they were invited, and Authentik in the lost-box restore. That's exactly what it was for.

## Answer (mark it ANSWERED)

- **Q108: A.** Every secret in the runbook's "Secrets" table lives in a password manager that
  doesn't run on the box. The box's own Vaultwarden doesn't count, and neither does anything that
  needs the box to open. Apple Passwords, which Arnav already has on his iPhone and Mac, works.
  - A printed sheet, kept at home, holds the few that unlock the rest: the Backrest repository
    password and the password manager's recovery.
  - Vaultwarden's and Authentik's data go off the box encrypted, through Backrest. Add them to
    `HOMELAB-CHANGES.md`'s Backrest section as plans of their own, with their folders named as
    "check where yours keeps it". Don't guess paths.
  - Update the runbook's "Secrets" and "Restore after losing the box" to match.

## Fixes

1. **Scrutiny and Prometheus have no Vaultwarden item name** in `yeti/credentials.py`, so they can
   never go live.
   - Give them items, as every other connector has.
   - Add both to the access setup doc.
   - HOME-TESTS 1.9 should then expect their real state, not "Not set up".
   - Test that every connector in the registry has an item name. That test must have failed before
     the fix.
2. **HOME-TESTS 1.6.3 needs an iPhone app that doesn't exist yet.** The release build is made in
   1.11. For the "refused from outside the tailnet" check at 1.6.3:
   - use the iPhone's **Safari** with Tailscale off (mobile data), at
     `https://yeti.<domain>/auth`, which the tunnel serves;
   - or, if that flow can't show the refusal, move the check to after 1.11. Say which you chose.
   - Check the whole of Part 1 again for any step that uses something a later step makes.
3. **HOME-TESTS 3.9 has a broken sentence** ("after that time. and that Undo…"). Rewrite it as two
   clear steps.
4. **The runbook's Discord permissions are fewer than the TRD's.** The TRD (Discord, YETI bot)
   lists: View Channels, Read Message History, Send Messages, Send Messages in Threads, Create
   Public Threads, Embed Links, Attach Files and Add Reactions. Never Administrator, Manage Server,
   Manage Roles, Kick or Ban.
   - Use exactly that list.
   - If the bot's code needs fewer, say so in the report and don't drop any silently.
5. **No review saw the last round of S6 fixes.** Run one fresh reviewer, told to break them, over
   the commits after the attacker's and Ponytail's reviews. Fix what it finds.
6. **Rollback against a newer schema.** The runbook says an older core starts against a newer
   schema, and that `yeti-migrate` from the older image runs first. Prove both:
   - core's schema check accepts a database that is *ahead*;
   - dbmate exits 0 when the database has migrations its own folder lacks.

   Add a test for each. If either is false, fix the runbook's "Roll back" instead of the code, and
   say so.

## How to work

`AGENTS.md` section 4 applies:
- plan;
- test-driven-development for items 1 and 6;
- Ponytail on the whole diff;
- each suite run on its own;
- no AI attribution.

Push, then `gh run watch` until every job is green.

Consult the advisor:
- after the plan;
- before the report.

The advisor switches off on 5 January. If this session starts on or after that date, Arnav starts
it with `claude --model opus`; skip the advisor steps.

## The report

Short. Put all of this in your final reply:
- the CI run's link, and each job's result;
- each fix, with its test or the lines changed;
- what the fresh reviewer found;
- the Ponytail result;
- the attribution check;
- the merge steps again, unchanged unless something changed;
- "For Claude": `git diff <starting commit>..HEAD -- docs/QUESTIONS.md docs/HOME-TESTS.md docs/RUNBOOK.md deploy/HOMELAB-CHANGES.md`,
  pasted in full.
