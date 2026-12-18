-- migrate:up
-- Milestone 12 session 2: pushes go through the outbox, one row per phone, with retries.
--   outbox.kind 'push': body is {kind, notice_id, token}. The badge is counted when it is sent. Never any private words.
--   attempts / retry_at: a push that Apple could not take right now is tried again, later each time.
ALTER TABLE outbox DROP CONSTRAINT outbox_kind_check;
ALTER TABLE outbox ADD CONSTRAINT outbox_kind_check
  CHECK (kind IN ('discord_dm', 'discord_reply', 'push'));
ALTER TABLE outbox ADD COLUMN attempts integer NOT NULL DEFAULT 0;
ALTER TABLE outbox ADD COLUMN retry_at timestamptz;

-- migrate:down
DELETE FROM outbox WHERE kind = 'push';
ALTER TABLE outbox DROP COLUMN IF EXISTS retry_at;
ALTER TABLE outbox DROP COLUMN IF EXISTS attempts;
ALTER TABLE outbox DROP CONSTRAINT outbox_kind_check;
ALTER TABLE outbox ADD CONSTRAINT outbox_kind_check CHECK (kind IN ('discord_dm', 'discord_reply'));
