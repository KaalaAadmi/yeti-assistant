-- migrate:up
CREATE TABLE rooms (
  id         uuid PRIMARY KEY,
  ha_area_id text UNIQUE NOT NULL,
  name       text NOT NULL,
  private_to uuid REFERENCES users ON DELETE SET NULL
);

ALTER TABLE turns ADD COLUMN room_id uuid REFERENCES rooms ON DELETE SET NULL;

CREATE INDEX rooms_ha_area_id ON rooms (ha_area_id);
CREATE INDEX rooms_private_to ON rooms (private_to);

-- migrate:down
ALTER TABLE turns DROP COLUMN IF EXISTS room_id;
DROP TABLE IF EXISTS rooms;
