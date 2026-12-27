# Session prompt: milestone 13 session 4, images and the compose project

## Start

1. `git pull` on `m13-production`. Record the starting commit.
2. Read:
   - `AGENTS.md`;
   - `docs/QUESTIONS.md` (Q95 to Q100);
   - the last entry of `docs/PROGRESS.md`;
   - `docs/m13-plan.md`: session S4, and the "From S3, for S4" notes;
   - the TRD's "Decided for milestone 13". It now has what S3 built, and the answers to Q95 to
     Q100.
3. Tailscale is off. Nothing answers on `localhost:4000` except the dev LiteLLM.
   - Never touch the homelab: no `ssh`, no `tailscale`, no calls to its hosts.
   - The homelab's own compose files live in another repo. Anything that has to change there goes
     into a document for Arnav (Part B, item 8), never into that repo.

S3 was strong. The route-table test and the "a route on no list is refused" rule are what we
wanted. Every fix came with a test, and the advisor's catch (a signed-out phone still getting
pushes) was fixed the right way, failing test first.

## Answers (mark them ANSWERED)

- **Q95: A.** A signed-in person's picture GETs count in their own bucket of 600 a minute. The
  bot's outbox calls get 600 too.
- **Q96: A, tightened.** Keep the box list, but "didn't come through Caddy or the tunnel" isn't
  enough. The homelab network carries many third-party containers. From now on, a box route
  answers only:
  - core's own loopback (its container healthcheck);
  - the exact addresses in a new setting, `YETI_BOX_CALLERS`.

  Those addresses are the bot's and Prometheus's fixed addresses, and the address that callers on
  the host (such as Home Assistant) arrive from. With a port published on `127.0.0.1`, Docker
  shows those host callers as its gateway address, not `127.0.0.1`. Find out which address it
  really is on Docker's default setup and write it down; don't guess.

  Production refuses to start in three cases:
  - `YETI_BOX_CALLERS` is empty;
  - it holds `YETI_TRUSTED_PROXY` or `YETI_TUNNEL_ADDRESS`;
  - it holds anything in Tailscale's ranges.
- **Q97: A, and required.** Production refuses to start without `YETI_TUNNEL_ADDRESS`. That closes
  the "one shared unsigned bucket" limit.
- **Q98: A.** Start with `image.tmdb.org`, and Arnav adds hosts from the log. In HOME-TESTS 3.15,
  list the likely candidates from the *arr apps' code or docs, but don't add them.
- **Q99: A.**
  - `/healthz` and `/metrics` answer Tailscale **and** the box, because Prometheus on the box
    scrapes core directly.
  - `/healthz` says only whether core is up: no version, no settings, no connector names.
  - Keep "every route is on exactly one list" true. A small fourth list, "Tailscale or box", for
    these two routes is fine.
- **Q100: B.** Where a household route gives the owner extra reach, that extra reach works only from
  Tailscale. Extra reach means another person's history, conversations or devices, removing
  someone else's device, or any room's access list. Through the tunnel, the owner gets exactly
  what any member gets.
  - Find **every** place a tunnel route checks the owner role, and send each through one helper.
  - Test each listed power from the tunnel and from Tailscale.
  - Add a test that fails if a tunnel route checks the owner role anywhere except through that
    helper.

## Part A: S3's leftovers

1. **An expired token gets 429 instead of 401.** A token whose signature is valid but has expired
   should get a **401**, and count in that person's bucket. Only a token that fails its signature,
   or no token, is unsigned. Test both cases.
2. **Core's log doesn't redact exception text or tracebacks.** These can carry tokens (in URLs and
   headers) and private content (pydantic errors repeat their input).
   - Run exception messages and formatted tracebacks through the same redactor as everything else,
     uvicorn's error log included.
   - Turn off input values in validation errors that get logged.
   - Test: raise errors that carry a bearer token, a refresh token, a Google code and a line of a
     private note, through a route, a worker job and start-up. None of them may appear in the
     captured logs.
3. **The iOS approval-key delete doesn't report a failure.** Check the delete's status ("not found"
   counts as success).
   - If the wipe fails, don't mark the first launch as done, so it tries again next launch.
   - Never use a key whose wipe is still pending.
   - Test both cases.
4. **The dev routes in production.** The Tailscale list names `/v1/dev/*`. In production they must
   not be mounted at all, so they 404 even from Tailscale. Confirm it, and add a test that fails
   if one is ever mounted in production.

## Part B: S4, images and the compose project

Build S4 as `docs/m13-plan.md` describes, with the S3 notes, and these rules.

1. **Images.** Build four images:
   - core (the worker uses the same image with another command);
   - web (the Next.js standalone build);
   - the Discord bot;
   - a migrations step (dbmate).

   For each:
   - base images pinned by digest;
   - a non-root numeric user;
   - no build tools or package caches in the final stage;
   - no secrets in any layer;
   - built for `linux/amd64`.

   Test that each Dockerfile meets these rules, by parsing it.
2. **The web image carries no domain.** Q80 puts everything under `yeti.<domain>`, and Caddy sends
   `/v1/*` to core. So the web build should call core on its own origin (`connect-src 'self'`,
   `img-src 'self' data: blob:`), with no `NEXT_PUBLIC_YETI_CORE_URL` baked in.
   - Make that the production default.
   - Keep the variable for development.
   - Update the CSP test.

   The phone still needs the full address, set in its own build.
