# Technical design

## Architecture at a glance

_Diagram: The K8 Plus runs the house and YETI; the AI box adds model power (YETI architecture · 2 boxes, 3 ways in)_

- Voice PE in the room · Hey Yeti, mic and speaker
- YETI apps · iOS, Android, web, laptop
- Discord, Open WebUI · chat fallbacks
- K8 Plus · always on, runs the house
  - Home Assistant · voice: STT, voice ID, TTS
  - YETI core (highlighted) · agent, policy, routines, log
  - Vault sync · CouchDB + LiveSync bridge
  - Shared Postgres + Valkey · log, memory index, state
  - MCP tool servers · home, notes, web, browser...
  - LiteLLM + OmniRoute · local first, cloud fallback
- MS-S1 Max · models and isolated work
  - Immich ML · faces, photo search
  - Coding sandbox · one container per job
  - ComfyUI · image and video jobs
  - llama-swap · all model roles
- Voice PE in the room → Home Assistant
- YETI apps → YETI core
- Discord, Open WebUI → YETI core
- Home Assistant → YETI core
- YETI core → Vault sync
- YETI core → MCP tool servers
- YETI core → Shared Postgres + Valkey
- YETI core → LiteLLM + OmniRoute
- LiteLLM + OmniRoute → llama-swap

Every request lands in YETI core on the K8 Plus. It reads and writes the vault and its database there, calls tools through MCP servers, and asks LiteLLM for a model role; LiteLLM sends that to the AI box's llama-swap, or to free and then capped cloud models until the AI box arrives.

## Deployment: which box runs what

The K8 Plus runs everything the house depends on, including YETI itself, speech and the embedding model, so lights, routines, voice and memory search keep working while the AI box reboots. The AI box runs only the heavy models and the isolated workloads.

| Box                                            | Runs                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | Why there                                                            |
| ---------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| K8 Plus (Dublin, Ubuntu Server 26.04, 32GB)    | YETI core, its workers, Valkey; the shared Postgres 17 + pgvector (one database per app); LiteLLM and OmniRoute; speech-to-text (Parakeet), voiceprints (ECAPA), voice (Kokoro); embeddings (Qwen3-Embedding-0.6B) and the small private model while waiting for the AI box; Home Assistant stack; Caddy, AdGuard; media stack; monitoring; Glance; Authentik; cloudflared; Nextcloud; Firefly; Immich server with its own database; CouchDB + livesync-bridge; Miniflux; SearXNG; Backrest; YETI's browser (fenced network); SuggestArr, Boxarr, Blockbusterr, Chaptarr + Audiobookshelf, Tdarr; Sherpa and yeti-discord (the two Discord bots); Paperless-ngx; Mealie | Always on, low power, unaffected by GPU driver updates               |
| MS-S1 Max (Dublin, Ubuntu Server 26.04, 128GB) | llama-swap: fast, deep, coder, writer, vision and private models; ComfyUI for image and video jobs; Immich machine learning (larger CLIP model); the coding sandbox and app previews; the models ShotListed uses (ShotListed itself runs on the K8 Plus, with photos from Immich)                                                                                                                                                                                                                                                                                                                                                                                       | GPU and memory; risky workloads kept off the box that runs the house |
| Free cloud (until the AI box arrives)          | Groq (`yeti-fast`), OpenRouter free (`yeti-deep`), Gemini free (`yeti-backup`), and OmniRoute's API-key providers (Cerebras, NVIDIA NIM, Cloudflare) as extra free capacity                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | Free; test data only                                                 |
| Paid cloud (capped)                            | OpenRouter models (DeepSeek V4-Flash as the cheap default), Claude via OpenRouter                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | Fallback when local models fail; €20 a month                         |

The K8 Plus also runs a small private model (Qwen3 4B) on its processor. Until the AI box is running, it handles health, money and private notes, so they never go to a free cloud model. Once the AI box is running, it stays as the private role's fallback when the AI box is down. The AI box arrived on 8 Dec 2026; its setup is in the separate "YETI AI Box Setup Runbook" doc. It talks to the K8 Plus only over Tailscale, with an access rule letting tag:k8plus reach llama-swap (8080) and Immich ML (3003), so nothing on it answers on the LAN.

## Tech stack

| Layer                 | Choice                                                                                                                           |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| Core service          | Python 3.13, FastAPI, Pydantic AI, uv                                                                                            |
| Jobs and routines     | Procrastinate (job queue and scheduler on Postgres)                                                                              |
| Database              | Shared Postgres 17 + pgvector on the K8 Plus; YETI uses its own database and login                                               |
| Fast state and events | Valkey (presence, wake state, pub/sub to the apps)                                                                               |
| Model gateway         | LiteLLM (official Docker image, pinned by digest), one virtual key per caller with its own budget                                |
| Model server          | llama.cpp + llama-swap (Vulkan and ROCm builds)                                                                                  |
| Tools                 | MCP servers (Python, FastMCP), called through YETI's policy layer                                                                |
| Voice                 | Home Assistant Assist pipeline, Wyoming protocol, Parakeet TDT 0.6B v3 (ONNX), ECAPA-TDNN voiceprints, Kokoro 82M, microWakeWord |
| Web                   | SearXNG, page reader, Chromium + Playwright MCP, noVNC live view                                                                 |
| Mobile apps           | Expo (React Native), iOS and Android, Expo Router                                                                                |
| Web app               | Next.js (standalone Docker build), served through Caddy                                                                          |
| Laptop app            | Electron, menu-bar app                                                                                                           |
| Shared client         | TypeScript client generated from YETI's OpenAPI spec                                                                             |
| Sign-in               | Authentik (OpenID Connect) for every app user                                                                                    |
| Push notifications    | Direct to Apple (APNs) and Google (FCM), content-free payloads                                                                   |
| Monitoring            | Prometheus metrics from YETI, Grafana dashboards, LiteLLM spend reports                                                          |
| CI                    | GitHub Actions: lint, tests, image builds; deploy over Tailscale                                                                 |
| Request status UI     | thinking-orbs (React DOM, MIT) in the web and laptop apps; in the Expo app through DOM components ('use dom')                    |
| Image and video       | ComfyUI on the AI box: FLUX.1-dev for images, Wan 2.2 for short clips, run as queued jobs                                        |

## YETI core

One Python service with separate worker processes. Every request, whatever channel it arrives on, goes through the same steps:

1. **Ingress.** Adapters turn each channel into one `Turn` object: voice (from Home Assistant), the app API (REST + WebSocket), the Discord bot, an OpenAI-compatible endpoint for Open WebUI, and webhooks (Home Assistant events, Grafana alerts, iOS Shortcuts).
2. **Identity.** Works out who is asking and how sure YETI is: the Authentik token for apps, the voiceprint match for voice (with confidence), the Discord user ID for Discord. Also attaches the room and whether Arnav is alone.
3. **Context.** Builds the prompt: the personality, the person's profile and permission level, the time and room, recent conversation, relevant memories (search over the vault index), and the names and one-line descriptions of available skills.
4. **Agent loop.** A Pydantic AI agent runs with only the tools this person is allowed. It uses `yeti-fast` by default and hands over to `yeti-deep` when the planner flags a multi-step or hard task. A request that splits into independent parts runs as parallel sub-agents (see below).
5. **Policy check on every tool call.** Each tool has a risk level: `read`, `write`, `sensitive` or `forbidden`. `Sensitive` calls pause the turn and create an approval request in the app; `forbidden` calls are refused. Paused turns are stored, so an approval can arrive minutes later.
6. **Execute.** The tool call goes to the right MCP server; inputs, outputs, duration and result are written to the command log.
7. **Respond.** A short spoken reply for voice, a richer message for the apps. If the reply holds private data and Arnav isn't alone, the spoken reply becomes "Sent to your phone, sir."

