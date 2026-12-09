-- migrate:up
-- Milestone 10, session 2: Google Calendar. One connected account per person and provider, and the
-- calendars they ticked. The tokens are encrypted with a key derived from YETI_SECRET_KEY.

CREATE TABLE connector_accounts (
  id              uuid PRIMARY KEY,
  user_id         uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  provider        text NOT NULL,                  -- google
  scopes          text[] NOT NULL,
  token_enc       bytea NOT NULL,                 -- Fernet: refresh and access token
  expires_at      timestamptz,                    -- when the access token stops working
  disconnected_at timestamptz,                    -- Google said invalid_grant: ask the person once
  UNIQUE (user_id, provider)
);

CREATE TABLE calendar_ticks (
  user_id     uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  calendar_id text NOT NULL,
  summary     text NOT NULL,
  PRIMARY KEY (user_id, calendar_id)
);

-- migrate:down
DROP TABLE IF EXISTS calendar_ticks, connector_accounts;
