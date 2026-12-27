-- migrate:up
-- One row: when the timetable was last checked, what was downloaded and whether it worked.
CREATE TABLE tfi_check (
  id            boolean PRIMARY KEY DEFAULT true CHECK (id),
  requested_at  timestamptz,
  running_since timestamptz,
  checked_at    timestamptz,
  result        text CHECK (result IN ('updated','current','failed')),
  failures      integer NOT NULL DEFAULT 0,
  tried         text,
  loaded        text,
  etag          text,
  last_modified text,
  sha256        text,
  version       text,
  dated         date
);
INSERT INTO tfi_check DEFAULT VALUES;

-- migrate:down
DROP TABLE tfi_check;
