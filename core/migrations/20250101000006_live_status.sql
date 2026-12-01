-- migrate:up
-- Milestone 3: a request's live status (turns.status stays the outcome) and its agent runs.
ALTER TABLE turns ADD COLUMN live_status text NOT NULL DEFAULT 'queued'
  CHECK (live_status IN ('queued','thinking','searching','using_tools',
                         'waiting_approval','writing','done','failed'));
UPDATE turns SET live_status = CASE WHEN status IN ('ok','awaiting_approval') THEN 'done' ELSE 'failed' END;

CREATE TABLE agent_runs (
  id              uuid PRIMARY KEY,
  turn_id         uuid NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
  parent_run_id   uuid REFERENCES agent_runs(id) ON DELETE CASCADE,  -- NULL = main agent
  task            text NOT NULL,
  role            text NOT NULL,
  model           text,
  ran_local       boolean,
  fallback_reason text CHECK (fallback_reason IN ('error','timeout','failed_checks')),
  data_class      text NOT NULL CHECK (data_class IN ('public','personal','private')),
  status          text NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued','thinking','searching','using_tools',
                      'waiting_approval','writing','done','failed')),
  tokens_in       integer,
  tokens_out      integer,
  cost_eur        numeric(10,4),
  started_at      timestamptz,
  finished_at     timestamptz
);
CREATE INDEX agent_runs_turn ON agent_runs (turn_id);

-- migrate:down
DROP TABLE agent_runs;
ALTER TABLE turns DROP COLUMN live_status;
