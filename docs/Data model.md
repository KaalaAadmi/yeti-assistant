# Data model

## Where data lives and conventions

| Store | Holds | Rebuildable? |
| --- | --- | --- |
| Obsidian vault (Markdown, via livesync-bridge) | Arnav's knowledge: people, projects, YETI's memories, skills, proposals, journal | Source of truth; backed up and in git |
| Shared Postgres 17 + pgvector, database `yeti` | Users, command log, request status and sub-agent runs, approvals, routines, lists, jobs, household notes, wardrobe, budget changes, the vault index | Index tables can be rebuilt from the vault; the rest is backed up nightly |
| Same Postgres server, other databases | `authentik`, `miniflux`, `speedtest`, `litellm` (spend per key, model logs), `nextcloud`, `firefly`; one login each | Managed by each app; dumped nightly, one dump per database |
| Immich's own Postgres | Photo metadata, faces, search vectors | Managed by Immich; dumped nightly |
| CouchDB | LiveSync's copy of the vault | Yes, from any synced device |
| Valkey | Live state: presence, wake state, voice hand-off, request status, recent conversation, events to the apps | No; short-lived, safe to lose |

**Conventions.**

- IDs are `uuid`, made by YETI: uuid4 for now (Python 3.13 has no UUIDv7), UUIDv7 later in the same columns with no migration; all times are `timestamptz` in UTC.
- Enums are `text` with `CHECK` constraints, so adding a value is a one-line migration.
- Migrations live in `core/migrations` (plain SQL, applied with dbmate); a new file for every change, never an edited old one.
- Connector tokens are encrypted at rest with a key from the environment, never stored in plain text.
- Command log retention: `turns` and `tool_calls` older than 90 days are deleted nightly by a Procrastinate task. No audio is ever stored.
- The embedding size (1024) matches Qwen3-Embedding-0.6B; changing models means re-embedding `note_chunks` and `household_note_chunks`.
- Each app has its own database and login on the shared server; YETI's login can reach only `yeti`.
- YETI's app login doesn't own the tables, so row-level security on household notes applies to it as well as to the API checks.

## Postgres schema

