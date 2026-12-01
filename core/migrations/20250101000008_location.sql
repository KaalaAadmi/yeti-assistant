-- migrate:up
-- Location: zone changes only (kept 90 days by a later job), and who may see whose. Data model.md.
CREATE TABLE location_events (
  id      bigserial PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  zone    text NOT NULL,
  event   text NOT NULL CHECK (event IN ('arrive','leave')),
  source  text NOT NULL DEFAULT 'ha_companion',
  at      timestamptz NOT NULL
);
CREATE INDEX ON location_events (user_id, at DESC);

CREATE TABLE location_shares (
  owner_id   uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  viewer_id  uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_id, viewer_id),
  CHECK (owner_id <> viewer_id)
);

-- migrate:down
DROP TABLE location_shares;
DROP TABLE location_events;
