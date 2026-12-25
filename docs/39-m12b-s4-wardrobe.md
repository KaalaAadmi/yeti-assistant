# Session prompt: finish session 3's open points, then 12b session 4 (wardrobe)

## Start

1. `git pull` on `m12b-parity`. Record the starting commit.
2. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md`;
   - the last entry of `docs/PROGRESS.md`;
   - `docs/31-m12b-plan.md`, session 4;
   - `docs/38-m12b-s3-plan.md`, for what session 3 left.
3. Tailscale is off. Nothing answers on `localhost:4000` except the dev LiteLLM. If either isn't
   true, stop and say so.

Arnav has re-exported the spec. It now has:
- `light_set` with no transition, and a fade done as one brightness step a minute;
- the `/v1/home/routines` routes;
- the 12b tables in Data model;
- in the TRD, a 24-hour wait for a routine that waits on someone else's approval.

Session 3 was strong. The review loop found a real privacy bug that predated it: a follow-up
to a private answer was sent to `yeti-fast`. Two process notes:
- Ponytail's review ran once, on one diff, not before each commit. When it did run, it found
  three bugs. The rule below is now one you can keep: follow it.
- The routines engine as a core module is right. The TRD asks for no separate tool server.

## Part A: session 3's open points

1. **Q53: A** (stepped fade, as built). Mark it ANSWERED.
2. **Q54: keep the rule as built.** The room's own person approves, and a routine that mixes
   another person's private room with other rooms is refused. Mark it ANSWERED.
3. **Q55: B, with 24 hours.**
   - A saved routine that waits for someone else's approval waits 24 hours. Every action
     approval keeps its 10 minutes.
   - The routine's approval card says when it lapses.
   - Test both lengths. Test that a routine whose approval lapsed never runs.
4. **Q56: A.** Deliver "the approval for … expired" as a notice outside the stored reply, so
   it's never saved into another turn's text.
   - Test that Arnav's History never shows another person's private approval summary.
   - Test that the asker still sees the notice.
5. **The routine card in Chat.** App flows says a routine asked for in Chat appears as a card
   in Chat, and tapping Save with Face ID or the passkey is the approval. Today it waits in
   Approvals instead. Build the card in both apps:
   - it shows exactly what will be saved;
   - Save signs it on this device, through the same approval path as the Routines screen;
   - Edit opens the editor, pre-filled.

   A routine that needs someone else's approval still goes to that person's Approvals. Chat
   and Discord still can't approve. Test that the signed payload equals what the card showed.
6. **Graphify.** Your one query didn't help. Remove the "Finding code" graphify line from
   `AGENTS.md`.

## How to work (in addition to AGENTS.md)

- **Ponytail.** Run its review on the staged diff before every commit that changes behaviour.
  A docs-only or screenshot-only commit needs none. In the report, give the number of commits
  and the number reviewed.
- **Superpowers.** Same as last time: writing-plans first, test-driven-development, one
  reviewer per part, and verification-before-completion.
- **The advisor.** Consult it at these points:
  1. after the plan;
  2. before the wardrobe privacy and model-routing code;
  3. when a test fails twice for the same reason;
  4. before the report.

## Part B: 12b session 4, wardrobe through the Wardrobe Engine

Scope is `docs/31-m12b-plan.md` session 4, and the spec's wardrobe rows in the PRD, App flows
and Connectors and API. The designs are the wardrobe pictures in `docs/design/web/` and the
matching `ios-source` screens. Write the plan first. In it, cite where the spec says each rule
below. Where the spec is silent, add a question with a recommendation.

Rules:
- **Fakes only.** The Wardrobe Engine and Immich live on the homelab. Build against a fake
  Wardrobe Engine connector with a small fake catalogue: a few items with made-up photos,
  generated or plain-colour placeholders, never real photos. Leave `CONNECTORS_LIVE` empty.
- **A person's wardrobe is their own.** Nobody else sees its items, photos or outfit picks,
  Arnav included, unless the spec says otherwise. Test it with Marco against Arnav's wardrobe.
- **Model routing.** Wardrobe photos and anything about a person's body or sizes go only to a
  local role, never `yeti-fast`, `yeti-deep` or any cloud model. Write the test first: the
  router refuses to send a wardrobe image to a cloud role. In dev, where no local role is
  mapped, the feature says it can't and doesn't fall back to Groq.
- **The daily outfit options** use only what the spec lists, such as the office or home
  plan, the calendar and the weather. They appear where the design puts them.
- **Both apps.** Each screen gets tests, a mutation check, a screenshot (web against real dev
  core; phone in the simulator), a commit, then a push.

If the session runs out, stop at a finished, pushed step and say which.

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:
- the check numbers;
- the Part A results, with test names;
- the Part B table (screen or tool, status, routes, tests, screenshot, differences with
  reasons);
- the privacy and routing tests, by name;
- the Ponytail count (commits, and how many were reviewed);
- what the reviewers and the advisor changed;
- the attribution check output (it must be empty);
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md`,
  pasted in full.