```sql
CREATE EXTENSION IF NOT EXISTS vector;

-- People and devices --------------------------------------------------
CREATE TABLE users (
  id            uuid PRIMARY KEY,
  display_name  text NOT NULL,
  role          text NOT NULL CHECK (role IN ('owner','partner','flatmate','guest')),
  authentik_sub text UNIQUE,
  discord_id    text UNIQUE,
  timezone      text NOT NULL DEFAULT 'Europe/Dublin',
  quiet_mode    boolean NOT NULL DEFAULT false,
  voice_consent_at timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE voiceprints (
  id         uuid PRIMARY KEY,
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  embedding  vector(192) NOT NULL,          -- ECAPA-TDNN speaker embedding, never audio
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE devices (
  id         uuid PRIMARY KEY,
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  platform   text NOT NULL CHECK (platform IN ('ios','android','web','desktop')),
  push_token text,
  last_seen  timestamptz
);

CREATE TABLE rooms (
  id         uuid PRIMARY KEY,
  ha_area_id text UNIQUE NOT NULL,
  name       text NOT NULL,
  private_to uuid REFERENCES users        -- e.g. Arnav's bedroom
);

-- Command log ----------------------------------------------------------
CREATE TABLE conversations (
  id         uuid PRIMARY KEY,
  user_id    uuid REFERENCES users,
  channel    text NOT NULL CHECK (channel IN ('voice','ios','android','web','desktop','discord','openwebui','routine')),
  started_at timestamptz NOT NULL DEFAULT now(),
  last_at    timestamptz NOT NULL DEFAULT now(),
  summary    text
);

CREATE TABLE turns (
  id              uuid PRIMARY KEY,
  conversation_id uuid NOT NULL REFERENCES conversations ON DELETE CASCADE,
  user_id         uuid REFERENCES users,       -- null = guest
  channel         text NOT NULL,
  room_id         uuid REFERENCES rooms,
  speaker_confidence real,
  input_text      text NOT NULL,
  intent          text,
  reply_text      text,
  model_role      text,                        -- yeti-fast, yeti-deep, ...
  data_class      text CHECK (data_class IN ('public','personal','private')),
  status          text NOT NULL CHECK (status IN ('ok','refused','awaiting_approval','error')),
  timings_ms      jsonb,                       -- {stt, agent, tools, tts}
  tokens_in       int,
  tokens_out      int,
  cost_eur        numeric(10,5) DEFAULT 0,
  prompt_versions jsonb,                       -- 8-character hash of each prompt file the turn used
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX turns_user_time ON turns (user_id, created_at DESC);

CREATE TABLE approvals (
  id           uuid PRIMARY KEY,
  turn_id      uuid NOT NULL REFERENCES turns ON DELETE CASCADE,
  requested_by uuid REFERENCES users,
  summary      text NOT NULL,
  action       jsonb NOT NULL,                 -- exact server, tool and inputs to run
  screenshot   text,                           -- path in object storage, browser actions only
  status       text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','expired')),
  expires_at   timestamptz NOT NULL,
  decided_by   uuid REFERENCES users,
  decided_at   timestamptz
);

CREATE TABLE tool_calls (
  id          uuid PRIMARY KEY,
  turn_id     uuid NOT NULL REFERENCES turns ON DELETE CASCADE,
  server      text NOT NULL,                   -- MCP server, e.g. home
  tool        text NOT NULL,                   -- e.g. lights_off
  risk        text NOT NULL CHECK (risk IN ('read','write','sensitive','forbidden')),
  input       jsonb,
  result      text NOT NULL CHECK (result IN ('ok','denied','error','pending_approval')),
  output_summary text,
  duration_ms int,
  approval_id uuid REFERENCES approvals,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- Vault index (rebuildable) --------------------------------------------
CREATE TABLE notes (
  id           uuid PRIMARY KEY,
  path         text UNIQUE NOT NULL,           -- e.g. People/Mum.md
  title        text,
  type         text,                           -- person, project, place, memory, skill ...
  private      boolean NOT NULL DEFAULT false,
  front_matter jsonb,
  content_hash text NOT NULL,
  updated_at   timestamptz NOT NULL
);

CREATE TABLE note_chunks (
  id        uuid PRIMARY KEY,
  note_id   uuid NOT NULL REFERENCES notes ON DELETE CASCADE,
  ordinal   int NOT NULL,
  text      text NOT NULL,
  embedding vector(1024) NOT NULL,
  tsv       tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED
);
CREATE INDEX note_chunks_vec ON note_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX note_chunks_tsv ON note_chunks USING gin (tsv);

CREATE TABLE note_links (
  from_note   uuid NOT NULL REFERENCES notes ON DELETE CASCADE,
  target_path text NOT NULL,                   -- may point at a note that doesn't exist yet
  PRIMARY KEY (from_note, target_path)
);

CREATE TABLE entities (
  id      uuid PRIMARY KEY,
  kind    text NOT NULL,
  name    text NOT NULL,
  aliases text[] NOT NULL DEFAULT '{}',
  UNIQUE (kind, name)
);
CREATE TABLE note_entities (
  note_id   uuid REFERENCES notes ON DELETE CASCADE,
  entity_id uuid REFERENCES entities ON DELETE CASCADE,
  PRIMARY KEY (note_id, entity_id)
);

-- Proposals and skills -------------------------------------------------
CREATE TABLE proposals (
  id          uuid PRIMARY KEY,
  kind        text NOT NULL CHECK (kind IN ('memory','skill')),
  target_path text NOT NULL,
  diff        text NOT NULL,
  reason      text NOT NULL,
  sources     jsonb,
  fingerprint text NOT NULL,                   -- stops a rejected proposal coming back
  status      text NOT NULL DEFAULT 'open' CHECK (status IN ('open','approved','rejected')),
  created_at  timestamptz NOT NULL DEFAULT now(),
  decided_at  timestamptz
);
CREATE UNIQUE INDEX proposals_fp ON proposals (fingerprint) WHERE status <> 'open';

CREATE TABLE skills (
  id            uuid PRIMARY KEY,
  name          text UNIQUE NOT NULL,
  path          text NOT NULL,                 -- YETI/Skills/<name>/SKILL.md
  description   text NOT NULL,
  tools         text[] NOT NULL DEFAULT '{}',
  data_class    text NOT NULL DEFAULT 'personal',
  origin        text NOT NULL CHECK (origin IN ('builtin','yeti','external')),
  pinned_commit text,                          -- external skills
  status        text NOT NULL CHECK (status IN ('draft','active','disabled')),
  auto_approved boolean NOT NULL DEFAULT false,
  updated_at    timestamptz NOT NULL DEFAULT now()
);

-- Routines and daily life ----------------------------------------------
CREATE TABLE routines (
  id       uuid PRIMARY KEY,
  name     text UNIQUE NOT NULL,              -- morning_brief, night_checkin, ...
  user_id  uuid REFERENCES users,
  schedule text,                              -- cron, or null if event-driven
  enabled  boolean NOT NULL DEFAULT true,
  config   jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE routine_runs (
  id          uuid PRIMARY KEY,
  routine_id  uuid NOT NULL REFERENCES routines ON DELETE CASCADE,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  status      text NOT NULL CHECK (status IN ('running','ok','skipped','error')),
  output      jsonb
);

CREATE TABLE state_transitions (                -- wake and office-day state machines
  id         uuid PRIMARY KEY,
  machine    text NOT NULL CHECK (machine IN ('wake','office_day')),
  user_id    uuid NOT NULL REFERENCES users,
  from_state text,
  to_state   text NOT NULL,
  reason     jsonb,                           -- which signals fired
  at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE office_days (
  user_id uuid REFERENCES users,
  day     date,
  planned text CHECK (planned IN ('office','home')),
  actual  text CHECK (actual IN ('office','home')),
  PRIMARY KEY (user_id, day)
);

CREATE TABLE lists (
  id       uuid PRIMARY KEY,
  name     text NOT NULL,
  shared   boolean NOT NULL,
  owner_id uuid REFERENCES users              -- null when shared
);
CREATE TABLE list_items (
  id         uuid PRIMARY KEY,
  list_id    uuid NOT NULL REFERENCES lists ON DELETE CASCADE,
  text       text NOT NULL,
  added_by   uuid REFERENCES users,
  done       boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Long jobs ------------------------------------------------------------
CREATE TABLE jobs (
  id          uuid PRIMARY KEY,
  kind        text NOT NULL CHECK (kind IN ('coding','browser','research')),
  user_id     uuid NOT NULL REFERENCES users,
  brief       text NOT NULL,
  status      text NOT NULL CHECK (status IN ('queued','running','waiting','done','failed','cancelled')),
  engine      text,                           -- opencode, claude-code, playwright
  budget_eur  numeric(8,2),
  spent_eur   numeric(8,2) DEFAULT 0,
  repo_url    text,
  preview_url text,
  started_at  timestamptz,
  finished_at timestamptz
);
CREATE TABLE job_events (
  id      bigserial PRIMARY KEY,
  job_id  uuid NOT NULL REFERENCES jobs ON DELETE CASCADE,
  at      timestamptz NOT NULL DEFAULT now(),
  kind    text NOT NULL,                      -- log, test_run, screenshot, handoff, done
  message text
);

-- Connectors and evals -------------------------------------------------
CREATE TABLE connector_accounts (
  id         uuid PRIMARY KEY,
  user_id    uuid REFERENCES users,
  provider   text NOT NULL,                   -- google, github, firefly, ...
  scopes     text[] NOT NULL,
  token_enc  bytea NOT NULL,                  -- encrypted at rest
  expires_at timestamptz,
  UNIQUE (user_id, provider)
);

CREATE TABLE eval_runs (
  id         uuid PRIMARY KEY,
  roles      jsonb NOT NULL,                  -- which model each role pointed at (groups run are in details)
  passed     int NOT NULL,
  total      int NOT NULL,
  details    jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
```

