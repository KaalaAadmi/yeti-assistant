# Session prompt: prompt 40's loose ends, then 12b session 6, hold to talk in both apps

Run this after prompt 40 has finished and been reviewed.

## Start

1. `git pull` on `m12b-parity`. Record the starting commit.
2. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md`;
   - the last entry of `docs/PROGRESS.md`;
   - the PRD row "Voice in everyone's app" and the App flows chat row (text or push-to-talk);
   - the chat designs in `docs/design/` (the mic button).
3. Tailscale is off. Nothing answers on `localhost:4000` but the dev LiteLLM.

Arnav has moved hold-to-talk into Phase 0, as 12b session 6. The PRD row now says hold to talk is
built now, and the spoken reply comes when a local voice is mapped.

Prompt 40's report was strong. It found a real hole (owner-only screens readable behind a path
prefix), kept every pipe honest, and ran Ponytail per part. Part A closes what it left. Part B
is the voice.

## Part A: prompt 40's loose ends

1. **The Engine's real shapes (Q65).** `docs/wardrobe-engine-api.md` now has an "Exact shapes"
   section, read from the Engine's `yeti-routes` code (up to `2e6bac3`). Check the adapter and
   the fake against it, especially:
   - each outfit has its own **`item_ids`** and **`collage`** (a URL or `null`). Read only
     `outfit.collage`, never a position in the top-level `collages[]`. Test an outfit with
     `collage: null` beside one that has a collage;
   - the product name is **`candidate.product.name`**. Show "This item" when it is missing;
   - `GET /outfit-sets` and `GET /buy-checks` come wrapped, as `{"sets": [...]}` and
     `{"checks": [...]}`, and the second opinion is nested under `review`.

   Fix the adapter and the fake to match the file. Add a test that fails if the fake serves a
   field the file doesn't list. Mark Q65 ANSWERED.
2. **Q67: B, for `BuyCheck` only.** A buy-check is allowed after a web read only when its
   link appears in Arnav's own message in this turn. A link that came from a page, a tool
   result or memory is still refused. `LogWorn` keeps the taint rule in chat: the Wore this
   button never goes through the model, so nothing is lost. Tests:
   - his own link passes;
   - a link that came out of a fetched page is refused.
3. **Q68: B.** Anything the memory summariser takes from a private turn is stored as
   `private`, whatever tag it suggests. Test it.
4. **Q69: A** (no key entry; the TRD now says so). **Q66: A** (production YETI joins the
   `homelab` network; milestone 13). Mark both ANSWERED.
5. **Q70: B.** Role changes, grants and removing someone wait for Arnav's approval on his
   device, like invites. Apply it to both apps, and test each one, refused without the signed
   approval. Update the affected home tests.
6. **From the "still open" list:**
   - **`YETI_WEB_URL` in production:** core refuses to start in production without it, with a
     clear message. No localhost fallback outside dev.
   - **`/openapi.json` and `/docs`:** served only while dev login is on. In production they
     answer 404. Test both.
   - **A removed person's name:** when a removed person's data is deleted after the 7 days,
     their name in approvals, command-log text and invites becomes "a former member". Test
     it.
   - **Bought and Skipped** are disabled after one press, in both apps and on Discord.
   - **A photo sent alone by DM** from anyone but Arnav gets "I can't look at photos here."
     It is never framed as "Should I buy this?". Test it.
   - **"Check again"** says when the reload failed.
   - **YETI's own `prompts/vision.md`** (YETI's role prompt, not the Engine's): remove the
     wardrobe tagging from it. YETI tags no clothes.
7. **Screenshots:**
   - delete `docs/design/built/m12b-wardrobe-add.png` and `web-wardrobe-add.png`. That form
     is gone;
   - retake `web-wardrobe.png` and `m12b-wardrobe.png`, and check they show no "Add an item"
     button, camera or photo form, only the Immich hint and "New from Immich";
   - commit a screenshot of a "New from Immich" card, with its cut-out, Use the photo instead
     and Cut out again.
8. **The 8 GB Mac.** Keep Jest at two workers in the config. Write in the README's "Arnav's
   Mac" section to stop the Simulator and dev servers before a cold test run.

Commit Part A, run Ponytail's review on its diff, then start Part B.

## Part B: hold to talk

Write the plan first, with the steps below and where the spec says each rule.

1. **Speech to text, local only.**
   - Add a `yeti-stt` LiteLLM role. Core sends audio to it through LiteLLM's
     audio-transcriptions route.
   - `yeti-stt` must be a local model with no cloud fallback, like `yeti-private`. In dev it is
     unmapped, and the tests use a fake.
   - When it isn't mapped, the mic button says "Voice isn't set up here", and no audio goes
     anywhere else. Test it.
2. **Core: `POST /v1/voice/transcribe`** (multipart audio):
   - **The answer:** `{text, duration_ms}`. Pick limits and put them in the spec: a hold of at
     most 60 s and a size cap, with a clear error beyond them.
   - **The audio:** it is transcribed and thrown away, never stored or logged. Test that
     nothing is left on disk or in the database.
   - **Who can use it:** anyone signed in, including a guest. What they then ask still goes
     through their own permissions.
   - **Privacy:** the transcript is just the person's message. It goes through
     `POST /v1/chat` as usual, with the surface marked `voice`, and gets its data class there.
3. **Core: `POST /v1/voice/speak`** (`{text}`, returning audio) through a `yeti-tts` role,
   local only.
   - Unmapped in dev, so the apps show the reply as text only.
   - Build and test the path with a fake. Speaking is off when the role isn't mapped.
4. **Voice never approves.** A voice turn that says "approve", "yes, unlock it" and so on
   approves nothing. Approvals still need the passkey or the phone key. Test it with a pending
   approval.
5. **The phone (Expo):**
   - **Recording:** `expo-audio`, with one microphone permission string: "YETI listens only
     while you hold the mic button."
   - **The interaction:** press and hold the mic in Chat to record, and release to send. A
     drag away cancels.
   - **Accessibility:** with VoiceOver on, or in a "tap to talk" setting, one tap starts and
     one tap stops.
   - **The orb:** listening, then thinking, using the existing states.
   - **The message:** the transcript appears as your message before the reply streams, marked
     with a small mic.
   - **Spoken reply:** when speaking is on, the reply plays, and a tap stops it.
   - Rebuild the dev client, which has a new native module.
6. **The web:** the same, with `MediaRecorder`, in a browser that supports it. Show a plain
   message when the browser refuses the microphone.
7. **Both apps:**
   - tests for the record, cancel, send and error paths, with the recorder mocked;
   - a mutation check;
   - screenshots (holding, transcribing, the transcript in the thread);
   - Maestro for the phone flow, with the fake STT.
8. **HOME-TESTS:** add 2.20, "Hold to talk".
   - map `yeti-stt` to the box's speech model, check it has no fallback, and talk from the
     iPhone at home and away;
   - check the LiteLLM log shows only `yeti-stt`;
   - try a guest;
   - say "approve" with a pending approval and expect nothing approved;
   - with `yeti-tts` mapped, expect the reply spoken.

## How to work

`AGENTS.md` section 4 holds:
- Superpowers: plan, test-driven-development, one reviewer per part, verification;
- Ponytail's review on each part's diff;
- `set -o pipefail` on every test run.

Consult the advisor after the plan, before the audio-handling code, on a repeated failure, and
before the report.

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:
- the check numbers;
- Part A, item by item, with test names;
- the Part B table (screen or route, status, tests, screenshot, differences with reasons);
- the privacy tests (no audio stored, local-only routing, voice never approves);
- the Ponytail review results;
- the attribution check;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md`,
  pasted in full.
