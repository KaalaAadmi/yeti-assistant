-- migrate:up
-- Milestone 11: linking a Discord account to a person, approved in that person's app.
--   discord_link_requests: as in the data model, plus discord_name (shown on the approval screen:
--     "Link Discord account sam#1234 to you?").
--   outbox.discord_id: a message to a Discord account that has no person yet (a link that was
--     declined or ran out). user_id is then null.

CREATE TABLE discord_link_requests (
  id           uuid PRIMARY KEY,
  discord_id   text NOT NULL,
  discord_name text NOT NULL DEFAULT '',
  user_id      uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  status       text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','expired')),
  created_at   timestamptz NOT NULL DEFAULT now(),
  decided_at   timestamptz
);
CREATE UNIQUE INDEX discord_link_requests_one_pending ON discord_link_requests (discord_id)
  WHERE status = 'pending';
CREATE INDEX discord_link_requests_rejected ON discord_link_requests (discord_id)
  WHERE status = 'rejected';

ALTER TABLE outbox ALTER COLUMN user_id DROP NOT NULL;
ALTER TABLE outbox ADD COLUMN discord_id text;
ALTER TABLE outbox ADD CONSTRAINT outbox_target CHECK (user_id IS NOT NULL OR discord_id IS NOT NULL);

-- migrate:down
DELETE FROM outbox WHERE user_id IS NULL;
ALTER TABLE outbox DROP CONSTRAINT outbox_target;
ALTER TABLE outbox DROP COLUMN discord_id;
ALTER TABLE outbox ALTER COLUMN user_id SET NOT NULL;
DROP TABLE IF EXISTS discord_link_requests;