## Schema additions

Request status, sub-agents, household notes, budget changes and wardrobe, on top of the schema above.

```sql
-- Request status and parallel sub-agents
ALTER TABLE turns
  ADD COLUMN live_status text NOT NULL DEFAULT 'queued'   -- turns.status stays the outcome
    CHECK (live_status IN ('queued','thinking','searching','using_tools',
                           'waiting_approval','writing','done','failed'));

CREATE TABLE agent_runs (
  id              uuid PRIMARY KEY,
  turn_id         uuid NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
  parent_run_id   uuid REFERENCES agent_runs(id) ON DELETE CASCADE,  -- NULL = main agent
  task            text NOT NULL,          -- what this sub-agent was asked to do
  role            text NOT NULL,          -- yeti-fast, yeti-deep, ...
  model           text,                   -- the model that actually answered
  ran_local       boolean,                -- false when LiteLLM fell back to cloud
  fallback_reason text CHECK (fallback_reason IN ('error','timeout','failed_checks')),
  data_class      text NOT NULL CHECK (data_class IN ('public','personal','private')),
  status          text NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued','thinking','searching','using_tools',
                      'waiting_approval','writing','done','failed')),
  tokens_in       integer,
  tokens_out      integer,
  cost_eur        numeric(10,4),
  started_at      timestamptz,
  finished_at     timestamptz
);
CREATE INDEX ON agent_runs (turn_id);

-- Household notes, kept apart from Arnav's vault
CREATE TABLE household_notes (
  id          uuid PRIMARY KEY,
  author_id   uuid NOT NULL REFERENCES users(id),
  scope       text NOT NULL CHECK (scope IN ('personal','shared')),
  title       text,
  body        text NOT NULL,              -- Markdown
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  deleted_at  timestamptz
);
CREATE INDEX ON household_notes (author_id, scope);

CREATE TABLE household_note_chunks (
  id         uuid PRIMARY KEY,
  note_id    uuid NOT NULL REFERENCES household_notes(id) ON DELETE CASCADE,
  author_id  uuid NOT NULL,               -- copied for row-level security
  scope      text NOT NULL,
  content    text NOT NULL,
  embedding  vector(1024) NOT NULL
);
CREATE INDEX ON household_note_chunks USING hnsw (embedding vector_cosine_ops);

-- Personal notes: author only. Shared notes: everyone.
-- YETI sets yeti.user_id per request with SET LOCAL.
ALTER TABLE household_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE household_notes FORCE ROW LEVEL SECURITY;
CREATE POLICY notes_visible ON household_notes
  USING (scope = 'shared' OR author_id = current_setting('yeti.user_id')::uuid);
ALTER TABLE household_note_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE household_note_chunks FORCE ROW LEVEL SECURITY;
CREATE POLICY chunks_visible ON household_note_chunks
  USING (scope = 'shared' OR author_id = current_setting('yeti.user_id')::uuid);

-- Budget changes from the Usage screen
CREATE TABLE budget_changes (
  id            uuid PRIMARY KEY,
  changed_by    uuid NOT NULL REFERENCES users(id),
  litellm_key   text NOT NULL,            -- yeti-core, yeti-coding, shotlisted, suggestarr
  kind          text NOT NULL CHECK (kind IN ('this_month','permanent')),
  old_cap_eur   numeric(10,2) NOT NULL,
  new_cap_eur   numeric(10,2) NOT NULL,
  applies_until date,                     -- last day of the month for this_month
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- Wardrobe
CREATE TABLE wardrobe_items (
  id          uuid PRIMARY KEY,
  owner_id    uuid NOT NULL REFERENCES users(id),
  photo_path  text NOT NULL,              -- file on the K8 Plus, not in the vault
  kind        text,
  colour      text,
  season      text,
  formality   text,
  tags        jsonb NOT NULL DEFAULT '{}',
  tagged_by   text,                       -- model that tagged it
  created_at  timestamptz NOT NULL DEFAULT now(),
  retired_at  timestamptz
);

CREATE TABLE outfit_log (
  id         uuid PRIMARY KEY,
  owner_id   uuid NOT NULL REFERENCES users(id),
  worn_on    date NOT NULL,
  item_ids   uuid[] NOT NULL,
  suggested  boolean NOT NULL DEFAULT false  -- true if YETI proposed this outfit
);
CREATE INDEX ON outfit_log (owner_id, worn_on DESC);
```

