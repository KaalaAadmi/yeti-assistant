# Session prompt: housekeeping, one end-to-end home test, then milestone 12b session 1

Start the session as `AGENTS.md` section 4 says:
1. `git pull`.
2. Read `AGENTS.md`, `docs/QUESTIONS.md`, the last entry of `docs/PROGRESS.md` and
   `docs/HOME-TESTS.md`.
3. Record the starting commit right after the pull.

I've re-exported the spec (Data model, Connectors and API, Roadmap). It now has:
- `done.cut_off` and Continue on `POST /v1/chat`;
- `action.device` on approvals;
- the 404 on every `/v1/dev` route when the dev login is off;
- milestone 12 ticked;
- a new rule for home tests (A3).

Part A is on `main`. Part B is on a new branch, `m12b-parity`, made from `main` after Part A.
Push every commit.

## Part A: housekeeping (small commits)

1. **Commit what you left out.** You left my three re-exported docs modified and
   `docs/30-close-m12.md` untracked. Commit them as they are, together with the newly exported
   docs, then commit this prompt as `docs/31-m12b-start.md`.

2. **Questions.** Mark these ANSWERED in `QUESTIONS.md`:
   - **Q47:** keep the caps (option A): 16384 and 32768 in `dev/litellm.yaml`. At home the caps
     live in the K8 Plus LiteLLM config, not in YETI.
   - **Q48:** keep Continue visible, so the history reads true.
   - **Q49:** "Tests Pass." meant the work-laptop checks. No home test has been run, and none
     will be until the apps are complete (A3). Milestone 12 stays merged: it closed on what the
     work laptop proves. In the closing `PROGRESS.md` entry, change the line that reads my result
     as a home pass. It should say "Home tests: not run; part of the end-to-end run".

3. **New rule: home tests run once, at the end.** I'll run every home test in one go, end to end,
   with the local models, when the apps are complete. That will be at milestone 13. Until then:
   - **A milestone closes** when everything the work laptop can prove passes. Never wait for home
     results to merge, and never read a terse result from me as a home pass.
   - **`AGENTS.md` section 2:** replace "Milestone 1 … and the home tests are still open" with:
     "Milestone 1 and every home test run once, end to end, when the apps are complete (milestone
     13). `docs/HOME-TESTS.md` is that run, in order."
   - **`AGENTS.md` section 3:** add under the build order: "A milestone closes on what the work
     laptop can prove. Steps that need the house, real devices or the local models go into
     `docs/HOME-TESTS.md`, in their place in the end-to-end run."
   - **`AGENTS.md` section 4, item 8 ("To test at home"):** each session adds its home steps to
     `docs/HOME-TESTS.md`, in their place in the run, and the report lists the steps added and
     where they went.

4. **Rewrite `docs/HOME-TESTS.md` as one end-to-end run.** Today it is sections per milestone.
   Make it one run I can follow from top to bottom in an evening or two.
   - **Part 1, set up once:**
     - the real Vaultwarden collection (milestone 1);
     - Tailscale;
     - LiteLLM on the K8 Plus pointing at the AI box's local models (no Groq at home);
     - the real Discord bot in Base Camp;
     - Home Assistant and its exposed devices;
     - Google Calendar;
     - the APNs key;
     - `tailscale serve`;
     - the EAS project and the `preview` build on my iPhone;
     - core and the web app on the Mac.
   - **Part 2, journeys:** real use, by person and time of day. Examples:
     - my morning: the wake state, the brief, leave-by, the night-before question;
     - Marco's door request: a push, the sheet, Face ID;
     - reminders and lists;
     - media requests;
     - notes and memory privacy between two people;
     - web research;
     - Discord, including `/link`;
     - the guest;
     - the long answer and Continue.
   - **Part 3, failure and security checks:**
     - offline and queued messages;
     - a removed phone;
     - a second phone waiting for approval;
     - a changed Face ID;
     - `http` refused in `preview`;
     - private data answered only by `yeti-private`, with no cloud fallback when it's down;
     - the DomWebView toast gone;
     - 60 fps with ten orbs.
   - **Every step:**
     - is a checkbox;
     - says what I should see;
     - names the milestone or milestones it proves, for example "(m7, m12)".
   - **Results:** at the end, add a results block I fill in: one line per step with pass, fail or
     skipped, and what I saw on a fail.
   - **Nothing lost.** Every step in today's file must land somewhere. In your report, list any
     step you merged or dropped, and why.

