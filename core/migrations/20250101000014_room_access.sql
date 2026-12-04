-- migrate:up
-- Who else may use a private room, besides the person it is private to.
CREATE TABLE room_access (
  room_id uuid NOT NULL REFERENCES rooms ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  PRIMARY KEY (room_id, user_id)
);

-- migrate:down
DROP TABLE IF EXISTS room_access;