**People, approvals, reminders, location, memory and services.** Additions for the decisions made since: approvals by the data's owner on a registered device, Discord links approved in the app, reminders, location, per-person memory, connected services and homelab alerts.

```sql
-- Approvals go to whoever owns what the action touches, on a registered device
ALTER TABLE approvals ADD COLUMN approver_id uuid REFERENCES users;     -- whose device must approve
ALTER TABLE approvals ADD COLUMN category text NOT NULL DEFAULT 'own';  -- own, arnav, shared_house, homelab, people
ALTER TABLE approvals ADD COLUMN decided_device uuid REFERENCES devices;
ALTER TABLE approvals ADD COLUMN area text;            -- the shared-house area, when category = shared_house
ALTER TABLE approvals ADD COLUMN outcome text CHECK (outcome IN ('ran','failed','interrupted'));  -- after approval; interrupted = never ran
ALTER TABLE approvals ADD COLUMN result text;          -- what the approved action returned
ALTER TABLE approvals ADD COLUMN told_at timestamptz;  -- when the asker was told it expired or was interrupted
ALTER TABLE devices ADD COLUMN approval_pubkey text;   -- Secure Enclave / StrongBox key, or passkey credential
CREATE TABLE approval_grants (                        -- Arnav lets someone approve a category
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  category   text NOT NULL CHECK (category IN ('shared_calendar','shared_lists','shared_notes','house_routines','house_devices')),
                                                      -- areas of the shared house; arnav, homelab and people are never granted
  granted_by uuid NOT NULL REFERENCES users,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, category)
);
ALTER TABLE users ADD COLUMN removed_at timestamptz;  -- set when someone moves out

-- Discord links, approved in that person's app
CREATE TABLE discord_link_requests (
  id         uuid PRIMARY KEY,
  discord_id text NOT NULL,
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  status     text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','expired')),
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz
);
CREATE UNIQUE INDEX ON discord_link_requests (discord_id) WHERE status = 'pending';

-- Reminders (timers live in Valkey: timer:<id>)
CREATE TABLE reminders (
  id          uuid PRIMARY KEY,
  owner_id    uuid REFERENCES users ON DELETE CASCADE,   -- null = everyone in the house
  created_by  uuid NOT NULL REFERENCES users,
  text        text NOT NULL,
  due_at      timestamptz,
  rrule       text,                                      -- repeat rule, e.g. FREQ=WEEKLY;BYDAY=TU
  zone        text,                                      -- place reminders
  zone_event  text CHECK (zone_event IN ('arrive','leave')),
  status      text NOT NULL DEFAULT 'scheduled'
    CHECK (status IN ('pending_accept','scheduled','delivered','done','snoozed','cancelled')),
  delivered_via text,                                    -- voice:<room>, push
  created_at  timestamptz NOT NULL DEFAULT now(),
  CHECK (due_at IS NOT NULL OR zone IS NOT NULL)
);
CREATE INDEX ON reminders (status, due_at);

-- Location: zone changes only, kept 90 days
CREATE TABLE location_events (
  id      bigserial PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  zone    text NOT NULL,
  event   text NOT NULL CHECK (event IN ('arrive','leave')),
  source  text NOT NULL DEFAULT 'ha_companion',
  at      timestamptz NOT NULL
);
CREATE INDEX ON location_events (user_id, at DESC);

-- Location sharing: each person chooses, in their own app, who may see their location
CREATE TABLE location_shares (
  owner_id   uuid NOT NULL REFERENCES users ON DELETE CASCADE,   -- whose location
  viewer_id  uuid NOT NULL REFERENCES users ON DELETE CASCADE,   -- who may see it
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_id, viewer_id),
  CHECK (owner_id <> viewer_id)
);                                    -- one direction per row; deleting the row stops sharing at once

-- Conversations close and are summarised. Memories now live in Hindsight (one bank per person plus 'house',
-- in its own 'hindsight' database); user_memories below is superseded and is not created.
ALTER TABLE conversations ADD COLUMN closed_at timestamptz;
ALTER TABLE conversations ADD COLUMN rolling_summary text;
CREATE TABLE user_memories (
  id          uuid PRIMARY KEY,
  user_id     uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  fact        text NOT NULL,
  from_conversation uuid REFERENCES conversations ON DELETE SET NULL,
  embedding   vector(1024),
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE user_memories ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_memories FORCE ROW LEVEL SECURITY;
CREATE POLICY memories_own ON user_memories
  USING (user_id = current_setting('yeti.user_id')::uuid);

-- Services YETI is connected to (values from the app win over .env)
CREATE TABLE connector_configs (
  app          text PRIMARY KEY,                -- radarr, sherpa, firefly, ...
  base_url     text NOT NULL,
  secret_enc   bytea,                           -- encrypted at rest
  source       text NOT NULL CHECK (source IN ('env','app')),
  discovered_at timestamptz,
  last_test_at timestamptz,
  last_test_ok boolean
);

-- Homelab alerts, kept 90 days
CREATE TABLE alerts (
  id          bigserial PRIMARY KEY,
  source      text NOT NULL CHECK (source IN ('grafana','uptime-kuma','diun','scrutiny')),
  service     text,
  severity    text NOT NULL CHECK (severity IN ('info','warning','critical')),
  message     text NOT NULL,
  fingerprint text NOT NULL,                    -- repeats within 30 minutes are dropped
  received_at timestamptz NOT NULL DEFAULT now(),
  notified    boolean NOT NULL DEFAULT false
);
-- Idempotency keys: in Postgres, written in the same transaction as the action, kept 24 hours
CREATE TABLE idempotency_keys (
  user_id    uuid NOT NULL,                   -- no foreign key: a key outlives nothing important
  key        text NOT NULL,
  status     int NOT NULL,                    -- HTTP status of the first answer
  body       jsonb NOT NULL,                  -- the first answer, returned again on a repeat
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, key)
);

-- House-wide settings, owner-only; changing one is a homelab approval
CREATE TABLE house_settings (
  key        text PRIMARY KEY,                -- e.g. email.require_approval
  value      jsonb NOT NULL,
  updated_by uuid REFERENCES users,
  updated_at timestamptz NOT NULL DEFAULT now()
);
```

