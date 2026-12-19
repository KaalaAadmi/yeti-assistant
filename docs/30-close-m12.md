# Session prompt: last fixes, then close milestone 12

Start the session as `AGENTS.md` section 4 says:
1. `git pull`.
2. Read `AGENTS.md`, `docs/QUESTIONS.md`, the last entry of `docs/PROGRESS.md` and
   `docs/HOME-TESTS.md`.
3. Record the starting commit right after the pull.

I've re-exported the spec (Data model, Connectors and API, Roadmap). It now has your spec changes
from session 2:
- keys in `devices.approval_pubkey` with `devices.status`, and no keys table;
- migrations 23 and 24;
- every route you built, including `/v1/dev/sign-in` (development only);
- the payload with `notice_id` and `kind` under `"body"`.

Stay on `m12-phone` until Part B. Push every commit.

## My home results (HOME-TESTS sections 8 and 9)

<!-- Arnav: paste your results here. -->
Tests Pass.

## Part A: fixes (small commits)

1. **Fix anything that failed in my results above.** Start with a test that fails the way it
   failed for me.

2. **Check `httpx2`.** Your report says `ApnsPushSender` uses `httpx2[http2]`. The package I know
   is `httpx`, with the `http2` extra. A package with a near-identical name could be a different
   project, or a typo-squat, and this one would hold the APNs signing key.
   - Show what `core/pyproject.toml` and `uv.lock` actually name, and what `uv tree` shows.
   - If it is anything but `httpx[http2]`, switch to `httpx[http2]`, remove the other package,
     and say what it was.
   - Then run the push tests again.

3. **The keyboard covers the status card.** At work, the orb card showed only its top edge above
   the keyboard.
   - While the keyboard is open, the newest bubble and the status card must sit above it.
   - When the keyboard opens or closes, the list stays at the bottom, unless I've scrolled up.
   - Add a Maestro step that sends with the keyboard open and asserts the status card is visible.
   - Turn A1b from last session into an assertion too: the list stays at the bottom while a reply
     streams, and stays where I left it after I scroll up.

4. **Replies that get cut off.** The `OutputTokenLimitExceeded` you hit comes from the model's
   default output cap. Core still sends no `max_tokens`: the cap belongs in LiteLLM.
   - Set each role's output limit in `dev/litellm.yaml`, within the Groq model's documented
     maximum. Say which numbers you used and where you read them.
   - When a reply ends because it hit the limit (`finish_reason` of `length`, or that error after
     text has streamed):
     - keep what already streamed;
     - mark it "Cut off";
     - offer "Continue", which asks for the rest in the same conversation.
     It is not "That didn't work". Do this on the phone and the web.
   - Tests in core and in both apps.

5. **Tapping a push, made robust.** On iOS, `expo-notifications` also gives the raw APNs payload,
   in `request.trigger.payload` for a push trigger. Read `notice_id` and `kind` from
   `content.data` first and from `trigger.payload` if that has nothing, so the tap works whichever
   shape iOS delivers. Add Jest tests for both shapes.

6. **The sheet's Device row.** Your HOME-TESTS step 8 says the door request shows 'a Device row
   ("This iPhone")'. For the front-door request, Device must be "Front door lock" and Action
   "Lock". "This iPhone" belongs only in "Signed by", or as the Device on an `add_device`
   approval.
   - Check the code and the test against that, and fix whichever is wrong.
   - Correct the HOME-TESTS wording.

7. **The missing screenshots.** Tapping inside the app works in Maestro. Only tapping a
   notification didn't.
   - Seed the fake core with a waiting approval and a registered phone.
   - Capture:
     - the sheet;
     - approved;
     - rejected;
     - the Simulator refusal;
     - offline with a queued message;
     - This iPhone with the device list.
   - Retake the 8 old screenshots without the dev menu gear.
   - Commit them all to `docs/design/built/`.

8. **The fast failure shows the orb.** Assert in Jest that a request failing in under 100 ms still
   renders the orb, and then its failed state. Last session showed the message, but not the orb.

9. **Development routes stay off in production.** Add a test that `/v1/dev/sign-in` and
   `/v1/dev/users` answer 404 when `YETI_DEV_LOGIN` is not true. If a test already covers it,
   name it.

10. **"Address" in prompt 26.** That meant how YETI addresses me ("YETI calls you"), so A5 is
    done. In one line, say where the commute's starting point comes from (I expect the Home
    Assistant Home zone).

## Part B: close milestone 12

Only when my home results show the milestone's "done when" holds:
- my iPhone chats with YETI;
- it approves a sensitive action with Face ID;
- the request shows the same steps as the web app;
- Part A passes.

Then:
1. Merge `m12-phone` into `main` with a normal merge. Never a force push.
2. Update `AGENTS.md` section 2 to "Done: milestones 0 and 2 to 12".
3. Write the `PROGRESS.md` entry closing milestone 12. Its "Still open" list has:
   - Android (the Kotlin module has never been compiled);
   - 60 fps measured on the iPhone;
   - the household install, which comes with milestone 13.

If my results are missing, or a done-when step failed, don't merge. Say which step blocks it.

Don't start milestone 12b. It gets its own prompt.

## The report

Follow `AGENTS.md` section 4 exactly. "For Claude" is the full diff text, pasted into the reply. Not
a path, and not "shown above in the tool output". I can't see your tool output or your `/tmp`:
only your reply reaches me.
