# Session prompt: prompt 42's loose ends, close milestone 12b, and plan milestone 13

## Start

1. `git pull` on `m12b-parity`. Record the starting commit.
2. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md`;
   - the last entry of `docs/PROGRESS.md`;
   - `docs/31-m12b-plan.md`;
   - `docs/design/DESIGN.md` section 11;
   - `docs/wardrobe-engine-api.md`, which has two new sections.
3. Tailscale is off. Nothing answers on `localhost:4000` but the dev LiteLLM.

Arnav has re-exported the spec:
- the voice routes as built, with their limits;
- `YETI_WEB_URL` required in production;
- the roadmap's 12b line, which now says all six sessions are built.

Prompt 42 was very good. The advisor's catch, that an app can't know a person is alone, was the
important one.

## Part A: prompt 42's loose ends

1. **Q72, a real bug.** YETI sends `POST /outfits` a body of `{request, weather, source}`. The
   Engine's `OutfitRequest` takes
   `{occasion, location, when, date, start, end, collages, source}`, with `occasion` required,
   and fetches its own weather. Against the real Engine, every outfit request would get a 422.
   The fake hid it because it accepts anything.
   - Fix the adapter to send the documented body.
   - Make the fake reject a body without `occasion`, and ignore unknown fields exactly as
     FastAPI does.
   - `request` in `GET /outfit-sets` is the resolved object shown in the file. Show its
     `occasion` and `window`.
   - Add a test that would have caught this: the fake's request models come from the file's
     shapes.
   - Mark Q72 ANSWERED.
2. **Q71: B.** Undoing a removal waits for Arnav's approval, like the removal. Test it.
3. **Q73: keep it as built.** Other people's conversation titles and memories are theirs, and
   not changed. Mark it ANSWERED.
4. **Q74: yes.** Change YETI's `prompts/private.md` (YETI's own role prompt, which you may
   edit), so an **app** voice turn writes the full private answer on screen. It is never spoken,
   which the apps already enforce. The "sent to your phone" line stays only for a speaker or
   Voice PE turn, which is Phase 2.
   - Update the prompt's eval.
   - Test that an app voice turn on `yeti-private` gets the full answer in text.
   - Mark Q74 ANSWERED.
5. **The 60-second limit is enforced only by the app.** The phone and web record at a fixed,
   stated bitrate, mono. Set core's byte cap from that bitrate, for 60 seconds plus a small
   margin, instead of a flat 2 MB, so a long recording can't get through. Keep `duration_ms`
   as information only. Write the bitrate and the cap in the spec change list.
6. **The voice name.** "alloy" is an OpenAI voice name, and Kokoro's voices are named
   differently. Make it a `YETI_TTS_VOICE` setting, empty by default, so LiteLLM's mapping
   decides. Never hard-code a voice.

Commit, then run Ponytail's review on Part A's diff.

## Part B: close milestone 12b

12b's "done when" is that every P0 feature in `DESIGN.md` section 11 works in both apps.

1. Go through section 11 row by row. For each P0 row, give:
   - **status:** built in both apps, built in one, or not built;
   - **evidence:** test names and the screenshot;
   - the home test that proves it for real.

   Put this table in `PROGRESS.md`.
2. "Not proven against real services" is expected and does not block. That's the home run.
   What blocks:
   - a P0 feature missing from an app;
   - a P0 row with no test.
3. **If nothing blocks:** merge `m12b-parity` into `main` with `git merge --no-ff m12b-parity`
   (never a force push), run every suite on `main`, and push `main`. Tick 12b in the
   `AGENTS.md` milestone list.
4. **If something blocks:** don't merge. List the blockers and stop Part B.

## Part C: plan milestone 13 (plan only, no code)

Milestone 13 is "Production on the box":
- the `yeti` compose project: core, worker, `yeti-valkey`, Hindsight on `yeti-private`;
- Authentik sign-in replacing the dev login;
- the web app behind Caddy;
- backups of the `yeti` and `hindsight` databases;
- every home test passed.

It is the riskiest milestone, so its plan is reviewed before any code.

Write `docs/m13-plan.md` from the TRD and Connectors and API. Cite the section for each rule,
and add a question with a recommendation wherever the spec is silent or contradicts itself.

The plan covers:
- **Sessions:** small enough to review one at a time, in order, each with its "done when".
- **What only Arnav can do at home:** deploying on the box, Authentik's OpenID application,
  Caddy, the tunnel hostname, Vaultwarden items, the EAS internal iPhone build, and the
  home-test run order. Keep these separate from what you build and test here against fakes.
- **Sign-in:** OpenID Connect with PKCE on the web and the phone.
  - Short-lived tokens refreshed in the background (TRD).
  - The dev login exists only in dev, and core refuses to start in production with it on.
  - Device registration after the first sign-in.
  - How it's tested here without a real Authentik, for example a local test identity
    provider.
- **Account lifecycle without Authentik admin access.** `AGENTS.md` forbids that access, and
  the TRD's "Removing someone" disables the Authentik account. Say how this is reconciled:
  YETI refuses the token of a removed person on its own, and Arnav disables the account in
  Authentik. Make it a question if the spec wants more.
- **Network:**
  - owner and admin routes accept Tailscale addresses only (TRD);
  - the tunnel hostname serves only the household API, rate-limited;
  - core and the worker join the K8 Plus `homelab` network to reach the Wardrobe Engine
    (Q66);
  - no published ports beyond what the TRD lists.
- **Secrets and settings:** everything from Vaultwarden. Production start-up checks:
  `YETI_WEB_URL`, the dev login off, `CONNECTORS_LIVE` and the role mappings, local speech
  roles with no fallback.
- **Hindsight:** per-person banks plus `house`, `yeti-private` only, locked down (TRD), and
  how it replaces `user_memories` without losing what exists.
- **Backups:** the `yeti` and `hindsight` databases through Backrest, with a test restore.
- **The end-to-end home run:** the order of `HOME-TESTS.md` Parts 1 to 3, and what each step
  needs deployed first.

Stop after the plan. Don't start milestone 13 code. Create no `m13` branch yet.

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:
- the checks;
- Part A, with test names;
- the section 11 table;
- whether 12b was merged, with the `main` commit;
- the plan's sessions, in short, and its new questions;
- the Ponytail result;
- the attribution check;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md docs/m13-plan.md`,
  pasted in full.
