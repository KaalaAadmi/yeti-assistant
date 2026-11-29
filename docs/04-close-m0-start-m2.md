# Session prompt: close milestone 0, start milestone 2

Start the session as `AGENTS.md` section 4 says: `git pull`, then read `AGENTS.md`,
`docs/QUESTIONS.md` and the last entry of `docs/PROGRESS.md`. Milestone 0 is built on
`m0-foundations` (HEAD `118f753` or later). This prompt has three parts. Do them in order.

## My work-laptop test results

<!-- Arnav: paste your results for PROGRESS.md "Test at work", steps 1 to 7, here.
     For each step write "pass", or what went wrong and the exact error. -->

## Part A: close milestone 0 (small commits on `m0-foundations`)

1. **Check that Q14 to Q17 are in the code, each with a test.** Your last report covered step 7 only.
   - `BW_SERVER` must be `https://`: no exception for localhost.
   - `BW_CA_CERT` is passed to `bw` as `NODE_EXTRA_CA_CERTS`.
   - The gateway reads `master_key: os.environ/LITELLM_MASTER_KEY`.
   - `LITELLM_API_KEY` is required only when `YETI_ENV=development`. In production it comes from the vault item `litellm`.
   - In production, `CONNECTORS_LIVE`, `DEV_EMAIL_TO` and `YETI_DEV_LOGIN` are ignored, with one warning at start-up.
   Add whatever is missing.
2. **Fix any failures** from my results above. If a fix is bigger than a small change, say so and ask before doing it.
3. **`docs/QUESTIONS.md` Q8:** delete "`bw` may use plain http only for localhost". Q14 replaced it.
4. **`docs/03-foundations.md`:** add one line at the top: "Done (milestone 0). Where this file and
   QUESTIONS.md disagree, QUESTIONS.md wins (Q10: chat streams SSE; Q13: the dev seed is code, not a
   migration)." Leave the rest of the file as it is.
5. **`AGENTS.md` section 2, "Where things stand":**
   - Milestone 0 is done. Next is milestone 2.
   - The home laptop's LiteLLM is the box's gateway at `http://homelab:4000`, using the `yeti-dev` key.
   - Under milestone 1 in section 3, add: "A check Arnav runs at home. It does not block milestone 2.
     Record his result in PROGRESS.md when he reports it."
6. **Spec files:** I've replaced `docs/Connectors and API.md` and `docs/Data model.md`. Your last
   "Spec changes to make" list is now covered:
   - `turns.used_fake_data` is in the data model.
   - IDs are uuid4 for now.
   - Migrations use dbmate.
   - The settings table has the home laptop on the box's gateway.
   Also keep these as they are: guest conversations with `user_id = NULL`, the plain Next.js web app
   with the generated client, the pgvector source build, and bot conversations held in memory until
   milestone 3.
7. **Merge:** when every step in my results above passes, merge `m0-foundations` into `main`. If any
   step fails, fix it first and tell me what to re-run. Don't merge until then.

## Part B: milestone 2, permissions, approvals and the command log

Branch `m2-permissions` from `main` after the merge. "Done when" is in `AGENTS.md` section 3. The
rules are in the spec: the PRD's role table and "Who approves what", and the data model's approvals,
`tool_calls` and "People, approvals…" blocks. Write the plan first: tables, migrations, endpoints,
screens and tests. Then build it.

Points to keep:
- **Every tool call goes through one policy check:** person, role, tool risk (`read`, `write`,
  `sensitive`, `forbidden`) and data owner. Nothing calls a connector around it. `forbidden` never
  runs, approval or not.
- **`NeedsApproval` becomes an `approvals` row** holding the exact server, tool and inputs. After
  approval the stored action runs exactly once, even with a double tap, a retry or a restart. Use the
  `Idempotency-Key` rule in the TRD. Approvals expire.
- **The approver is the data owner** ("Who approves what"), never automatically the asker. Arnav can
  grant one category to someone. Discord, chat and voice never approve. Discord shows "waiting for
  approval" and nothing more.
- **In development, the web app approves with a passkey (WebAuthn).** `http://localhost:3000` counts
  as a secure context. The phone's device key comes in milestone 12, so leave a clear seam for it.
- **Command log:** every turn and tool call is written, including denied ones and the
  `pending_approval` result. `GET /v1/history` shows a person their own entries. Arnav sees everyone's.
- **People screen (Arnav only):** add and remove people, change roles, grant and withdraw approval
  rights.
- **New tables in this milestone's migration:** `house_settings`, owner-only, with
  `email.require_approval` moving there (Q3), and the `email_log.approval_id → approvals` foreign
  key (Q5).
- **Replace the ponytail rules with the real permissions:** "guest gets no tools" and "own
  conversations only". The tests for those cases must still pass.
- **Tests, at least these:**
  - a flatmate can't do an owner-only action;
  - a sensitive action waits for the right person and runs once after approval;
  - a second approval does nothing;
  - a rejected or expired approval never runs;
  - Discord can't approve;
  - every step shows in the log;
  - one person can't see another's history.

End the session with the 8-part report. Under "To test at home", include approving from the web app
on the personal laptop.