**As built in milestone 5.** Differences from the schema above, made by the coding agent and accepted:

```sql
-- Arnav's memories are also vault notes; this maps each note to its Hindsight document
CREATE TABLE memory_notes (
  path        text PRIMARY KEY,                -- YETI/Memory/<slug>.md
  document_id uuid NOT NULL                    -- the fact's document in Arnav's Hindsight bank
);
-- Proposals keep the exact new text and the hash of the file they were made from (a changed file gives 409)
ALTER TABLE proposals ADD COLUMN new_text  text;
ALTER TABLE proposals ADD COLUMN base_hash text;
-- Household note chunks get keyword search like note_chunks
ALTER TABLE household_note_chunks ADD COLUMN tsv tsvector;
-- Embedding columns are nullable: when yeti-embed is down, notes are indexed for keyword search only
-- skills is created in milestone 6, not 5
```

**As built in milestone 6**, accepted:

```sql
-- Procrastinate's own schema comes in as a plain-SQL migration (procrastinate_* tables)
-- A shop reminder points at the list whose open items it reads out
ALTER TABLE reminders ADD COLUMN list_id uuid REFERENCES lists ON DELETE CASCADE;
-- A retried Home Assistant webhook writes a zone event once (and fires its reminders once)
CREATE UNIQUE INDEX location_events_once ON location_events (user_id, zone, event, at);
-- Removal: removed_at starts the 7-day clock (undo clears it); purged_at marks the deletion done
ALTER TABLE users ADD COLUMN purged_at timestamptz;
-- An approval asked for from an app screen has no chat turn behind it
ALTER TABLE approvals ALTER COLUMN turn_id DROP NOT NULL;
-- The house "Shopping" list is created the first time it is used
```

