# Session prompt: close milestone 2, start milestone 3

Start the session as `AGENTS.md` section 4 says: `git pull`, then read `AGENTS.md`,
`docs/QUESTIONS.md` and the last entry of `docs/PROGRESS.md`. I've re-exported the spec, so read the
current files in `docs/`. Milestone 2 is on `m2-permissions` and isn't merged yet. This prompt has
three parts. Do them in order.

## My work-laptop test results for milestone 2

<!-- Arnav: paste your results for PROGRESS.md "Milestone 2 → Test at work", steps 1 to 3.
     For each step write "pass", or what went wrong and the exact error. -->
Step 1: Pass
Step 2: Pass
Step 3: Pass

## Part A: answers to Q18 to Q20, and fixes (on `m2-permissions`)

The spec now answers all three questions. Mark them ANSWERED in `docs/QUESTIONS.md` with these
answers, then change the code to match.

1. **Q18, locks and alarms.** The answer depends on which way the action goes (PRD, "Who approves
   what"):
   - **Forbidden:** unlocking doors or the car, opening the garage, disarming an alarm. YETI refuses,
     and no approval can change that.
   - **Sensitive, `shared_house`:** locking doors, closing the garage, arming the alarm. These are
     approved by Arnav or by someone he has granted that area to.

   Write this as a rule on the Home Assistant entity's domain plus the service being called
   (`lock.unlock` vs `lock.lock`, `cover.open_cover` vs `cover.close_cover` on a garage,
   `alarm_control_panel.alarm_disarm` vs `alarm_arm_*`). Don't key it on the tool name. Test both
   directions for every pair.

   Also update the `AGENTS.md` section 5 line "Locks, alarms, doors and garages are refused without
   an approval" to say exactly this split.
2. **Q19, approval categories and grants.** See the PRD paragraph under "Who approves what" and the
   Data model's `approval_grants` block.
   - **Grants are areas of the shared house:** `shared_calendar`, `shared_lists`, `shared_notes`,
     `house_routines`, `house_devices`. `arnav`, `homelab` and `people` are never granted.
   - **Fix the code.** It makes `homelab` grantable today.
   - **An approval with `category = shared_house` carries its `area`** (the new `approvals.area`
     column), and a grant covers only that area. Home Assistant device actions are `house_devices`.
   - **People screen:** grant and withdraw those five areas only.
   - **Email** (now in the Connectors spec): approved by the asker when they email only themselves
     (`own`), and by Arnav for anyone else (`homelab`).
   - **`house_settings` writes** stay for later. When they come, each change is a `homelab`
     approval.
3. **Q20, idempotency keys.** Postgres, as built. The TRD and Data model now say so.
4. **`approvals.outcome`** (`ran`, `failed`, `interrupted`) is in the Data model. Add the start-up
   sweep:
   - An approval that was claimed but never finished is marked `interrupted` and is never run again.
   - The person who asked is told the next time they talk to YETI: "That didn't run; ask again if you
     still want it."
   - Test it.
5. **Expiry notice.** Check that after an approval expires, YETI says so the next time that person
   talks to it (App flows, approvals step 5). If it doesn't, add it with a test.
6. **Fix any failures** in my results above.
7. **Merge `m2-permissions` into `main`** once my steps pass and this part's tests are green. Then
   tick milestone 2 in PROGRESS.md.

## Part B: milestone 3, live request status (branch `m3-live-status` from `main`)

"Done when" is in `AGENTS.md` section 3. Read the spec in full first:
- the `WS /v1/events` event table in "Connectors and API";
- `turns.status` and `agent_runs` in "Data model";
- the request-status flow and the orbs in "App flows";
- the TRD's notes on request status and Valkey.

Write the plan first, then build it.

Points to keep:
- **One stream per signed-in person.** Each person gets only their own events. Arnav's app also
  gets `presence.changed`, `budget.changed` and `alert.received`, which are owner-only. Test that
  one person never receives another's events.
- **Core gets a Valkey client** (the `valkey` package): pub/sub fans events out to the open sockets,
  so several core processes work. Tests use a fake, with no network.
  - Move the passkey registration challenge (the `ponytail:` in-memory one) to Valkey with a 5-minute
    TTL.
  - Idempotency keys stay in Postgres (Q20).
- **Signing in to the socket.** A browser can't set the `X-Dev-User` header on a WebSocket. Use a
  short-lived, single-use ticket from an authenticated `POST`, or the same cookie the web app
  already uses. Pick one, say which, and make it work the same way with Authentik tokens later.
- **Status changes:** `queued → thinking → searching / using_tools → waiting_approval → writing →
  done / failed`.
  - Each one is written to `turns.status` and sent as `request.status`.
  - Sub-agent steps go in `agent_runs`, sent as `agent.status` with the model that answered. There's
    only the main agent for now, but build the shape.
  - Approval events (`approval.created`, `approval.decided`) go out on the same stream.
- **The chat SSE stays as it is,** so nothing breaks.
- **Reconnects:** a socket that drops and reconnects gets the current state of anything still
  running, not a replay of everything.
- **Web app:** one orb per request and one row per sub-agent, as App flows describes, updating live.
- **Discord:** one message per request, edited as the status changes, at most about once a second
  (Discord rate-limits edits). The final answer replaces the status. A private answer still goes by
  DM only, and the channel message never shows private details.
- **Testing a slow request:** add a development-only fake tool delay, set in `.env` (for example
  `FAKE_TOOL_DELAY_MS`), so the steps can be watched. It's ignored in production.
- **Tests, at least these:**
  - the status order for a normal turn, a turn with a tool, a turn waiting for approval and a
    failed turn;
  - no cross-person events;
  - the reconnect gets current state;
  - the Discord edit throttle;
  - the private-in-DM rule while status is shown.

End the session with the 8-part report. Under "To test at home", include watching a slow request in
the web app and in Base Camp at the same time.
