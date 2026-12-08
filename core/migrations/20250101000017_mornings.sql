-- migrate:up
-- Milestone 10: routines, office days, wake state, the filtered timetable and the Discord outbox.

CREATE TABLE routines (
  id       uuid PRIMARY KEY,
  name     text NOT NULL,                      -- morning_brief, night_checkin, ...
  user_id  uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  schedule text,                               -- cron, or null if event-driven
  enabled  boolean NOT NULL DEFAULT true,
  config   jsonb NOT NULL DEFAULT '{}',
  UNIQUE (user_id, name)
);

CREATE TABLE routine_runs (
  id          uuid PRIMARY KEY,
  routine_id  uuid NOT NULL REFERENCES routines ON DELETE CASCADE,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  status      text NOT NULL CHECK (status IN ('running','ok','skipped','error')),
  output      jsonb,
  for_day     date                              -- the day it is for, so a day is done once
);
CREATE UNIQUE INDEX routine_runs_once ON routine_runs (routine_id, for_day) WHERE for_day IS NOT NULL;

CREATE TABLE state_transitions (
  id         uuid PRIMARY KEY,
  machine    text NOT NULL CHECK (machine IN ('wake','office_day')),
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  from_state text,
  to_state   text NOT NULL,
  reason     jsonb,                            -- signal names only, never a value or a Wi-Fi name
  at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX state_transitions_user_at ON state_transitions (user_id, at DESC);

-- A date and two words. No arrival times, no Wi-Fi names.
CREATE TABLE office_days (
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  day     date NOT NULL,
  planned text CHECK (planned IN ('office','home','off')),
  actual  text CHECK (actual IN ('office','home','off')),
  PRIMARY KEY (user_id, day)
);

-- The timetable, kept to the stops in TFI_STOP_IDS so the tables stay small.
CREATE TABLE tfi_stops (
  stop_id text PRIMARY KEY,
  name    text NOT NULL
);
CREATE TABLE tfi_trips (
  trip_id    text NOT NULL,
  stop_id    text NOT NULL,
  route      text NOT NULL,                    -- 38D, 38A, 38, Red Line
  mode       text NOT NULL CHECK (mode IN ('bus','luas')),
  service_id text NOT NULL,
  arrive     integer NOT NULL,                 -- seconds after midnight (may pass 86400)
  seq        integer NOT NULL,
  PRIMARY KEY (trip_id, stop_id, seq)
);
CREATE INDEX tfi_trips_stop ON tfi_trips (stop_id, arrive);
CREATE TABLE tfi_services (
  service_id text NOT NULL,
  day        date NOT NULL,
  PRIMARY KEY (service_id, day)
);
CREATE TABLE tfi_loaded (                      -- one row: when the timetable was last loaded
  id        boolean PRIMARY KEY DEFAULT true CHECK (id),
  loaded_at timestamptz NOT NULL
);

-- Messages core wants the Discord bot to send. The bot polls, and a claim is compare-and-set.
CREATE TABLE outbox (
  id         uuid PRIMARY KEY,
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind       text NOT NULL CHECK (kind IN ('discord_dm')),
  body       text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  sent_at    timestamptz
);
CREATE INDEX outbox_unsent ON outbox (created_at) WHERE sent_at IS NULL;

-- migrate:down
DROP TABLE IF EXISTS outbox, tfi_loaded, tfi_services, tfi_trips, tfi_stops, office_days,
  state_transitions, routine_runs, routines;
