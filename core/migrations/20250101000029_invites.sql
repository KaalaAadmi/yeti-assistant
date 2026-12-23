-- migrate:up
-- Name, role and grants wait here until the link is used: no person exists before that.
CREATE TABLE invites (
  id           uuid PRIMARY KEY,
  display_name text NOT NULL,
  role         text NOT NULL CHECK (role IN ('partner','flatmate','guest')),
  grants       text[] NOT NULL DEFAULT '{}',
  token_hash   text UNIQUE,
  expires_at   timestamptz NOT NULL,
  used_at      timestamptz,
  cancelled_at timestamptz,
  person_id    uuid REFERENCES users ON DELETE CASCADE,
  created_by   uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  created_at   timestamptz NOT NULL DEFAULT now()
);

-- migrate:down
DROP TABLE invites;
