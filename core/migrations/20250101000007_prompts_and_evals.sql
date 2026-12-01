-- migrate:up
-- Personality and address are as the Data model tab has them. `prompt_versions` is not in the spec:
-- it holds {prompt file: first 8 hex characters of its SHA-256} for the turn, so a change in
-- behaviour can be traced to a change in a prompt. `eval_runs` is as the Data model tab has it.
ALTER TABLE users ADD COLUMN personality text NOT NULL DEFAULT 'composed'
  CHECK (personality IN ('composed','tired'));
ALTER TABLE users ADD COLUMN address text;

ALTER TABLE turns ADD COLUMN prompt_versions jsonb;

CREATE TABLE eval_runs (
  id         uuid PRIMARY KEY,
  roles      jsonb NOT NULL,                  -- which model each role pointed at
  passed     int NOT NULL,
  total      int NOT NULL,
  details    jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX eval_runs_time ON eval_runs (created_at DESC);

-- migrate:down
DROP TABLE eval_runs;
ALTER TABLE turns DROP COLUMN prompt_versions;
ALTER TABLE users DROP COLUMN address;
ALTER TABLE users DROP COLUMN personality;
