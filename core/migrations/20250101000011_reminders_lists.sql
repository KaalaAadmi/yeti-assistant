-- migrate:up
-- Milestone 6: reminders, shopping lists, and the seven-day wait before a removed person is deleted.
-- Shapes follow the Data model tab. Differences are listed in docs/13-m6-plan.md.

-- Reminders. Timers live in Valkey (`timer:<id>`). A place reminder tied to a list has `list_id`.
CREATE TABLE lists (
  id       uuid PRIMARY KEY,
  name     text NOT NULL,
  shared   boolean NOT NULL,
  owner_id uuid REFERENCES users ON DELETE CASCADE,   -- null when shared
  CHECK (shared = (owner_id IS NULL))
);
CREATE UNIQUE INDEX lists_name ON lists (lower(name), COALESCE(owner_id, '00000000-0000-0000-0000-000000000000'));

CREATE TABLE list_items (
  id         uuid PRIMARY KEY,
  list_id    uuid NOT NULL REFERENCES lists ON DELETE CASCADE,
  text       text NOT NULL,
  added_by   uuid REFERENCES users ON DELETE SET NULL,
  done       boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX list_items_list ON list_items (list_id, done);

CREATE TABLE reminders (
  id            uuid PRIMARY KEY,
  owner_id      uuid REFERENCES users ON DELETE CASCADE,   -- null = everyone in the house
  created_by    uuid NOT NULL REFERENCES users,
  text          text NOT NULL,
  due_at        timestamptz,
  rrule         text,                                      -- DTSTART in Europe/Dublin wall time, then RRULE
  zone          text,                                      -- place reminders
  zone_event    text CHECK (zone_event IN ('arrive','leave')),
  list_id       uuid REFERENCES lists ON DELETE SET NULL,  -- fire only when this list has open items
  status        text NOT NULL DEFAULT 'scheduled'
    CHECK (status IN ('pending_accept','scheduled','delivered','done','snoozed','cancelled')),
  delivered_via text,                                      -- voice:<room>, push, app
  delivered_at  timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now(),
  CHECK (due_at IS NOT NULL OR zone IS NOT NULL),
  CHECK (zone IS NULL OR zone_event IS NOT NULL)
);
CREATE INDEX reminders_due ON reminders (status, due_at);
CREATE INDEX reminders_owner ON reminders (owner_id, status);

-- A retried webhook must not fire a place reminder twice: the same event is one row.
CREATE UNIQUE INDEX location_events_once ON location_events (user_id, zone, event, at);

-- The seven days. `removed_at` (milestone 2) starts them; `purged_at` says the deletion has run.
ALTER TABLE users ADD COLUMN purged_at timestamptz;

-- Skills, created here as the Data model says (nothing reads them before the skills milestone).
CREATE TABLE skills (
  id            uuid PRIMARY KEY,
  name          text UNIQUE NOT NULL,
  path          text NOT NULL,
  description   text NOT NULL,
  tools         text[] NOT NULL DEFAULT '{}',
  data_class    text NOT NULL DEFAULT 'personal',
  origin        text NOT NULL CHECK (origin IN ('builtin','yeti','external')),
  pinned_commit text,
  status        text NOT NULL CHECK (status IN ('draft','active','disabled')),
  auto_approved boolean NOT NULL DEFAULT false,
  updated_at    timestamptz NOT NULL DEFAULT now()
);

-- migrate:down
DROP TABLE skills;
ALTER TABLE users DROP COLUMN purged_at;
DROP INDEX location_events_once;
DROP TABLE reminders;
DROP TABLE list_items;
DROP TABLE lists;
