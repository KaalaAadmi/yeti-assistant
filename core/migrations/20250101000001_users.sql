-- migrate:up
-- People, as in the Data model tab. Other tables arrive with the milestones that need them.
CREATE TABLE users (
  id            uuid PRIMARY KEY,
  display_name  text NOT NULL,
  role          text NOT NULL CHECK (role IN ('owner','partner','flatmate','guest')),
  authentik_sub text UNIQUE,
  discord_id    text UNIQUE,
  timezone      text NOT NULL DEFAULT 'Europe/Dublin',
  quiet_mode    boolean NOT NULL DEFAULT false,
  voice_consent_at timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- migrate:down
DROP TABLE users;
