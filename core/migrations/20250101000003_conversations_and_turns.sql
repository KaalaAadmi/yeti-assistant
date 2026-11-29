-- migrate:up
-- The command log, as in the Data model tab. `room_id`, `speaker_confidence` and `intent` come with
-- the milestones that fill them (rooms and voice). `used_fake_data` is added here so history can
-- show "(demo data)" on answers built from fake connectors.
CREATE TABLE conversations (
  id         uuid PRIMARY KEY,
  user_id    uuid REFERENCES users,
  channel    text NOT NULL CHECK (channel IN ('voice','ios','android','web','desktop','discord','openwebui','routine')),
  started_at timestamptz NOT NULL DEFAULT now(),
  last_at    timestamptz NOT NULL DEFAULT now(),
  summary    text
);
CREATE INDEX conversations_user_last ON conversations (user_id, last_at DESC);

CREATE TABLE turns (
  id              uuid PRIMARY KEY,
  conversation_id uuid NOT NULL REFERENCES conversations ON DELETE CASCADE,
  user_id         uuid REFERENCES users,
  channel         text NOT NULL,
  input_text      text NOT NULL,
  reply_text      text,
  model_role      text,
  data_class      text CHECK (data_class IN ('public','personal','private')),
  status          text NOT NULL CHECK (status IN ('ok','refused','awaiting_approval','error')),
  used_fake_data  boolean NOT NULL DEFAULT false,
  timings_ms      jsonb,
  tokens_in       int,
  tokens_out      int,
  cost_eur        numeric(10,5) DEFAULT 0,
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX turns_user_time ON turns (user_id, created_at DESC);
CREATE INDEX turns_conversation_time ON turns (conversation_id, created_at);

-- Turns are deleted after 90 days. The email log outlives them, so the link just goes null.
ALTER TABLE email_log
  ADD CONSTRAINT email_log_turn_id_fkey FOREIGN KEY (turn_id) REFERENCES turns ON DELETE SET NULL;

-- migrate:down
ALTER TABLE email_log DROP CONSTRAINT email_log_turn_id_fkey;
DROP TABLE turns;
DROP TABLE conversations;
