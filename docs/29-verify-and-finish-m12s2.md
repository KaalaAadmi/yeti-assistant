# Session prompt: check and finish milestone 12 session 2

Start the session as `AGENTS.md` section 4 says:
1. `git pull`.
2. Read `AGENTS.md`, `docs/QUESTIONS.md`, the last entry of `docs/PROGRESS.md` and
   `docs/HOME-TESTS.md`.
3. Record the starting commit right after the pull.

Stay on `m12-phone`, push every commit, and don't merge.

Keep `docs/28-finish-m12s1-start-m12s2.md` open. It is the brief this session is checked against.

## Why this session

Your last report doesn't let me accept session 2. Some of it looks done, but I can't tell which
parts:
- **The `PROGRESS.md` entry for session 2 is mostly session 1's, copied.**
  - It lists `@expo/dom-webview`, `@expo/metro-runtime` and `react-native-web` as new
    dependencies, though you removed them.
  - Under "Not built" it says push and notice buttons.
  - "Questions added" lists 44 to 46, which are now answered.
  - "Spec changes" still puts real sign-in in session 2.
  - "To test at home" is section 8's list, not section 9.
- **Core went from 1012 to 1015 passed** (without `DATABASE_TEST_URL`). Device approval, push and
  notice actions each came with a list of tests and mutation checks. Three more tests can't cover
  them.
- **Several brief items aren't mentioned at all:**
  - the Settings rows (A5);
  - the shared constants for question 44 (A9);
  - the "Turn on notices" screen;
  - the button rules;
  - the badge;
  - the token lifecycle;
  - the test-count fix (A10);
  - the real-model orb check (A1);
  - Android (B4).
- **The Maestro flows are 6 to 8 lines each.** No new screenshots are in `docs/design/built/`.
  You also added the screen gallery, which the brief kept as the fallback only if Maestro couldn't
  be installed.
- **The Approvals sheet's "Device" row shows the signing phone.** In the design it is the thing
  the action touches, such as "Front door lock". The Action rows show raw server, tool and inputs.
- **The reply has no "For Claude" block.**

None of this means the code is wrong. It means I can't see what's right. Part A makes the record
true. Part B finishes what's missing.

## Part A: make the record true (do this first)

1. **A checklist against the brief.** Make one row for every item in prompt 28: A1 to A10 and B1
   to B5, splitting items with several parts. Each row has:
   - **Status:** done, partly done, or not done.
   - **Where:** the file and the function or component.
   - **Proof:** the test's name, or the command you ran and what it printed.

   "Done" needs proof. Without proof, say partly done. Put the table in the `PROGRESS.md` entry and
   in your reply.

2. **Rewrite the session 2 entry in `PROGRESS.md`** so every line is true: what was built, new
   dependencies (including whatever `ApnsPushSender` uses for HTTP/2, with a reason), what was
   removed, what isn't built, the questions, the spec changes and the home steps. Leave session 1's
   entry as it was.

3. **Test counts.** Run the core suite twice: once as it is, and once with `DATABASE_TEST_URL` on
   a scratch database on the dev Postgres (port 5433). Report both. List by name the core tests
   added since session 1's last commit.

## Part B: finish what's missing

Check each of these against your Part A table. Skip any that are truly done, and say so in the
table.

1. **Approving a new phone (prompt 28, A2).** Add these tests, each with a mutation check:
   - with a passkey present, a session alone can't make an active key;
   - a `pending` key can't sign anything;
   - nobody can decide an `add_device` approval except the same person's passkey or another
     active phone of theirs: not Arnav for someone else, not Discord, not the dev header, not the
     service token;
   - the first-method window ends after 10 minutes;
   - a replacement keeps the old key working until the new one is active, then removes it;
   - every add and removal sends the announcement.

   Also answer, in one paragraph: is the key stored in `devices` (the milestone 2 seam), in a
   `device_keys` table, or in both? If both, which is the source of truth?

2. **The Approvals sheet in plain words.**
   - **Device:** what the action touches, from the approval's stored action ("Front door lock").
   - **Action:** a plain verb ("Lock").
   - **Signed by:** "This iPhone · Secure Enclave", as a separate line under the buttons.
   - Server, tool and raw inputs go under a folded "Details".
   - The web Approvals uses the same words.
   - Add a test with the front-door request.

3. **Settings rows (prompt 28, A5):** address, mornings, calendars and location sharing, on the
   phone, using the same routes as the web.

4. **Question 44's constants.** Put the key label, the message format and the error names in one
   shared file. Add a test that the Swift side, the Kotlin side and core all use it.

5. **Push rules in core.** Add these tests, with mutation checks:
   - A property test over every notice kind, including `device_announcement`: the payload holds
     only the title, one of the fixed lines, the notice id, the kind and the badge.
   - A 410 from Apple clears the token.
   - An action on an approval id is refused.
   - Only the notice's owner can act on it.
   - Each action runs once.
   - A notice goes to one channel under the routing rule; approvals go to the phones and the web
     app.
   - The fake sender records exactly one push per notice.
   - The badge equals the person's waiting approvals.

6. **Push in the app:**
   - the "Turn on notices" screen before iOS's prompt;
   - categories whose buttons need the phone unlocked;
   - your decision on running button actions without opening the app, and the documentation you
     based it on;
   - a tap goes to the sheet for an approval, or to a notice screen for anything else;
   - the badge on the Approvals tab and on the app icon;
   - the token sent at launch when it changed, and deleted at sign-out;
   - Jest tests with `expo-notifications` mocked.

7. **Maestro or the gallery.** Say whether the Maestro CLI installed and ran on the work laptop.
   - **If it did:**
     - remove the gallery;
     - make the flows do what prompt 28 asked, including sending 15 messages, scrolling to the
       first, and one `simctl push` payload per kind;
     - run them and paste the output;
     - commit the screenshots to `docs/design/built/`.
   - **If it didn't:** keep the gallery. Show how it's left out of `preview` and `production`
     builds, and the test that checks it. Capture the screenshots through it.

8. **The orb with a real model (prompt 28, A1).** If you can reach a working gateway from the work
   laptop (the README's local LiteLLM with a cloud key for test data), send a message. Report
   whether the orb shows from send through thinking and writing. Then report the 70 ms
   failed-request case. If you can't reach a gateway, say so: this moves to home tests.

9. **Android (prompt 28, B4).** Say whether you tried it, and what happened.

10. **`HOME-TESTS.md` sections 8 and 9 match what is built.**
    - Registering a second phone waits for approval from the web passkey.
    - Devices are managed in the apps, with no `curl`.
    - Section 9 covers `tailscale serve`, the `preview` build and the APNs key.
    - It also covers checking that the DomWebView toast is gone on the iPhone.

## The report

Follow `AGENTS.md` section 4 exactly, including "To test at home" and "For Claude". "For Claude"
is the diff from this session's starting commit of `docs/PROGRESS.md`, `docs/QUESTIONS.md`,
`docs/HOME-TESTS.md` and `AGENTS.md`, pasted in full into the reply. Put the Part A table near the
top.
