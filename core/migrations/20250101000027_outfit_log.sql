-- migrate:up
-- Milestone 12b session 4: what was worn (Data model `outfit_log`). The catalogue, the photos and
-- the tags stay with the Wardrobe Engine, so item ids are its own and are text.
CREATE TABLE outfit_log (
  id         uuid PRIMARY KEY,
  owner_id   uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  worn_on    date NOT NULL,
  item_ids   text[] NOT NULL,
  suggested  boolean NOT NULL DEFAULT false  -- true if YETI proposed this outfit
);
CREATE INDEX outfit_log_owner ON outfit_log (owner_id, worn_on DESC);

-- migrate:down
DROP TABLE outfit_log;
