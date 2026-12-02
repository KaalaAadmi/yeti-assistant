-- migrate:up
-- Milestone 5. Vault index, proposals, household notes (with row-level security) and conversation
-- closing, as in the Data model. Differences, all listed under "Spec changes to make":
--   * `memory_notes` maps a YETI/Memory/ note to the Hindsight document that holds the same fact.
--   * `note_chunks.embedding` and `household_note_chunks.embedding` may be null, so a note is still
--     found by keyword while `yeti-embed` is down. A later scan fills them in.
--   * `proposals.new_text` and `base_hash` let an approval apply exactly and fail if the file moved.
--   * `household_note_chunks.tsv` gives the keyword half of search.
-- `user_memories` is superseded and not created.

-- Vault index (rebuildable) ---------------------------------------------
CREATE TABLE notes (
  id           uuid PRIMARY KEY,
  path         text UNIQUE NOT NULL,
  title        text,
  type         text,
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
  embedding vector(1024),
  tsv       tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED
);
CREATE INDEX note_chunks_vec ON note_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX note_chunks_tsv ON note_chunks USING gin (tsv);

CREATE TABLE note_links (
  from_note   uuid NOT NULL REFERENCES notes ON DELETE CASCADE,
  target_path text NOT NULL,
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

-- Proposals ------------------------------------------------------------
CREATE TABLE proposals (
  id          uuid PRIMARY KEY,
  kind        text NOT NULL CHECK (kind IN ('memory','skill')),
  target_path text NOT NULL,
  diff        text NOT NULL,
  new_text    text NOT NULL,
  base_hash   text,                            -- null when the note is new
  reason      text NOT NULL,
  sources     jsonb,
  fingerprint text NOT NULL,
  status      text NOT NULL DEFAULT 'open' CHECK (status IN ('open','approved','rejected')),
  created_at  timestamptz NOT NULL DEFAULT now(),
  decided_at  timestamptz
);
CREATE UNIQUE INDEX proposals_fp ON proposals (fingerprint) WHERE status <> 'open';

-- Memory and the vault: which Hindsight document holds the fact in this note
CREATE TABLE memory_notes (
  path        text PRIMARY KEY,
  document_id uuid NOT NULL UNIQUE
);

-- Household notes, kept apart from Arnav's vault -------------------------
CREATE TABLE household_notes (
  id          uuid PRIMARY KEY,
  author_id   uuid NOT NULL REFERENCES users(id),
  scope       text NOT NULL CHECK (scope IN ('personal','shared')),
  title       text,
  body        text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  deleted_at  timestamptz
);
CREATE INDEX ON household_notes (author_id, scope);

CREATE TABLE household_note_chunks (
  id         uuid PRIMARY KEY,
  note_id    uuid NOT NULL REFERENCES household_notes(id) ON DELETE CASCADE,
  author_id  uuid NOT NULL,
  scope      text NOT NULL,
  content    text NOT NULL,
  embedding  vector(1024),
  tsv        tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
);
CREATE INDEX ON household_note_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ON household_note_chunks USING gin (tsv);

-- Personal notes: author only. Shared notes: everyone. YETI sets yeti.user_id per request.
-- FORCE makes the policy apply to the table owner too, which is the login core connects as in dev.
ALTER TABLE household_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE household_notes FORCE ROW LEVEL SECURITY;
CREATE POLICY notes_visible ON household_notes
  USING (scope = 'shared' OR author_id = current_setting('yeti.user_id')::uuid);
ALTER TABLE household_note_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE household_note_chunks FORCE ROW LEVEL SECURITY;
CREATE POLICY chunks_visible ON household_note_chunks
  USING (scope = 'shared' OR author_id = current_setting('yeti.user_id')::uuid);

-- Conversations close and are summarised ---------------------------------
ALTER TABLE conversations ADD COLUMN closed_at timestamptz;
ALTER TABLE conversations ADD COLUMN rolling_summary text;

-- migrate:down
ALTER TABLE conversations DROP COLUMN rolling_summary;
ALTER TABLE conversations DROP COLUMN closed_at;
DROP TABLE household_note_chunks;
DROP TABLE household_notes;
DROP TABLE memory_notes;
DROP TABLE proposals;
DROP TABLE note_entities;
DROP TABLE entities;
DROP TABLE note_links;
DROP TABLE note_chunks;
DROP TABLE notes;