3. **`deploy/compose.yaml`:** `yeti` (core), `yeti-worker`, `yeti-web`, `yeti-discord`, `yeti-valkey`
   and `yeti-migrate`.
   - `YETI_ENV=production` on core and the worker.
   - `yeti-migrate` runs first. Core and the worker wait for it with
     `service_completed_successfully`. Core refuses to start if the schema is behind.
   - **Networks.**
     - The external `homelab` network for Postgres, LiteLLM, Caddy and cloudflared.
     - An `internal: true` network for Valkey, core and the worker.
     - Valkey has a password (`requirepass` from the environment) and `appendonly yes`, and is on
       no other network.
   - **Ports.** Core's port is published on `127.0.0.1` only. Nothing else is published.
   - **Fixed address for the bot** on `homelab`, so it can go in `YETI_BOX_CALLERS`.
   - **Every service:**
     - `read_only: true`, with `tmpfs` for `/tmp` (and only what else each one really writes);
     - `cap_drop: [ALL]` and `no-new-privileges`;
     - `init: true` and `restart: unless-stopped`;
     - memory limits (say why each fits a 32 GB box that runs everything else);
     - log rotation;
     - `TZ=Europe/Dublin`;
     - a healthcheck. Core's runs inside its own container against `/healthz`, so it comes from
       core's loopback (Q99).
   - **Never** a Docker socket, a privileged container, host networking or `pid: host`.
   - **Image tags** come from one variable (`YETI_IMAGE_TAG`, required, no default). Third-party
     images (Valkey, dbmate) are pinned by digest.
   - **The worker** gets a stop grace period long enough to finish a job.
4. **Two database logins.**
   - The migration step uses an owner login.
   - Core and the worker use a login that can read and write rows, but can't change the schema.
   - Put the SQL that creates both in `deploy/` for Arnav to run once.
   - Check that Procrastinate and pgvector work with the restricted login, against the scratch
     Postgres.
5. **`deploy/.env.example`** lists every setting production reads, with a comment on each. It has
   no values for secrets. A test fails if core reads a production setting that isn't in it, or if
   it lists one nobody reads.
6. **A compose test** (pytest, parsing the YAML) holds every rule in items 3 and 4:
   - the ports;
   - the networks;
   - the user;
   - `read_only` and the capabilities;
   - no socket;
   - `YETI_ENV`;
   - the digests;
   - the healthchecks.

   CI also runs `docker compose -f deploy/compose.yaml config`.
7. **A production-like smoke run.** Write `deploy/compose.smoke.yaml`, an override that runs the
   real images against:
   - a throwaway Postgres and Valkey;
   - the test sign-in server from S2;
   - a fake gateway that lists the model roles.

   It must show:
   - start-up passes with every check on;
   - each bad setting from S3, and the new ones from Q96 and Q97, stops it;
   - the containers really run read-only and as non-root;
   - the web serves its pages;
   - a box route refuses a container that isn't in `YETI_BOX_CALLERS`.

   Run it on the Mac if Docker is there. Otherwise run it in CI. It must never reach the homelab.
8. **`deploy/HOMELAB-CHANGES.md`**, for Arnav to apply in the HomeLab repo himself:
   - fixed addresses for Caddy and cloudflared on `homelab`;
   - the Caddy block for `yeti.<domain>`: `/v1/*` goes to core and the rest to the web. For
     requests from cloudflared's address, only the Q93 web paths are served, and anything else is
     404. Caddy trusts no proxy;
   - cloudflared's ingress: `yeti.<domain>` goes to **Caddy**, never straight to core;
   - Prometheus's scrape job and its fixed address;
   - logging in to GHCR on the box with a read-only token.

   Put the Caddy block in `deploy/caddy/yeti.caddy` too, and check it in CI with `caddy validate`
   (the official image, pinned).
9. **CI and deploys.**
   - GitHub Actions builds the images on every push. It pushes to GHCR (private, tagged with the
     commit SHA) only from `main`.
   - Pin third-party actions by commit SHA.
   - Run a Trivy scan that fails on critical findings.
   - Deploys stay manual. Arnav runs `docker compose pull && docker compose up -d` on the box, as
     `deploy/README.md` describes. CI never holds a Tailscale key or anything that reaches the
     house.
10. **HOME-TESTS.** Add a step that checks the address core logs for:
    - a Home Assistant webhook;
    - a bot call;
    - a Prometheus scrape.

    Each must match `YETI_BOX_CALLERS`. Also add a rollback step: put back the previous
    `YETI_IMAGE_TAG` and bring it up again.

Done when it matches S4's "done when" in the plan, plus Part A.

## How to work

`AGENTS.md` section 4 applies:
- plan;
- test-driven-development;
- a reviewer per part. For Part B, the reviewer's job is to find a way, from a compromised
  neighbouring container on `homelab` or from the internet through the tunnel, to:
  - reach a box route;
  - reach Valkey;
  - reach an owner route;
  - read a secret out of an image or a log.
- Ponytail per part;
- `set -o pipefail`;
- no AI attribution.

Consult the advisor:
- after the plan;
- before the compose file and the Caddy block;
- on a repeated failure;
- before the report.

The advisor switches off on 5 January. If this session starts on or after that date, Arnav starts
it with `claude --model opus`; skip the advisor steps, and run one extra fresh reviewer before the
report instead.

## The report

Follow `AGENTS.md` section 4. Put all of this **in your final reply**:
- the checks;
- Part A, with test names;
- the S4 table: each rule from items 1 to 9, with its tests;
- the address host callers really arrive from (Q96), and how you found out;
- the image sizes, and each service's memory limit with its reason;
- what the attacking reviewer tried, and what it found;
- the Ponytail result;
- the attribution check;
- "For Claude": `git diff <starting commit>..HEAD -- docs/PROGRESS.md docs/QUESTIONS.md docs/HOME-TESTS.md AGENTS.md docs/design/DESIGN.md docs/m13-plan.md deploy/HOMELAB-CHANGES.md deploy/compose.yaml deploy/caddy/yeti.caddy`,
  pasted in full.
