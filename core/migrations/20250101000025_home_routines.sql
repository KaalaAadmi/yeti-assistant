-- migrate:up
-- Milestone 12b session 3: home routines (lights, switches, scenes on a trigger) and their runs.
-- (`routines` is taken: it holds the morning, night and evening settings.)
CREATE TABLE home_routines (
  id          uuid PRIMARY KEY,
  user_id     uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  definition  jsonb NOT NULL,
  scope       text NOT NULL CHECK (scope IN ('own', 'house')),
  approver_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  enabled     boolean NOT NULL DEFAULT true,
  since       timestamptz NOT NULL  -- saved or switched on: nothing before it runs or is missed
);
CREATE INDEX home_routines_user ON home_routines (user_id);

-- One row per step of one occurrence. Inserting is the claim; done_at is set before a step runs.
CREATE TABLE home_routine_runs (
  routine_id  uuid NOT NULL REFERENCES home_routines ON DELETE CASCADE,
  key         text NOT NULL,
  step        int NOT NULL,
  due_at      timestamptz NOT NULL,
  done_at     timestamptz,
  fade        jsonb,
  PRIMARY KEY (routine_id, key, step)
);
CREATE INDEX home_routine_runs_due ON home_routine_runs (due_at) WHERE done_at IS NULL;

-- migrate:down
DROP TABLE home_routine_runs;
DROP TABLE home_routines;