## Part B: milestone 12b, session 1 (branch `m12b-parity`)

**Milestone 12b, done when (`AGENTS.md`):** every feature in `docs/design/DESIGN.md` section 11
that the P0 build covers works in both apps, to its design.

### B0. The plan

Write `docs/31-m12b-plan.md`: 12b split into sessions, each with its own "done when". My suggested
order, which you may improve if you say why:

1. **Phone parity** (this session): the phone screens for features core already has.
2. **The web app restyled** to the design: tokens, the shell, every existing screen, and the move
   onto `packages/api-client`, which was deferred from milestone 12.
3. **Lights and routines:**
   - core: `home.light_set` (brightness, colour, white temperature, transition, through Home
     Assistant's light intent);
   - the `routines` tool server and its scheduler on Procrastinate, with its triggers and approval
     rules from App flows;
   - the light and routine screens in both apps.
4. **Wardrobe:**
   - the `wardrobe` tool server calling the Wardrobe Engine's API (a fake at work);
   - outfits in the brief on office days and before events;
   - the Wardrobe screens and the chat cards, in both apps.
5. **People invites, Services, System, Usage:**
   - invites through an `Invitations` interface (a fake at work; real Authentik in 13);
   - the Services scan and connect by key, with the key stored encrypted;
   - System status;
   - Usage from LiteLLM;
   - all in both apps.

Features that are P1 in the PRD stay out of 12b unless `AGENTS.md` names them: vacuum, Tesla,
voice, money, training, documents, meals and jobs. Their designs exist for later.

### B1. This session: phone parity

Build these phone screens to their designs, in this order. The design for each is the screen of
the same name in `docs/design/ios-source/`, with its picture in `docs/design/ios/` if I've
exported it.

1. **The tab bar from the design:** Chat, Today, Approvals, Home, More.
2. **Today:**
   - the brief;
   - leave-by with the legs;
   - the office week with "Mark a day off";
   - weather;
   - coming up;
   - the night-before question;
   - its loading state;
   - the "running late" card.
3. **Home:**
   - rooms and devices the person may control;
   - scenes;
   - the lock with its approval;
   - private rooms hidden from those without access;
   - the role variants in `DESIGN.md` section 8.
   The vacuum and Tesla cards wait for their P1 tools. Don't draw a card for a tool that
   doesn't exist.
4. **More** as the hub from the design. It shows only entries whose screens exist.
5. **Lists, Reminders (with timers), Notes and a note, and Memory with Forget.**
6. **Media:** requests and their state, and the low-space list for Arnav.
7. **People and a person:** roles, grants, phones, remove, as the web app already does. Invites
   come in session 5.
8. **History, Proposals and Connectors.**
9. **Settings:**
   - the Discord link page;
   - "Voice and skills", showing only what exists: quiet mode and skills on or off, if core has
     them.

**Rules:**
- Use only routes core already has. If a screen needs data core doesn't have, build the screen
  without that part and list the gap. Don't invent an API.
- Finish each screen before the next. A finished screen has:
  - its Jest tests, including the role differences;
  - a Maestro flow and a screenshot in `docs/design/built/`;
  - a line in the report on where it differs from the design.
- If the session runs out, stop at a finished screen and say where you stopped.

### B2. Tests

- **Mobile:** Jest per screen, and the Maestro flows.
- **Core:** tests only for what you changed.
- **The rule from milestone 2:** a flatmate's phone never shows a private room or another
  person's notes or memory. Test that against the fake core.

## The report

Follow `AGENTS.md` section 4, as you did last time:
- the Part A step list for the HOME-TESTS rewrite (merged or dropped steps, and why);
- the plan's sessions;
- the screens finished;
- "For Claude", pasted in full.