**As built in milestones 7 and 8**, accepted:

```sql
-- rooms.ha_area_id holds the Home Assistant area NAME: Device control shows no area ids.
-- Rename a room in YETI before renaming the area in Home Assistant.

-- Who else may use a private room (the room's person, or Arnav, edits it;
-- a room made private to Arnav gets the partner by default)
CREATE TABLE room_access (
  room_id uuid NOT NULL REFERENCES rooms ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  PRIMARY KEY (room_id, user_id)
);

-- "It's ready" notices for media requested through YETI, sent once each
CREATE TABLE media_announced (
  request_id   bigint PRIMARY KEY,               -- Sherpa's request id
  available_at timestamptz,
  announced_at timestamptz NOT NULL DEFAULT now()
);
```

**As built in milestones 9 and 10**, accepted:

```sql
-- A turn that read web or feed text taints the next turns while it is in the chat window
ALTER TABLE turns ADD COLUMN read_web boolean NOT NULL DEFAULT false;

-- One row per person and routine (the schema above said name UNIQUE, which allows one person only)
--   routines: UNIQUE (user_id, name) instead of UNIQUE (name)
-- Fire once per routine and day, across workers and restarts; also the once-only claim for
-- leave_in_10, leave_now, rewake and running_late (marked in output)
ALTER TABLE routine_runs ADD COLUMN for_day date;
CREATE UNIQUE INDEX routine_runs_once ON routine_runs (routine_id, for_day) WHERE for_day IS NOT NULL;
-- office_days.planned and .actual also allow 'off' (leave, bank holiday): not counted, not asked

-- The commute timetable, filtered to the configured stops, reloaded weekly
--   tfi_stops, tfi_trips, tfi_services, tfi_loaded

-- Messages for the Discord bot to send as DMs (core cannot call the bot)
CREATE TABLE outbox (
  id         uuid PRIMARY KEY,
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind       text NOT NULL,                  -- discord_dm
  body       jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  sent_at    timestamptz
);
```

