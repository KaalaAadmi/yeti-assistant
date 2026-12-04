-- migrate:up
-- Which finished media requests the person has been told about, once each. The request id is
-- Sherpa's. The insert is the claim: whoever inserts the row sends the notice.
CREATE TABLE media_announced (
  request_id bigint PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  announced_at timestamptz NOT NULL DEFAULT now()
);

-- migrate:down
DROP TABLE IF EXISTS media_announced;
