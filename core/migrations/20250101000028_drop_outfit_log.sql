-- migrate:up
-- The Wardrobe Engine keeps the wear log, and "recently worn" comes from it.
DROP TABLE outfit_log;

-- migrate:down
CREATE TABLE outfit_log (
  id         uuid PRIMARY KEY,
  owner_id   uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  worn_on    date NOT NULL,
  item_ids   text[] NOT NULL,
  suggested  boolean NOT NULL DEFAULT false
);
CREATE INDEX outfit_log_owner ON outfit_log (owner_id, worn_on DESC);
