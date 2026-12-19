-- migrate:up
-- Milestone 12 session 2: device approval status, push notifications, and notice action settings.
ALTER TABLE devices ADD COLUMN status text NOT NULL DEFAULT 'active'
  CHECK (status IN ('pending', 'active', 'removed'));
ALTER TABLE devices ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();

DROP INDEX IF EXISTS devices_one_phone_key;
CREATE UNIQUE INDEX devices_one_active_phone_key ON devices (user_id, platform)
  WHERE platform IN ('ios', 'android') AND status = 'active';

CREATE TABLE notice_settings (
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind text NOT NULL,
  channel text NOT NULL DEFAULT 'phone' CHECK (channel IN ('phone', 'discord', 'both')),
  PRIMARY KEY (user_id, kind)
);

CREATE TABLE notices (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind text NOT NULL,
  summary text,
  action_data jsonb,
  status text NOT NULL DEFAULT 'unread' CHECK (status IN ('unread', 'acted', 'dismissed')),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX notices_user_created ON notices (user_id, created_at DESC);

CREATE TABLE notice_actions (
  id uuid PRIMARY KEY,
  notice_id uuid NOT NULL REFERENCES notices ON DELETE CASCADE,
  action text NOT NULL,
  acted_by uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  acted_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (notice_id, action)
);

-- migrate:down
DROP TABLE IF EXISTS notice_actions;
DROP TABLE IF EXISTS notices;
DROP TABLE IF EXISTS notice_settings;
DROP INDEX IF EXISTS devices_one_active_phone_key;
CREATE UNIQUE INDEX devices_one_phone_key ON devices (user_id, platform)
  WHERE platform IN ('ios', 'android');
ALTER TABLE devices DROP COLUMN IF EXISTS created_at;
ALTER TABLE devices DROP COLUMN IF EXISTS status;