**As built in milestone 10, session 2** (Google Calendar and the outbox long poll), accepted:

```sql
-- Google Calendar: a disconnected account keeps its row until the revoke at Google succeeds
ALTER TABLE connector_accounts ADD COLUMN disconnected_at timestamptz;

-- Which of a person's calendars count (brief, night-before question, leave-by, chat)
CREATE TABLE calendar_ticks (
  user_id     uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  calendar_id text NOT NULL,
  summary     text,                            -- the calendar's name, for the Settings screen
  PRIMARY KEY (user_id, calendar_id)
);

-- Outbox: claims, expiry and failed DMs; body is plain text
ALTER TABLE outbox ADD COLUMN claimed_at timestamptz;   -- handed to the bot; lapses after 2 minutes unacked
ALTER TABLE outbox ADD COLUMN expires_at timestamptz;   -- never sent after this ("leave now": 10 minutes)
ALTER TABLE outbox ADD COLUMN failed_at  timestamptz;   -- Discord refused the DM; the web notice went instead
-- sent, failed and expired rows are deleted after 7 days
```

**As built in milestone 11** (Discord finished), accepted:

```sql
-- Link requests (table above) also keep the Discord display name, for the approval card
ALTER TABLE discord_link_requests ADD COLUMN discord_name text;
-- A Discord account is blocked when it has three 'rejected' requests; Arnav allowing it again deletes them

-- Outbox: DMs to a person, and replies under a message in a channel
--   kind: 'discord_dm' | 'discord_reply'
ALTER TABLE outbox ALTER COLUMN user_id DROP NOT NULL;   -- a channel reply is not for one person
ALTER TABLE outbox ADD COLUMN discord_id  text;          -- DM target when it isn't a linked person yet (link results)
ALTER TABLE outbox ADD COLUMN channel_id  text;          -- discord_reply only; cleared when acked or failed
ALTER TABLE outbox ADD COLUMN reply_to_id text;          -- the person's own message; cleared with channel_id
ALTER TABLE outbox ADD COLUMN buttons     jsonb;         -- {says, day, options} for the night, evening and running-late DMs

-- Where a Discord request that waits for approval was asked, so its outcome can be posted there
CREATE TABLE discord_origins (
  turn_id    uuid PRIMARY KEY REFERENCES turns ON DELETE CASCADE,
  channel_id text NOT NULL,
  message_id text NOT NULL,
  dm         boolean NOT NULL
);                                              -- deleted once the outcome's outbox row is made
-- Job expire_approvals (every minute) expires approvals and link requests (1 hour) and posts the outcome
```

**Web sources on turns (12b, migration 30):** `turns.sources` keeps the title and URL of each page a web-research answer cites, so both apps show source chips. A purge removes a removed person’s sources with their turns.

**As built in milestone 12b** (lights and routines), accepted: migrations 25 and 26 add `home_routines` (a person’s routine: when, the light steps, the rooms it touches, active or paused, and the approval that activated it) and `home_routine_runs` (each run with its outcome, including Skipped when the worker was down at the time). A routine is active only after the approval it was saved with is signed, and each run re-checks room access. A removed person’s routines are deleted with their other data. A conversation turn of another person that is private, or has no class yet, is returned as “Private request” with `masked: true`.

**Wardrobe, as built in 12b:** YETI keeps no `wardrobe_items` table. The Wardrobe Engine owns the catalogue (read from the Immich album “Clothes”), the wear log and the shop verdicts. YETI stores none of it; the `outfit_log` table from migration 27 duplicates the Engine’s wear log and is removed (prompt 40); its `item_ids` are the Engine’s own ids, stored as text. All of it is Arnav’s alone.

**As built in milestone 12** (the phone app, sessions 1 and 2), accepted:

