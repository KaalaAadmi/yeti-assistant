-- migrate:up
-- Service credentials from the Vaultwarden YETI collection, cached encrypted
CREATE TABLE credential_cache (
  item_name  text PRIMARY KEY,
  username   text,
  secret_enc bytea NOT NULL,
  base_url   text,
  fetched_at timestamptz NOT NULL
);

-- Who YETI may email (set by each person in their profile), and what it sent.
-- turn_id and approval_id are plain uuids for now: `turns` and `approvals` do not exist yet.
-- The milestone that creates them adds the foreign keys.
ALTER TABLE users ADD COLUMN email text;
CREATE TABLE email_log (
  id          bigserial PRIMARY KEY,
  to_user     uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  subject     text NOT NULL,
  turn_id     uuid,
  approval_id uuid,
  dev_redirected boolean NOT NULL DEFAULT false,
  sent_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON email_log (sent_at);

-- migrate:down
DROP TABLE email_log;
ALTER TABLE users DROP COLUMN email;
DROP TABLE credential_cache;
