# Plan: 12b session 6 (prompt 42)

Start commit: `acdfa7c`. Prompt: `42-m12b-s6-hold-to-talk.md`.

## Part A

- [ ] A1 Engine shapes (`wardrobe-engine-api.md`, "Exact shapes"): fake serves them; adapter reads
  `candidate.product.name`, `outfit.collage`, uppercase verdicts (`BUY_ONLY_IF` + `condition`).
  Test: allowed key sets per response; `collage: null` beside a collage.
- [ ] A2 Q67 B: `BuyCheck` passes the web taint rule only when its `url` is in this turn's message.
- [ ] A3 Q68 B: every fact from a private conversation is stored `private`.
- [ ] A4 Q70 B: role change, grants, removal make an approval (as invites do); both apps say so.
- [ ] A5 `YETI_WEB_URL` required in production; `/openapi.json` and `/docs` only with dev login.
- [ ] A6 Purge renames the person to "a former member" in approvals, command log, invites. A name
  another current person also has is left alone (it is theirs too).
- [ ] A7 Discord: verdict buttons disable after a press; a lone photo from a non-owner is refused.
  Apps: test that Bought and Skipped are gone or disabled after a press. "Check again" reports failure.
- [ ] A8 `prompts/vision.md` and `evals/vision.yaml` lose wardrobe tagging. README: stop Simulator
  and dev servers before a cold test run (Jest is already at two workers).
- [ ] A9 Q65, Q66, Q69 ANSWERED (and 67, 68, 70); screenshots; home tests; commit; ponytail review.

## Part B (rules: PRD "Voice in everyone's app", App flows Chat row, prompt 42; TRD "Voice in the apps")

- [ ] B1 `models.py`: roles `yeti-stt`, `yeti-tts`; `Gateway.transcribe`, `speak`, `mapped` (asks the
  gateway's model list, so audio is never sent to an unmapped role). No retry, no fallback.
- [ ] B2 `yeti/voice_api.py`: `GET /v1/voice` `{listen, speak}`; `POST /v1/voice/transcribe` (multipart
  `audio`, `duration_ms`) → `{text, duration_ms}`; `POST /v1/voice/speak` `{text}` → audio.
  Any signed-in person, guest included. At most 60 s and 2 MB. The body is read into memory under the
  cap and parsed there (Starlette spools to disk above 1 MB): no file, no row, no log of audio or text.
- [ ] B3 `POST /v1/chat` takes `surface: "voice"` from the apps: the turn's channel is `voice`, so it
  gets the spoken summary. Permissions and data classes are unchanged.
- [ ] B4 Tests: nothing on disk or in the database; unmapped sends nothing; `dev/litellm.yaml` maps
  neither role and names no fallback for them; "approve" by voice leaves a pending approval pending.
- [ ] B5 Phone: `expo-audio` (new dependency: records and plays), permission string, hold to talk,
  drag away cancels, tap to start/stop with VoiceOver or the "tap to talk" setting, orb states, mic
  mark, spoken reply with tap to stop. Jest with a mocked recorder; Maestro with fake STT.
- [ ] B6 Web: the same with `MediaRecorder`; plain message when refused or unsupported.
- [ ] B7 Mutation check, screenshots, HOME-TESTS 2.22 (2.20 and 2.21 are taken), PROGRESS, review.

## Spec changes to report
TRD names `POST /v1/voice/turn`; the prompt (later, so it wins) splits it into transcribe and speak.