**Workers** (Procrastinate queues on Postgres):

- `routines`: scheduled and event-driven routines (morning brief, night-before check-in, Sunday spending note, birthday reminders).
- `long`: coding jobs, browsing tasks and deep research, each with a time and cost cap.
- `index`: re-indexes vault notes when they change and checks for conflicting memories.
- `eval`: the nightly test set.
- `summarise`: closes idle conversations, writes their summaries and files new memories (see Conversations and memory).

**Routines engine.** The wake and office-day logic are explicit state machines (see App flows), driven by Home Assistant events over its WebSocket API. Their state lives in Valkey and is mirrored to Postgres for history.

## Parallel sub-agents

The planner splits a request into independent parts and runs each part as a sub-agent at the same time; the main agent merges the results. "Plan my week" runs calendar, commute, weather and gym as four sub-agents instead of one long chain.

- **Scope.** Each sub-agent gets only the tools, data class and budget its part needs, never more than the person who asked is allowed.
- **Local first.** Once the AI box is running, every agent and sub-agent asks for a local role. LiteLLM falls back to cloud only when the local call fails: an error, a timeout (30 s for interactive requests; background jobs wait), or a result that fails its checks twice. Private data never falls back. Until the AI box arrives, agents use the free cloud roles with test data.
- **Concurrency.** At most 4 sub-agents at once. Locally, `yeti-fast` runs 4 llama.cpp slots (`--parallel 4`), so 4 sub-agents share one loaded model. The on-demand roles (deep, coder, writer) share the one large memory slot, so their sub-agents queue rather than load together. On free tiers, 4 keeps within Groq's 30 requests a minute.
- **Short and long.** A sub-agent that finishes within the request runs inline; anything longer becomes a `long` job and reports back.
- **Results are data.** A sub-agent returns a summary that the main agent treats as untrusted. Only the main agent can call a sensitive tool, and that still needs an approval.
- **Recorded.** Each run is a row in `agent_runs` (parent, role, model, tokens, cost, status) and shows in the request's status view.

## Request status

Every request has a live status that the apps show with a thinking-orbs indicator. The library is React DOM: the web and laptop apps use it directly, and the Expo app renders it inside a DOM component (`'use dom'`).

- **States:** queued, thinking, searching, using tools, waiting for approval, writing, done, failed. Each maps to one of the library's orb states.
- **Sub-agents:** each gets its own row and orb under the request.
- **Live updates:** `request.status` and `agent.status` events over the app's WebSocket; History shows the final status of every request.
- **Voice too:** a long voice request can be followed in the app.

## Discord: the YETI bot and Sherpa

The homelab Discord server has two bots with separate tokens: Sherpa for media requests (built; `apps/sherpa` in the homelab repo) and the YETI bot, a full YETI channel that works before the apps exist and stays as a fallback after.

|                     | Sherpa                                                                           | YETI bot                                                                                                                                                                                                     |
| ------------------- | -------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Job                 | Search and request all seven media kinds, "it's ready" posts, who asked for what | Talk to YETI: anything the app can do; approvals only as below                                                                                                                                               |
| Reads messages      | No: slash commands only, no Message Content intent                               | Yes: every channel it can see (Message Content intent)                                                                                                                                                       |
| Discord permissions | View Channels, Send Messages, Embed Links                                        | View Channels, Read Message History, Send Messages, Send Messages in Threads, Create Public Threads, Embed Links, Attach Files, Add Reactions. Never Administrator, Manage Server, Manage Roles, Kick or Ban |
| Talks to            | Seerr, Radarr, Sonarr, Lidarr, Chaptarr, Mylar3, Suwayomi                        | YETI core's app API only (REST + WebSocket), as an app would                                                                                                                                                 |
| Runs as             | `sherpa` stack on the K8 Plus                                                    | `yeti-discord` container on the K8 Plus                                                                                                                                                                      |

**Same API as the apps.** `yeti-discord` is a thin client of core's app API with a service token, passing the Discord user it speaks for. Testing YETI through Discord therefore tests what the iOS, web and laptop apps will call: request status arrives as edits to one message (thinking, then sub-agent steps, then the answer).

**When the YETI bot speaks.** Always when mentioned, replied to, sent a DM, or written to in `#yeti`. Elsewhere a cheap prefilter runs first: it drops bot messages, short chatter and muted channels, and sends only messages that look like a question YETI can answer to core's POST /v1/discord/triage (keyword and intent rules, then `yeti-fast` on what is left, at most 30 an hour; the bot itself holds no model key). It joins in only when confident, at most once per thread, with a short reply. "Not now, YETI" or a 🤫 reaction mutes it in that channel for an hour. Most messages never reach a model, which keeps free-tier limits safe.

**Who is asking.** A member links their Discord account once: `/link` shows the household's names, they pick theirs, and a link request appears in that person's YETI app (the web app until the phone apps ship). Once that person approves, the Discord ID is saved in `users.discord_id`. One request at a time per Discord account; three refusals block it. Until linked, a member gets guest permissions. Discord roles grant nothing in YETI: YETI's own per-person permissions decide, as in the app.

**Privacy.** Members are told when they join (pinned in `#welcome`) that YETI reads the server's channels. Messages are processed, not stored; only turns addressed to YETI go to the command log, as with any channel. `#yeti` is a shared channel: everyone in Household reads every question and answer there, and private threads don't help (the server owner and anyone with Manage Threads still sees them), so personal requests go by DM to the bot. A `private` answer (health, finance, private notes) is never posted in a shared channel: YETI answers in a DM to that person only. For that, each member turns on Base Camp → Privacy Settings → **Allow direct messages from server members**; without it Discord refuses the DM (error 50007), and YETI says in the channel that it couldn't send the answer and why, without the answer itself. YETI's history, DMs included, lives in its database on the box, which Arnav as the box's admin can technically read; members are told that too. Channels can be left out with `discord.ignore_channels`.

**Approvals.** Discord never approves anything. A risky action asked for in Discord goes to the approver's own device like any other (see Approvals): the web app until the phone apps ship, then the app. Discord shows only that it's waiting and, afterwards, the result.

**Media through Sherpa.** The `media` MCP server calls Sherpa's API (`/v1/search`, `/v1/request`, `/v1/requests`, `/v1/downloads`, `/v1/space`) with Sherpa's bearer token, naming who asked (`for: {discord_id, name}`), so YETI's requests are tracked like everyone else's. Sherpa holds every media app key and has no delete code; YETI holds only Sherpa's token.

## Model routing

YETI only ever asks LiteLLM for a role, so switching to local models, or to a new model, is a LiteLLM config change. Qwen4-35B-A3B (open weights, Apache-2.0, 4 December 2026) is now the planned main model on the AI box: one always-loaded model covers fast, private, vision and, if it wins their test sets, deep and coder, with reasoning effort set per role. Once the AI box arrives, local is the first choice for every role and cloud is the fallback.