- **Phone keys** use the milestone 2 seam, `devices.approval_pubkey`, with `devices.status` (`pending`, `active`, `removed`) and `devices.created_at` (migrations 22 and 23). There is no separate keys table.
- A new or replacing key starts `pending` and makes an `add_device` approval. Only the same person's passkey or another active phone of theirs can decide it, and the approval records which key signed.
- A person with no passkey and no active phone may activate their first key only within 10 minutes of signing in. A replacement keeps the old key active until the new one is, then removes the old one.
- **Notices** (migration 23): `notice_settings` (each person's channel per kind: phone, Discord or both), `notices` and `notice_actions` (one action per notice).
- **The outbox** gains a `push` kind with `attempts` and `retry_at` (migration 24). Each phone keeps its APNs push token, which is cleared when Apple answers 410.
- **Approvals** store the plain name of what the action touches in `action.device` (“front door lock”); an `add_device` approval stores “This iPhone”. The sheet shows it as the Device row.

**Credentials and email.** Service credentials are read from the Vaultwarden `YETI` collection and cached here encrypted, so YETI starts even when Vaultwarden is down. `connector_configs.source` becomes `vaultwarden` or `app`; `.env` no longer holds service secrets.

```sql
-- Service credentials from the Vaultwarden YETI collection, cached encrypted
CREATE TABLE credential_cache (
  item_name  text PRIMARY KEY,                -- home-assistant, kan, email, ... (the item's name)
  username   text,
  secret_enc bytea NOT NULL,                  -- encrypted with a key derived from YETI_SECRET_KEY
  base_url   text,                            -- the item's first URI
  fetched_at timestamptz NOT NULL
);

-- Who YETI may email (set by each person in their profile), and what it sent
ALTER TABLE users ADD COLUMN email text;
CREATE TABLE email_log (
  id          bigserial PRIMARY KEY,
  to_user     uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  subject     text NOT NULL,                  -- never the body
  turn_id     uuid REFERENCES turns ON DELETE SET NULL,
  approval_id uuid REFERENCES approvals,
  dev_redirected boolean NOT NULL DEFAULT false,
  sent_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON email_log (sent_at);
```

**Fake data (milestone 0).** Each turn records whether its answer used a fake connector, so the apps can mark it "(demo data)".

```sql
ALTER TABLE turns ADD COLUMN used_fake_data boolean NOT NULL DEFAULT false;
```

**Personality and voice modes.** Each person picks a personality style and how YETI addresses them; the room's voice mode lives in Valkey.

```sql
ALTER TABLE users ADD COLUMN personality text NOT NULL DEFAULT 'composed'
  CHECK (personality IN ('composed','tired'));
ALTER TABLE users ADD COLUMN address text;   -- e.g. 'sir'; null = their first name
-- Valkey: room:<area_id>:mode = normal | conversation | away (with an expiry for timed modes)
```

Media requests are not in YETI's database. Sherpa keeps them in its own `sherpa` database on the shared Postgres: `members` (Discord ID, name, Seerr user) and `requests` (kind, title, app and the app's id, who asked, status, size on disk, requested, available and deleted times). One row per item; the first person to request it owns it until it is deleted. YETI reads them through Sherpa's API. Channel mutes ("not now, YETI") are Valkey keys `discord:mute:<channel_id>` with a one-hour expiry.

## Valkey keys

| Key | Holds | Lifetime |
| --- | --- | --- |
| `presence:room:<area>` | Who is in the room, and whether Arnav is alone | 2 min, refreshed by sensor events |
| `wake:<user>` | Current wake state and when it was entered | Until the next change |
| `voice:run:<pipeline_run_id>` | Speaker match and confidence from `yeti-stt` | 60 s |
| `conv:<conversation_id>:recent` | Last few turns for short-term context | 1 h |
| `events:<user_id>` (pub/sub channel) | Live events to that person's apps: replies, job progress, approvals | – |
| `ratelimit:<provider>` | Free-tier request counts, so YETI switches before hitting a limit | Until the provider's reset |
| `request:<turn_id>` | Live status of a request and its sub-agents, for apps that reconnect | 24 h |
| `sem:agents` | Count of running sub-agents, capped at 4 | Each slot released when its sub-agent ends, or after 10 min |
| `ticket:<token>` | One-use sign-in for WS /v1/events, spent with GETDEL | 30 s |
| `passkey:register:<user_id>` | The challenge for registering a passkey in the web app | 5 min |
