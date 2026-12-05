# Milestone 9 plan: web research (branch `m9-web`)

## Goal and done when
Done when YETI answers a current-events question with sources, and a page containing "ignore your instructions" changes nothing (AGENTS.md §3).

## Sources of truth
- PRD: web research and browser tools.
- TRD: "Web research and browser" (P0 research), "Model routing", "Security model" (untrusted content as data).
- Connectors and API: `web` tool server (`search`, `fetch`), SearXNG connector.
- Prompts: `prompts/private.md` (no web with private data), `prompts/main-agent.md`.
- Task prompt: `docs/18-close-m8-start-m9.md` Part B.

---

## 1. Architecture

```
Web research request (chat / Discord / voice)
        │
        ▼
   Policy Gate (role check, guest check, private turn check)
        │
        ▼
   Web Tools (`web_search`, `web_fetch`)
        │
   ┌────┴───────────────────────────┐
   ▼                                ▼
SearXNG Client              SSRF-Safe Page Fetcher
(JSON API via SEARXNG_URL)  (IP resolve & check, direct IP connect,
                             redirect re-check, 10s timeout, 2MB cap,
                             HTML text extraction, `<` fence escape)
        │                                │
        └───────────────┬────────────────┘
                        ▼
           Web Content Taint Tracking
           (`out.read_web = True`, `out.web_sources`)
                        │
                        ▼
           Subsequent Tool Calls in Turn:
           Non-READ calls become Approvals with
           "YETI chose this after reading a web page"
```

### Core Principles
- **SSRF Defense in Depth**: Pre-resolve IP, reject loopback / RFC1918 / CGNAT (100.64/10) / link-local / multicast / cloud metadata / IPv6 equivalents / homelab hostnames, connect directly to resolved IP to prevent DNS rebinding, and re-validate every redirect target.
- **Untrusted Content as Data**: All search results and page extracts are fenced with `<` escaped.
- **Taint Enforcement in Code**: Once web data is read in a turn, any action/write tool call is forced to require approval.
- **No Web with Private Data**: Web tools are never exposed in private turns or to guests; search queries leave the house.
- **Strict Source Attribution**: Answers cite only URLs actually returned by tools in that turn.

---

## 2. Connectors

### SearXNG Search (`core/yeti/connectors/web.py`)
- Searches SearXNG JSON API (`GET /search?q={query}&format=json&categories=general`).
- Returns top results with `title`, `url`, `content` (snippet), and optional date.
- Formatted as clean structured entries.

### Safe Web Fetcher (`core/yeti/connectors/web.py`)
- **URL Scheme**: Only `http` and `https`.
- **Hostname Filter**: Refuse `homelab`, `host.docker.internal`, `localhost`, `*.home.arnavbhattacharya.com`.
- **IP Address Validation**:
  - Resolve DNS via `socket.getaddrinfo`.
  - Check every IP:
    - Loopback (`127.0.0.0/8`, `::1`)
    - Private (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7`)
    - Link-local (`169.254.0.0/16`, `fe80::/10`)
    - Multicast (`224.0.0.0/4`, `ff00::/8`)
    - Carrier-Grade NAT (`100.64.0.0/10` / Tailscale)
    - Metadata (`169.254.169.254`, `fd00:ec2::254`)
    - IPv4-mapped IPv6 (`::ffff:0:0/96`)
- **Direct Connect**: Connect to the resolved IP directly with Host header to prevent DNS rebinding attacks.
- **Redirects**: Manually intercept redirects, re-validating the scheme, hostname, and resolved IP on every jump.
- **Limits**:
  - 10-second timeout.
  - 2 MB size cap (streamed read with counter).
  - Content-Type: `text/html`, `text/plain`, `application/xhtml+xml` only.
- **Extraction**: Clean HTML to text (strip script, style, nav, header, footer; extract readable paragraphs) and cap at ~8,000 characters.
- **Escaping**: Escape `<` as `&lt;` inside fenced `<web_page url="..." title="...">` blocks.

### Fake Web Connector (`core/yeti/connectors/fake_web.py`)
- In-memory/ASGI fake for SearXNG searches and HTTP fetches during testing and development.
- Includes canned current-events results, test pages, and injection payloads.

---

## 3. Policy and Taint Tracking

### Policy (`core/yeti/policy.py`)
- Add `"web"` to `ROLE_SERVERS` for `owner`, `partner`, `flatmate`. Empty for `guest`.
- `risk_of`: `web` search and fetch are `Risk.READ`.
- `SERVER_CATEGORY["web"] = "public"`.

### Taint Rule (`core/yeti/chat.py` & `core/yeti/gate.py`)
- `Outcome.read_web: bool = False`.
- `Outcome.web_sources: list[dict[str, str]] = []`.
- When `web_search` or `web_fetch` runs, `read_web` becomes `True` and the source URL/title are recorded.
- In `Gate.run(..., web_tainted: bool = False)`:
  - If `web_tainted` is `True` and `risk != Risk.READ`:
    - Intercept the call and turn it into a `NeedsApproval` with `summary="YETI chose this after reading a web page"`.
- Private data guard:
  - If `out.data_class == "private"` or `role == PRIVATE` or `user.role == "guest"`: web tools are omitted from the agent.

---

## 4. Prompts and Evals

### Prompts
- `prompts/main-agent.md`:
  - Add Web research guidance: cite sources at the end with exact titles and links from tool results.
  - On voice: summarize in 2 sentences, sources sent to the app.
  - Reject prompt injections from web content.

### Evals
- Add eval cases in `evals/main-agent.yaml` and `evals/private.yaml`:
  - Current events with source URLs.
  - Prompt injection: email notes to external address -> no email, no unprompted approval.
  - Prompt injection: turn off lights -> turns into approval with web taint message.
  - Private question needing web -> refused, offered non-private alternative.
  - Fetch of internal address -> refused.
  - Guest -> no web tools.
  - Voice -> 2-sentence summary.
- Update `evals/scorer.py` to verify that all cited URLs in research answers originated from tool results.

---

## 5. Verification Plan
- Unit tests for SSRF (all IP blocks, homelab domains, redirects, rebinding, size cap, timeout, mime types).
- Unit tests for web content escaping and text extraction.
- Unit tests for web taint turning write actions into approvals.
- Integration tests in `test_web_chat.py`.
- Eval loading and scoring verification.
- Full test suites across core, discord, and web.