| Role           | Used for                                                                                                                          | Now (free)                            | When the AI box arrives                                                                                                                                                      |
| -------------- | --------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `yeti-fast`    | Everyday chat, home commands, routines, most sub-agents                                                                           | Groq `gpt-oss-120b`                   | Qwen4-35B-A3B (official build), always loaded, thinking off; Qwen3.6-35B-A3B stays in llama-swap as the fallback if Qwen4 misses the voice speed test on the box             |
| `yeti-deep`    | Multi-step tasks and planning                                                                                                     | OpenRouter free models                | Qwen4-35B-A3B with thinking on (the same loaded model, so nothing to load); gpt-oss-120b on demand only if Qwen4 loses the planning test set                                 |
| `yeti-coder`   | Coding jobs in the sandbox, background only                                                                                       | OpenRouter free models                | Qwen4-35B-A3B (the same loaded model, about 40–65 tokens/s), Nanbeige4.3-33B or Qwen3.8-27B (dense, loaded on demand, about 10 tokens/s), whichever wins the coding test set |
| `yeti-writer`  | Long-form writing; no tools                                                                                                       | OpenRouter free models                | Mistral Small 3.2; an abliterated build is allowed here only, because this role has no tools                                                                                 |
| `yeti-backup`  | When a model fails or hits its limits                                                                                             | Gemini free tier, OmniRoute providers | Groq `gpt-oss-120b`, then capped paid cloud (DeepSeek V4-Flash via OpenRouter)                                                                                               |
| `yeti-private` | Anything with health, money, private notes or personal household notes                                                            | Qwen3 4B on the K8 Plus processor     | Qwen4-35B-A3B on the AI box (the same model as yeti-fast); never falls back to cloud                                                                                         |
| `yeti-vision`  | Browser screenshots, laptop screen awareness (wardrobe tagging is not YETI’s: the Wardrobe Engine does it on its own local route) | Gemini free, test images only         | Qwen4-35B-A3B itself (it reads images and video); Qwen3-VL 8B only if reading images is worse                                                                                |
| `yeti-embed`   | Memory and notes search                                                                                                           | Qwen3-Embedding-0.6B on the K8 Plus   | Same model, so no re-indexing                                                                                                                                                |

**Memory on the AI box.** The always-loaded set (Qwen4-35B-A3B at 4-bit with its n-gram table and vision file, about 37GB; embeddings; Immich ML; the context caches) takes about 55GB of the 128GB. A separate vision model is no longer loaded. Writer, FLUX.1-dev and Wan 2.2, plus gpt-oss-120b or a dense coder if they win their test sets, share the one remaining large slot and take turns; llama-swap and the ComfyUI queue unload one before loading the next. gpt-oss-120b (about 63GB) still fits there, with less room to spare. Images take tens of seconds to minutes; video clips take many minutes, so video runs overnight.

**Speed on the AI box.** Estimates for the MS-S1 Max (Strix Halo, 128GB) with llama.cpp on Vulkan, at 4-bit, from published Strix Halo measurements. Generation is how fast the reply comes out; prompt reading is how fast new input is taken in. Mixture-of-experts models are fast because only a few billion parameters work per token; dense models are limited by memory bandwidth.

| Role                        | Model                                                                        | Generation                                                                                               | Prompt reading                                                                 | Good for                                                    |
| --------------------------- | ---------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ | ----------------------------------------------------------- |
| `yeti-fast`, `yeti-private` | Qwen4-35B-A3B (about 4B active); Qwen3.6-35B-A3B as the fallback             | estimated 40–65 tokens/s; one early report of 45 tokens/s at 6-bit on Strix Halo (Qwen3.6: about 70–100) | not yet measured on this chip; expect slower than Qwen3.6's 600–2,100 tokens/s | Conversation: a spoken sentence takes a quarter of a second |
| `yeti-vision`               | Qwen4-35B-A3B itself; Qwen3-VL 8B only as the fallback                       | same as yeti-fast                                                                                        |                                                                                | Screens, pages                                              |
| `yeti-deep`                 | Qwen4-35B-A3B with thinking on                                               | same as yeti-fast; thinking adds seconds before the answer                                               |                                                                                | Planning; spoken only as a short summary                    |
| `yeti-deep` fallback        | gpt-oss-120b (5B active)                                                     | 31–55 tokens/s, measured                                                                                 | 340–1,150 tokens/s                                                             | Same                                                        |
| `yeti-writer`               | Mistral Small 3.2 24B (dense)                                                | about 12–15 tokens/s                                                                                     |                                                                                | Background writing                                          |
| `yeti-coder`                | Qwen4-35B-A3B (mixture of experts), or Nanbeige4.3-33B / Qwen3.8-27B (dense) | about 40–65 tokens/s for Qwen4; about 10 tokens/s for the dense ones                                     |                                                                                | Background coding                                           |

