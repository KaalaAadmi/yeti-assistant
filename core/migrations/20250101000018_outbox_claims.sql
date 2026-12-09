-- migrate:up
-- Milestone 10, session 2 (Q39): the outbox becomes a long poll with claims, expiry and failure.
--   claimed_at: handed to the bot; if it is not acked within 2 minutes it goes out again
--   expires_at: a "leave now" reminder is dropped unsent once this passes
--   failed_at:  Discord refused the DM (closed DMs); the web toast and push log line stand in

ALTER TABLE outbox
  ADD COLUMN claimed_at timestamptz,
  ADD COLUMN expires_at timestamptz,
  ADD COLUMN failed_at  timestamptz;

DROP INDEX outbox_unsent;
CREATE INDEX outbox_unsent ON outbox (created_at) WHERE sent_at IS NULL AND failed_at IS NULL;

-- migrate:down
DROP INDEX IF EXISTS outbox_unsent;
ALTER TABLE outbox DROP COLUMN IF EXISTS failed_at, DROP COLUMN IF EXISTS expires_at,
  DROP COLUMN IF EXISTS claimed_at;
CREATE INDEX outbox_unsent ON outbox (created_at) WHERE sent_at IS NULL;
