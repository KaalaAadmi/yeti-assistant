-- migrate:up
-- Milestone 11: an approval's outcome is posted where the request was made.
--   outbox.kind 'discord_reply': a short fixed phrase under the person's own message in a channel.
--   outbox.channel_id, reply_to_id: where. Cleared (set null) when the row is sent or fails.
--   outbox.buttons: Discord buttons on a routine.notice DM, as [{label, value}] plus says and day.
--   discord_origins: where a waiting request was made, one row per turn. Deleted when the outcome
--   is queued (or with the turn).

ALTER TABLE outbox DROP CONSTRAINT outbox_kind_check;
ALTER TABLE outbox ADD CONSTRAINT outbox_kind_check CHECK (kind IN ('discord_dm', 'discord_reply'));
ALTER TABLE outbox
  ADD COLUMN channel_id  text,
  ADD COLUMN reply_to_id text,
  ADD COLUMN buttons     jsonb;

CREATE TABLE discord_origins (
  turn_id    uuid PRIMARY KEY REFERENCES turns ON DELETE CASCADE,
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  channel_id text NOT NULL,
  message_id text NOT NULL,
  dm         boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- migrate:down
DROP TABLE IF EXISTS discord_origins;
ALTER TABLE outbox DROP COLUMN IF EXISTS buttons, DROP COLUMN IF EXISTS reply_to_id,
  DROP COLUMN IF EXISTS channel_id;
DELETE FROM outbox WHERE kind = 'discord_reply';
ALTER TABLE outbox DROP CONSTRAINT outbox_kind_check;
ALTER TABLE outbox ADD CONSTRAINT outbox_kind_check CHECK (kind IN ('discord_dm'));