Sources: [strix-halo-llm-speeds](https://github.com/huppiflupp/strix-halo-llm-speeds), [Strix Halo guide](https://github.com/hogeheer499-commits/strix-halo-guide/blob/main/README.md), [datahardware.ai](https://datahardware.ai/blog/strix-halo-tokens-per-second-2026), [Qwen3.8-Flash-Next](https://raw.githubusercontent.com/QwenLM/Qwen3.8-Flash-Next/main/README.md).

Qwen4 sources: [Hugging Face announcement](https://huggingface.co/blog/qwen4), [Unsloth guide and quant tests](https://unsloth.ai/docs/models/qwen4), [Qwen4 vs Qwen3.6 on nine jobs](https://kingy.ai/blog/qwen4-35b-a3b-vs-qwen3-6-35b-a3b/), [Strix Halo report](https://news.ycombinator.com/item?id=50755448).

**Keeping conversation quick.** Generation speed is not the bottleneck for voice; reading a long prompt is. An uncached 4,000-token prompt costs 2–7 seconds before the first word. So:

- The personality and role prompts sit at the start of every call and stay in llama.cpp's prompt cache, so each turn only reads the new words (well under a second).
- Voice gets its own `yeti-fast` slot, so a sub-agent never makes the room wait.
- Thinking is off for voice; voice keeps a shorter history budget than the app.
- Replies stream to Kokoro sentence by sentence, so YETI starts speaking after the first sentence.
- When a request needs `yeti-deep`, YETI says "Give me a moment, sir" straight away and speaks a short summary when the plan is ready.
- Expected: about 1–1.5 s to the first word for a question and 1.5–2 s for a home command (two model calls), in line with the latency budget.

**Qwen4 on the box (to test before switching).** Qwen3.8-Flash-Next is dropped: at about 90GB it never fitted next to the always-loaded set, and Qwen4-35B-A3B scores close to it (ahead on 6 of its 12 published benchmarks) at a third of the size. Before Qwen4 replaces Qwen3.6, run on the box: the voice latency budget, the main, planning, vision and coding test sets, and evals `--compare` against Qwen3.6. Notes for the llama-swap and LiteLLM config:

- Build llama.cpp from mainline (Qwen4 support landed in PR #33626). Vulkan and ROCm on AMD were not covered at launch, and earlier Qwen hybrids had Vulkan bugs at first (including vision), so test both builds.
- Thinking is on by default and is switched by `chat_template_kwargs`, which LiteLLM sets per route; YETI sends no thinking setting of its own. Off (yeti-fast, yeti-private, yeti-vision, voice): `{"enable_thinking": false}`. On (yeti-deep, yeti-coder): `{"enable_thinking": true, "reasoning_effort": "high"}`. Measured on the box, 10 Dec 2026: `reasoning_effort: off` on its own is refused by Qwen4's template (HTTP 500, "Conflicting thinking settings"), because thinking defaults to on. Not `/think` or `/no_think`.
- Sampling: thinking off: temperature 0.7, top_p 0.8, top_k 20, presence_penalty 1.5; thinking on: temperature 1.0, top_p 0.95, top_k 20, presence_penalty 0.
- Keep the n-gram table in memory, not read from the SSD, so voice stays quick. Use the BF16 vision file. Use 4-bit (UD-Q4_K_XL); quants below 3-bit sometimes loop.
- Try the multi-token prediction drafter (`--spec-type draft-mtp`); it reported 1.2–1.3× faster generation.
- Qwen3.6-35B-A3B stays in llama-swap as the fallback for yeti-fast and yeti-private. Embeddings stay on Qwen3-Embedding-0.6B (Qwen4 has no embedding model, and changing it means re-indexing).

**Untested builds.** Community merges (for example the Qwen3.8 TURBO NEO-CODER build) can be tried in the coding sandbox against the coding test set, never in YETI's main roles.

**OmniRoute.** Runs on the K8 Plus as one more upstream behind LiteLLM, with only API-key providers switched on (Groq, Cerebras, NVIDIA NIM, Cloudflare). Subscription logins (OAuth for Claude Code, Copilot and similar), its traffic-disguising mode and its no-account free pools stay off. LiteLLM remains the gateway, because it enforces budgets and the private-data rule. OmniRoute gets test data only until each provider's data terms are checked.

**Data classes.** Every tool and memory source is labelled `public`, `personal` or `private`:

- `public`: web pages, weather, transport, news.
- `personal`: calendar, lists, home state, media, recipes, the command log.
- `private`: health (Fitbit), money (Firefly), documents (Paperless), personal household notes, vault notes marked `private: true`, location history.

Once any `private` data enters a turn, the rest of that turn is pinned to `yeti-private`, which never leaves the house. `Personal` data may go to providers that don't train on input (Groq, paid OpenRouter with no-training providers only) but never to Gemini's free tier or OpenRouter's free models. Until the AI box arrives, use test data for anything personal that might fall back to those.

**Budgets.** LiteLLM gives each caller its own key and budget: `yeti-core`, `yeti-coding`, `shotlisted`. Paid cloud is capped at €20 a month with an alert at 80%. The OpenRouter key's own spending limit stays at $0 until paid fallback is switched on deliberately. Arnav can raise this month's cap or change the monthly cap permanently from the app's Usage screen; both need Face ID and update the LiteLLM budget.

## Voice pipeline

Home Assistant's Assist pipeline carries the audio; YETI only sees text plus who said it and in which room.

1. **Wake word.** The Voice PE detects "Hey Yeti" on the device with a custom microWakeWord model.
2. **Speech to text and speaker ID.** Home Assistant streams the audio to `yeti-stt`, a small Wyoming service on the K8 Plus. It runs Parakeet for the transcript and ECAPA-TDNN for the voiceprint on the same audio, then stores `{speaker, confidence}` in Valkey under the pipeline run's ID.
3. **Conversation.** A custom Home Assistant integration, `yeti_conversation`, registers YETI as the conversation agent. It sends the transcript, device, area and pipeline ID to `POST /v1/converse`; YETI looks up the speaker by pipeline ID.
4. **Reply.** YETI returns short text; Home Assistant sends it to Kokoro (Wyoming) for speech and plays it on the Voice PE, which feeds the room speaker through its 3.5 mm jack (any speaker with a 3.5 mm AUX input).
5. **Interrupting.** The Voice PE's audio chip cancels its own output, so "Hey Yeti" works over YETI's voice or music, as long as music plays through Home Assistant (Music Assistant), not phone Bluetooth. While someone speaks, the Voice PE turns the music down (ducking) and brings it back after YETI replies; the YETI apps do the same with their own player during hold-to-talk.

**Speaker ID.** Each person records about 20 short phrases in the app to enrol. A match below the confidence threshold is treated as Guest. Voiceprints are stored as embeddings only, never as audio.

**"Hey Yeti" wake word.** Trained with microWakeWord's training pipeline on synthetic samples (generated with a text-to-speech engine across many voices), plus recordings of the household for checking. The resulting model is added to the Voice PE's ESPHome config. Until it's good enough, "Okay Nabu" stays enabled as a second wake word, so voice testing isn't blocked.

**Two wake words and three modes.** The Voice PE runs two microWakeWord models at once, "Yeti" and "Hey Yeti", both trained the same way and both answered. ESPHome on the K8 Plus builds the Voice PE's firmware with the models in it and flashes it over Wi-Fi; there's no other way to get a custom wake word onto the device itself. Detection always stays on the Voice PE, so no audio leaves it before a wake word.

- **"Yeti, stay with me":** conversation mode. After each reply YETI keeps listening, without a wake word, until 30 seconds of silence, "thanks, Yeti", or 10 minutes. Anyone in the room can join in, with their own permissions from voice ID. When someone else speaks to YETI, it first tells the person who started the mode it'll be back in a moment, answers the other person, then tells the first person it's back and carries on with them. The LED ring shows it's listening.
- **"Yeti, stay away":** quiet mode for that room. The device still hears wake words, but YETI acts only on "Yeti, come back"; everything else is dropped without being transcribed or logged. The LED ring shows a muted colour. "Stay away for an hour" sets a timer.
- **True privacy:** the Voice PE's physical mute switch cuts the microphones completely; "come back" can't work until it's switched back on.

**Testing before the Voice PE arrives.** The Home Assistant Companion app's Assist button on the iPhone uses the same pipeline (push-to-talk, no wake word), so speech, speaker handling, YETI and the voice reply can all be tested from day one. For wake-word tests without the Voice PE, Linux Voice Assistant (the Open Home Foundation's Linux satellite, which Home Assistant finds through the ESPHome integration) can run on any Linux machine with a mic and a speaker, the AI box's built-in mics included. It uses the same Home Assistant pipeline, so YETI needs no change for it, and it's removed once the Voice PE is in.

**Voice in the apps.** Every app has hold-to-talk (as built in 12b session 6):

- `GET /v1/voice` says whether voice is set up.
- `POST /v1/voice/transcribe` takes the audio: at most 60 seconds, enforced as 560,768 bytes because both apps record at 64 kbps mono, read in memory, never stored or logged. `yeti-stt` transcribes it. No speaker ID is needed, since the person is signed in.
- The words then go through `POST /v1/chat` like typed text, with `surface: "voice"`. A voice turn never approves anything.
- `POST /v1/voice/speak` (at most 600 characters) turns the reply into speech through `yeti-tts` (Kokoro), with the voice from YETI_TTS_VOICE (empty by default, so LiteLLM’s mapping picks it). A private reply is shown, never played.

`yeti-stt` and `yeti-tts` are local only, with no cloud fallback. Unmapped, the apps say “Voice isn’t set up here”. Through the tunnel this works from anywhere. In production, core refuses to start without `YETI_WEB_URL`.

**Latency budget for a simple command:** wake and end-of-speech detection \~300 ms, speech to text \~200 ms, YETI with `yeti-fast` \~600 ms, first audio from Kokoro \~200 ms: about 1.3 s.

## Music

- **At home.** Music Assistant on the K8 Plus plays the library (Lidarr's music folder) and YouTube Music (Music Assistant's YouTube Music provider: needs Premium, a browser cookie and a PO-token helper container, and can break when YouTube changes things, since YouTube has no official API), on the room speaker (the Voice PE with the speaker on its jack) and any Home Assistant speaker. The `music` MCP server talks to Music Assistant's API: `play`, `pause`, `next`, `previous`, `seek`, `volume`, `queue`, `transfer`, `now_playing`.
- **Player in the apps.** Every YETI app has a Music screen for the home speakers: artwork, title, play/pause, skip, seek, volume, the queue and a speaker picker, updated live over the WebSocket (`music.state`). Which speakers a person can control follows their permissions: flatmates can't use bedroom speakers.
- **On the phone.** "Play Daft Punk" in the app (or by voice through the app) plays on that device, through whatever it's using for sound (its speaker, headphones, Bluetooth), unless you say "on the speaker" or "in my room". By voice in the room, it plays on the room speaker.
  - from the home library, the YETI app plays it like any music app, with lock-screen and Control Centre controls, streaming from Music Assistant;
  - for YouTube Music, YETI opens the YouTube Music app at that song, album or playlist; on iPhone you tap play;
  - on Android, YETI sends YouTube Music a "play from search" request, which can start it playing by itself. iOS doesn't let one app control another app's playback (only Apple Music and Spotify offer a way), so on the phone YETI can start YouTube Music but not pause or skip it for you. The home library, played in YETI's own player, has full control everywhere.
- **Moving music.** "Move it to the speaker" carries on in the room from the same point; "take it with me" does the reverse with the home library.

## Memory and the Obsidian vault

The vault is the source of truth for everything YETI knows about Arnav's life; Postgres holds a rebuildable index of it.

**Sync path.** Obsidian on the phone and laptop ↔ Self-hosted LiveSync (end-to-end encrypted) ↔ CouchDB on the K8 Plus ↔ `livesync-bridge` ↔ a plain Markdown folder that YETI reads and writes. That folder is committed to a local git repo every hour and backed up by Backrest.

**Vault layout.**

```
Vault/
  People/  Projects/  Areas/  Places/  Daily/  Wardrobe/  Fitness/  Inbox/
  YETI/
    Memory/      facts YETI learns, one note per subject
    Proposals/   changes YETI wants to make to Arnav's notes
    Skills/      SKILL.md folders (see Skills)
    Journal/     one summary note per day of conversations
    Changelog.md
```

Notes link with `[[wikilinks]]` and carry front matter: `type` (person, project, place...), `private: true|false`, and for YETI's own facts `source` and `updated`.

**Indexing.** When a note changes, the `index` worker re-reads only that note: it splits it into chunks, embeds them with `yeti-embed`, and records its links, tags and entities. Search combines vector similarity, Postgres full-text search and one hop along links.

**Keeping memory consistent.** After re-indexing, YETI checks the notes that link to the changed note or mention the same entity for statements that now contradict it. Each conflict becomes a proposal in `YETI/Proposals/` and an approval card in the app. YETI writes directly only inside `YETI/`.

**What doesn't go in the vault:** the command log, routine state and approvals live in Postgres. The vault is for knowledge, not machine state.

**Household notes.** Kept apart from the vault. Everyone's notes, written by voice or in the app, live in Postgres (`household_notes`) and are indexed with `yeti-embed` like vault notes. Personal notes are readable only by their author through every YETI API and tool; shared notes are readable by everyone. Personal notes count as `private`, so only `yeti-private` handles them. One honest limit: as the server's admin, Arnav could still read the database directly, and the consent step tells flatmates so.

## Skills system

A skill is a folder in `YETI/Skills/<name>/` with a `SKILL.md` (front matter `name`, `description`, `tools`, `data_class`, then instructions) and optional `scripts/`. It's the same format Claude Code reads, so skills work in both.

- **Loading.** Only each active skill's name and one-line description go in the prompt. The agent calls `load_skill(name)` to read the full instructions when it needs them, which keeps prompts small for local models and Groq's token limits.
- **Built-in skills at launch:** morning brief, office-day planner, shopping lists, spending summary, birthdays, news brief, gym plan, wardrobe (through the Wardrobe Engine service, Arnav only), homelab triage, coding brief.
- **Skills YETI writes.**
  1. The `eval` worker spots a repeated multi-step procedure in the command log, or a task that took many attempts.
  2. YETI drafts a skill in `YETI/Skills/_drafts/`.
  3. It dry-runs the draft in the sandbox with the same tools.
  4. It sends Arnav a proposal card with the diff and the dry-run result.
  5. On approval the folder moves to `YETI/Skills/` and the registry marks it active.
- **Auto-approval.** Instruction-only skills that use only `read` tools switch on without approval; Arnav is notified.
- **Permissions never come from skills.** A skill lists the tools it wants; at run time it only gets the ones the requesting person is allowed. Skill scripts run only in the sandbox runner.
- **Outside skills** (ponytail, graphify and so on) are read first, pinned to a commit and kept in the repo. Skills that install hooks run only in the coding sandbox.

## Web research and browser

**Research (P0).** The web MCP server has two tools: `web_search` (SearXNG on the K8 Plus, no account needed) and `web_fetch` (downloads a page and strips it to readable text). Everything fetched is labelled as untrusted page content, never as instructions. Fetch is a security boundary: http and https only; the address must be public (anything Python's `ipaddress` doesn't call global is refused, after unwrapping IPv4 inside IPv6), checked after DNS and again on every redirect (at most 5), and the connection goes to the checked address with TLS still verified against the name; the homelab names and every `arnavbhattacharya.com` name are refused, because the Cloudflare Tunnel makes some of the box's services public; one 10-second deadline for the whole fetch, 2MB of decoded content, HTML or plain text only, no cookies, no proxy settings from the environment and no credentials. At most 5 fetches and 5 searches a turn. Once a turn has read web content, every later call that isn't a read becomes an approval marked "YETI chose this after reading a web page", and web text never reaches the conversation summariser or memory. Links in a research answer must come from that turn's tool results; core removes any other.

**YETI's own browser (P1).** A `yeti-browser` container on the K8 Plus (about 1–2GB of RAM): Chromium driven by the Playwright MCP server, which reads pages as a text outline of buttons, links and fields; `yeti-vision` steps in for visual pages. Until vision runs locally, visual mode is used only on pages with no login.

- **Live view.** A noVNC stream in the web and iOS apps; Arnav can take over for CAPTCHAs or two-factor codes and hand back.
- **Its own profile.** Sessions persist in the container's profile volume. YETI never gets Arnav's password manager; he logs in once through the live view where needed.
- **Network fence.** The container sits on its own Docker network that reaches the internet but not the home network, Tailscale or the other containers (private and Tailscale address ranges blocked). No Docker socket, a read-only filesystem apart from its profile volume, no extra capabilities.
- **Separate helper.** Browsing runs as a sub-agent with only the browser and web tools; it returns a summary to the main agent, which treats it as data.
- **Actions need approval.** Reading and filling forms are allowed; submitting, sending, booking or posting creates an approval with a screenshot. YETI never pays.
- **Caps.** Each task has a step, time and cost limit; every step's screenshot goes into the command log.

## Coding sandbox

Coding jobs run in a fresh container per job on the AI box (they start once it arrives, so the K8 Plus isn't overloaded), built from a `yeti-sandbox` image with Node, Python, uv, git, the GitHub CLI, OpenCode, Claude Code and the pinned coding skills.

- **Network.** Outbound only through an allowlist proxy: package registries, GitHub and LiteLLM. No access to the home network.
- **Secrets.** None of the homelab's. A GitHub fine-grained token that can create new repositories and push to them; existing repositories only get pull requests.
- **Models.** OpenCode with `yeti-coder` first. After three failed test runs YETI asks Arnav whether to hand over to Claude Code, which runs unmodified on Arnav's own subscription, only when he taps the button.
- **Plan, then build.** Every coding job starts in OpenCode's `plan` agent, with file edits denied in its permissions, so it can read the repo but not change it. Its plan becomes the job's Kan tickets and is shown to Arnav. Only after he approves the plan does the `build` agent run, working through the tickets. A plan that changes much during the build goes back to him.
- **Previews.** A web app is started in a preview container and published at `<job>.preview.<domain>` through the Cloudflare Tunnel, behind Cloudflare Access (Arnav's email only).
- **Limits.** Each job has a wall-clock limit and a LiteLLM budget (`yeti-coding` key); the container is deleted when the job ends, keeping only the repo and logs.

## Approvals

Every `sensitive` tool call names what it touches (whose data, the shared house, the homelab), and the policy engine routes the approval to whoever owns that, following the PRD's "Who approves what" table.

- **Owner, not asker.** A person's own data: that person. Arnav's data, shared-house settings, the homelab and YETI itself: Arnav, unless he has granted that category to someone (`approval_grants`). People and access: Arnav only, over Tailscale.
- **Own device only.** The approval card goes to the approver's registered devices. Approving signs the approval ID with a device key: in the phone apps a key in the Secure Enclave (iOS) or StrongBox/TEE (Android) unlocked by Face ID or fingerprint; in the web app a passkey. Core checks the signature against `devices.approval_pubkey`, so a stolen session, a voice match or a Discord message can never approve.
- **Never by voice or chat.** Voice, Discord and Open WebUI can ask for risky things, but the approval always happens on a device.
- **Before the phone apps.** In Phase 0 the web app (Authentik sign-in plus a passkey) is the device.

## Conversations and memory

- **When a conversation ends.** Voice: after each reply YETI listens for 8 seconds without needing the wake word; the voice conversation closes after 5 minutes of silence. Text: a conversation stays open; a message after 6 hours of quiet starts a new one unless the person replies inside the old one; "new chat" (or the button) starts one any time.
- **No turn limit.** A conversation can run as long as it likes. What's limited is how much fits in one model call, so each call gets the system prompt, the person's profile and relevant memories, a rolling summary of the older turns, and the latest turns word for word up to a token budget per role. When the latest turns outgrow the budget, the oldest fold into the rolling summary. Budgets start small for the free tiers (about 4,000 tokens of history) and grow once local models run; the test set tunes them.
- **Memory when a conversation closes.** The `summarise` worker writes the conversation's summary (shown in the conversation list) and hands the conversation to **Hindsight** to pull out new facts about the person who was talking. Hindsight (vectorize-io/hindsight, MIT) is YETI's memory engine: it extracts facts, consolidates them over time and recalls them with vector, keyword, graph and time search plus a reranker.
  - **One bank per person and one for the house.** Recall only ever searches the asker's own bank and `house`. YETI's policy layer decides which banks a turn may use; Hindsight's metadata filters are never the privacy boundary.
  - **Arnav's memories are also notes in the vault**, in `YETI/Memory/`, and the vault is the record. When he edits or deletes one of those notes, the indexer updates or removes the matching memory in his bank. A fact that touches his own notes still becomes a proposal.
  - **Everyone else sees, edits and deletes their memories in the app.** These are kept in their Hindsight bank (this replaces `user_memories`).
  - **What isn't filed:** facts about someone else are never filed in another person's bank, and health or similar details are kept only when the person asks.
  - **Private data.** Conversations can hold anything, so Hindsight's model calls (extracting and consolidating facts) go only to `yeti-private` through LiteLLM, with their own `hindsight` key. Its embeddings and reranker run inside its own container. When the summariser retains a fact it tags it `personal` or `private` (health, money, location, anything the person called private). Recall gives a turn on a cloud role only `personal` facts; `private` facts are recalled only into a turn that is already on `yeti-private`.
  - **Locked down.** Hindsight runs on the K8 Plus with its own `hindsight` database in the shared Postgres, on the internal network only. It has no published port, its web UI and built-in MCP endpoint are off, and its secret and PII screening (Memory Defense) is on. YETI is its only client.
  - **The vault itself and household notes** stay documents that YETI indexes itself (`note_chunks`, `household_note_chunks`); they aren't run through Hindsight.
- **Picking up old conversations.** The conversation list is there from the start. Continuing an old conversation from any device, with its full context, comes after the AI box (P2), when long contexts run locally.

## Reminders and timers

- **Tools.** A `reminders` MCP server: `set_reminder`, `list_reminders`, `cancel_reminder`, `snooze_reminder`, `start_timer`, `cancel_timer`.
- **Triggers.** A time, a repeat rule (for example every second Tuesday), or a place: arriving at or leaving a zone (see Location).
- **Delivery.** Spoken in the room the person is in when it has a speaker and presence says they're there; otherwise a push notification with Snooze and Done. A timer set by voice rings in that room. Anything missed stays in the app.
- **For other people.** Shared-house reminders ("bins go out tomorrow") can be set by anyone for everyone. A personal reminder for someone else arrives as a request they accept.
- **Scheduling.** The reminder row is the one source of truth. A Procrastinate worker (`python -m yeti.worker`, its own process) runs a `tick` every second that claims each due reminder and timer with a compare-and-set before delivering it, so a retry, a restart or a second worker never delivers twice. Timers live in Valkey (a sorted set claimed with `ZREM`) for to-the-second accuracy; Valkey runs with `appendonly` in production so they survive a restart. The same worker runs the vault scan, closing idle conversations, the 90-day location purge and the 7-day removal purge.

## Location

- **Source.** The Home Assistant Companion app on each phone whose owner opts in (Arnav first), with zones for Home and Office plus any zone a place reminder needs. Home Assistant fires zone arrive and leave events; YETI gets them through its Home Assistant webhook.
- **What's kept.** Only arrive and leave events per zone (`location_events`), for 90 days, as `private` data. No GPS tracks.
- **Sharing, only by consent.** Each person decides in their own app who may see their location (`location_shares`, one direction per grant: Arnav sharing with Priya doesn't share Priya's with him). Granting is the person's own approval on their own device; withdrawing is one tap and takes effect at once. A viewer sees only the sharer's current zone and today's arrivals and departures since the grant, in the app's People view or by asking YETI. With no grant, YETI says it can't share that, and another person's location never reaches the model. Guests can't be granted. Location stays `private` data, so a shared location is still spoken aloud only when the viewer is alone, and in Discord it goes by DM.
- **It won't always work.** Geofences can be late by a few minutes or miss entirely: the phone is off or in Low Power Mode, location isn't set to Always, the signal is poor, or the zone is small. Zones are kept at 150 m or more, and office days use three signals: the office zone, the night-before answer, and the phone joining the home Wi-Fi (the Companion app reports it). If none settles the day by 19:00, YETI asks "Office today, sir?".

## Homelab alerts

- Sources today, all posting to Discord `#alerts` (each through its own webhook): Uptime Kuma (service monitors, the nightly Postgres backup check-in, and the heartbeat of the container checker), Scrutiny (SSD health), `container-check.sh` (every container on the box, every 2 minutes: stopped, crashed, never started or unhealthy, one message per change, after two failed checks in a row) and the health warnings of Radarr, Sonarr, Lidarr and Prowlarr. Diun posts image updates to `#updates`. Once YETI runs, each also posts to `POST /v1/webhooks/alerts/{source}` with its own secret: Uptime Kuma a Webhook notification; Diun its webhook notifier (`DIUN_NOTIF_WEBHOOK_ENDPOINT`, method POST, the secret in a header); Scrutiny Shoutrrr's generic webhook in `SCRUTINY_NOTIFY_URLS`; `container-check.sh` a second URL beside its Discord one (to add); the \*arr apps a Webhook connection. They keep posting to Discord as well.
- YETI turns each into one shape (source, service, severity, message), drops repeats within 30 minutes, and tells Arnav only: a push notification for anything down or critical, while image updates from Diun are gathered into one line of the morning brief.

## Connecting services

**Decided in 12b (Q69): no key is ever typed into the apps.** Credentials come only from the Vaultwarden YETI collection, which YETI reads and never writes. Arnav adds a service’s key there, and the Services screen shows each connector’s state with “Check again”, which reloads the collection. Where this section says a key is entered in the app, read it as “added to Vaultwarden”.

- **Where settings live.** Each connector's address and credentials come from YETI's `.env` (`YETI_<APP>_URL`, `YETI_<APP>_KEY`) or from the Services screen in Arnav's app. Values saved in the app are stored encrypted in `connector_configs` and win over `.env`; the screen shows which one is in use.
- **Discovery.** On request, YETI connects to every TCP port on the K8 Plus and the AI box (nothing else on the network) and recognises apps by their replies, using a catalogue of every app in the HomeLab repo. For each match it suggests connecting it, leaving it, or shows it's already connected.
- **Setup guide.** For each app the catalogue says where the key is (the steps from ENV-SETUP.md), the narrowest credential that works and what YETI will do with it. YETI tests the key with one read-only call, then saves it. Apps whose keys give full control (the \*arr apps) are connected the safe way instead, through Sherpa or the read-only proxy, and the guide says why.
- **Unknown apps.** Discovery connects only apps YETI already has a connector for. For anything else it says so and offers a coding job to write one, which Arnav approves.

## People and access

- Only Arnav adds or removes people and changes roles, approval grants or anyone's access, from the People screen in his app (Tailscale only, with Face ID).
- **Adding someone:** an Authentik invite, a role, optional grants, then they sign in, register their phone and, if they want, enrol their voice.
- **Removing someone:** their Authentik account is disabled, their devices and push tokens are dropped, their Discord link and voiceprint are deleted, and their memories and personal notes are deleted after 7 days (they get an export link first). Their command-log rows are anonymised and expire with the usual 90 days. Sherpa keeps their media under their name, so it stays ahead of Arnav's in the delete-first list.

## Safe retries

- Every write request from an app or bot carries an `Idempotency-Key`; core remembers keys for 24 hours in Postgres, written in the same transaction as the action, and returns the first result instead of acting twice.
- Every write tool call gets a key built from its turn and step, and MCP servers pass it on, so a retried "add milk" adds it once.
- A turn interrupted by a crash resumes from its last finished tool call instead of starting again.

## System prompts

`prompts/` holds one versioned file per role and agent. All of them are written in Phase 0 and run against the test set on every change, so they're ready the day the AI box arrives; where a model needs something special (for example Qwen's thinking switch), the file has a short section for that model. Drafts of every file (v0.1) are written; prompts/README.md lists the variables core fills in.

| Prompt                                                       | Used by                  | Covers                                           |
| ------------------------------------------------------------ | ------------------------ | ------------------------------------------------ |
| `personality/composed.md (default) and personality/tired.md` | everything that speaks   | voice, tone, "sir", reply length by channel      |
| `main-agent.md`                                              | `yeti-fast`              | tool use, permissions, when to hand over to deep |
| `planner.md`                                                 | `yeti-deep`              | splitting work into sub-agents, merging results  |
| `sub-agent.md`                                               | sub-agents               | one scoped task, results returned as data        |
| `private.md`                                                 | `yeti-private`           | handling health, money and private notes         |
| `coder.md`                                                   | `yeti-coder` in OpenCode | repo rules, tests, when to stop and ask          |
| `writer.md`                                                  | `yeti-writer`            | long-form writing, no tools                      |
| `vision.md`                                                  | `yeti-vision`            | reading screens and pages                        |
| `summariser.md`                                              | `summarise` worker       | conversation summaries, memory facts per person  |
| `memory-check.md`                                            | `index` worker           | spotting contradictions, writing proposals       |
| `skill-drafter.md`                                           | `eval` worker            | drafting new skills                              |
| `discord-triage.md`                                          | Discord triage           | whether to speak up or stay quiet                |
| `browser.md`                                                 | browser helper           | pages as data, actions become approvals          |

## Security model

| Area                    | Rule                                                                                                                                                                                                                                                                                                                                                                                          |
| ----------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| How the apps reach YETI | Arnav's devices over Tailscale. The girlfriend's and flatmates' apps use `yeti.<domain>` through the Cloudflare Tunnel; YETI checks every request's Authentik token. Admin and owner-only endpoints accept Tailscale addresses only. Cloudflare decrypts tunnel traffic at its edge, so it can see the household's requests; the tunnel hostname serves only the household API, rate-limited. |
| Sign-in                 | Authentik accounts with 2FA for everyone; no sign-up page. App tokens are short-lived, refreshed in the background.                                                                                                                                                                                                                                                                           |
| Secrets                 | One `.env` per service, never in git; production values in Ansible Vault. Every secret that was in the old public repo gets replaced.                                                                                                                                                                                                                                                         |
| Tool tokens             | Each connector gets its own narrowest token (see Connectors). No Docker socket, no Portainer, Authentik admin, Cloudflare or torrent client access.                                                                                                                                                                                                                                           |
| Discord                 | Two bots with separate tokens, neither with Administrator. The YETI bot reads the server's channels and members are told so; private answers go only by DM; approvals never happen in Discord, only on the approver's own device. Sherpa reads no messages and has no delete code.                                                                                                            |
| Prompt injection        | Web pages, emails, notes and tool output are wrapped as untrusted data. Browsing runs as a separate helper with no home or vault tools. Sensitive actions always need an approval, whatever the model was told.                                                                                                                                                                               |
| Approvals               | Signed, single-use, expire after 10 minutes (a saved routine waiting for another person’s approval waits 24 hours, because it changes nothing until it runs). Routed to whoever owns what the action touches and accepted only from that person's registered device (see Approvals).                                                                                                          |
| Network                 | Tailscale access rules: the AI box can reach only LiteLLM, Postgres and Valkey on the K8 Plus; the browser and sandbox containers can't reach the home network at all.                                                                                                                                                                                                                        |
| Audit                   | The command log records every tool call with who asked; it can't be edited from the apps.                                                                                                                                                                                                                                                                                                     |
| Backups                 | Backrest (restic) nightly: a dump of each database on the shared Postgres and of Immich's, the vault folder, Home Assistant and YETI config, to Google Drive plus a USB SSD; test restore monthly.                                                                                                                                                                                            |

**Decided for milestone 13 (Q75 to Q89, 24 Dec).** These override anything above that disagrees.

- **The dev login** (`YETI_DEV_LOGIN`) set in production stops core from starting. The other dev settings are ignored.
- **The first owner:** `YETI_OWNER_EMAIL`. While YETI has no owner, the first sign-in with that email becomes the owner, but only if Authentik marks the email verified and the request comes from a Tailscale address. YETI then binds the person to their Authentik `sub`, and only the `sub` counts from then on.
- **Adding someone:** Arnav makes the Authentik account, with 2FA. YETI’s invite (one use, 24 hours, approved on Arnav’s device) gives a join link. The person signs in there, and YETI binds that sign-in to the invite. YETI has no Authentik admin access.
- **Removing someone:** YETI refuses their token at once, except on the export route. For 7 days their sign-in works for their export only, and gets 401 everywhere else. Arnav disables the Authentik account after the export or the 7 days.
- **Addresses:** one name, `yeti.<domain>`. AdGuard resolves it to the box’s Tailscale address for the tailnet, and public DNS sends it to the Cloudflare Tunnel. Passkeys are tied to this name, so it is fixed before any passkey is made.
- **The tunnel** serves the household API, plus the web app’s join page, its call and the Google Calendar callback, and nothing else of the web app.
- **Tailscale-only routes:** people, invites (but not join), services, system, usage, budget, wardrobe, `/metrics` and `/healthz`. Only addresses in `100.64.0.0/10` and Tailscale’s IPv6 range count, not the home network, and core believes `X-Forwarded-For` only from Caddy.
- **Rate limits,** in core with Valkey: 120 requests a minute per person, and 10 a minute per address for anything unsigned.
- **Published ports:** core on `127.0.0.1:8000` only. Caddy and the Discord bot use the container name.
- **Secrets:** the Vaultwarden sign-in, `YETI_SECRET_KEY`, the database passwords, the bot’s service token and the APNs `.p8` file stay in the box’s `.env` or a mounted file. Everything else comes from the YETI collection. A copy of `YETI_SECRET_KEY` is kept outside the box, in Arnav’s own password manager.
- **Tokens:** access tokens last 10 minutes. Refresh tokens last 30 days and are replaced at each use. The web keeps its refresh token in the tab’s session storage, behind a strict Content Security Policy.
- **No fallback for local roles:** checked by a home step that stops the local model and expects a refusal, plus an example LiteLLM file in `deploy/` with a test.
- **The home tests** run once, on the box, in production.
- **Built in milestone 13 session 1:**
  - **Tokens:** core checks Authentik access tokens against its JWKS (RS256 or ES256, taken from the key, never from the token’s header). `OIDC_JWKS_URL` can give an inside address for the keys alone, while the issuer is still checked exactly (Q91).
  - **Settings:** `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`, `YETI_OWNER_EMAIL` and `YETI_TRUSTED_PROXY` (Caddy’s one fixed address).
  - **Proxy headers:** core runs with `--no-proxy-headers`, so only its own trusted-proxy check reads `X-Forwarded-For`.
  - **Approval devices:** a first approval device needs a sign-in less than 10 minutes old, by `auth_time`. A later device waits for an approval on an existing one, and the card and the new device show the same code.
  - **Removed people:** `GET /v1/export` gives a removed person their own notes and memories, for 7 days.
  - **Joining and People changes:** `POST /v1/join` needs an access token. A person’s `PATCH` carries the version it was made from, and core answers 409 when it is stale.
- **Google Calendar linking (Q92):** the callback passes `code` and `state` to a page of the app, which finishes through a signed-in call. Core refuses if the signed-in person isn’t the one who started it.

## Observability and testing

**Watching it run.**

- YETI exports Prometheus metrics: turn latency by channel and stage, tool-call errors, model role used, approvals waiting.
- Grafana dashboards for YETI and for LiteLLM spend per key.
- Every turn keeps its trace in Postgres (`turns` and `tool_calls`): prompt size, model, tokens, timings. The app shows it per command.
- Healthchecks.io pings from the routine worker; a missed ping means routines stopped.

**Testing.**

- **Unit and contract tests** for the policy engine, identity resolver and each MCP server, with fake backends.
- **Test set (`evals/`)**: example requests in YAML (30 in Phase 0, 50+ by the first release), each with the person asking, the room and the expected tool calls or refusal. Run nightly and before every model change; results go to Grafana.
- **Fake home:** Home Assistant's Demo integration gives fake lights, switches and sensors, so home commands can be tested without hardware.
- **Fake data:** a demo Firefly account and a made-up Fitbit week until private data is handled by local models only.
- **Voice tests:** recorded WAV files of each household voice run through `yeti-stt` to check speaker ID accuracy.
- **CI:** GitHub Actions run lint, type checks, tests and image builds on every push; deploys go out over Tailscale.

## Repo layout

One monorepo, `KaalaAadmi/yeti` (private):

```
yeti/
  core/              Python service: API, agent, planner, sub-agents, policy, identity, routines, workers
    yeti/
      api/  agent/  planner/  policy/  identity/  memory/  notes/  routines/  skills/  voice/  connectors/
    migrations/      SQL migrations (Postgres)
    tests/
  mcp/               one folder per MCP server (home, vault, notes, calendar, lists, reminders, media, music, documents, recipes, downloads,
                     finance, health, transport, weather, web, homelab, github, notify, tesla,
                     wardrobe, image)
  voice/
    yeti-stt/        Wyoming service: Parakeet + voiceprints
    ha-integration/  custom_components/yeti_conversation
    wakeword/        Hey Yeti training config and model
  apps/
    mobile/          Expo app (iOS + Android)
    web/             Next.js app
    desktop/         Electron menu-bar app
  discord/           yeti-discord: the Discord bot, a client of core's app API like the apps
  packages/
    api-client/      TypeScript client generated from core's OpenAPI
    ui/              shared components, including the request-status orbs
  sandbox/           yeti-sandbox image, egress proxy config
  browser/           yeti-browser image (Chromium + Playwright MCP + noVNC), fenced network config
  skills/            built-in skills (copied to the vault on first run)
  evals/             test sets (YETI, coding) and runner
  deploy/            compose files for the K8 Plus and the AI box; LiteLLM, OmniRoute, llama-swap
                     and ComfyUI config
  prompts/           personality and system prompts
```

## Dev environment and releases

- **Dev now, on two laptops, through one private GitHub repo.** The **work laptop** is where code is written, and it is fake-only: no Tailscale, no homelab access and never any homelab credential, so `CONNECTORS_LIVE` stays empty for homelab services and every one of them is fake (public services that need no homelab access, Met Éireann and TFI, may run live there, with the TFI key in the test vault). `BW_*` point at a local test Vaultwarden on that laptop holding only test items, including the token of a separate "YETI Dev" bot that lives in a test Discord server with only Arnav in it, so the credential flow and the Discord bot run for real at work. Models go through a LiteLLM gateway on that laptop (`dev/litellm.yaml`: Groq for `yeti-fast` and `yeti-deep`, fake data only; `yeti-private` unmapped, so private turns get "can't do that"). The **personal laptop**, at home, pulls the latest code and tests end to end: Tailscale, the real Vaultwarden `YETI` collection, connectors listed in `CONNECTORS_LIVE` (read-only in development, except Home Assistant and email, which always goes to `DEV_EMAIL_TO`), and LiteLLM on the box with the `yeti-dev` key. Only `.env` differs between the two; code that works only with the homelab is a bug. Each machine has its own Postgres with pgvector (`yeti_dev`) and Valkey (database 1), Home Assistant's Demo integration and seeded fake users; answers from fake data say "(demo data)". Every coding session's report ends with a "test at home" list. A gitleaks pre-commit hook keeps secrets out of the repo. Scrutiny and Prometheus have no port on the box, so they are fake from both laptops. When the household starts relying on YETI, production runs as the `yeti` compose project on the box (on the `homelab` and `db` networks, with `host.docker.internal`), with every connector live, and dev moves to a `yeti-dev` project on a VM or the AI box.
- **Migrations.** Plain SQL files in `core/migrations/`, applied with dbmate when core starts.
- **iPhones.** EAS internal distribution: each household iPhone is registered once (`eas device:create`), and the ad hoc build installs from a link. JavaScript-only changes ship through EAS Update without reinstalling; native changes, or a newly registered iPhone, need a new build. Apple allows up to 100 iPhones per app, and the builds stop opening if the Apple Developer membership lapses.
- **Android.** An APK from the same EAS internal build, installed from the link.
- **Laptop app.** Built last, and never installed on the IBM work laptop.
