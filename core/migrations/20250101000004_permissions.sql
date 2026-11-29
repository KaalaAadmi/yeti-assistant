-- migrate:up
-- Milestone 2: devices, approvals, the tool-call log, approval grants and house settings.
-- Shapes follow the Data model tab, with `approver_id`, `category`, `decided_device` and
-- `approval_pubkey` folded in. `outcome` is added here: the first result of an approved action, so a
-- repeated decision returns it instead of running the action again.
ALTER TABLE users ADD COLUMN removed_at timestamptz;

CREATE TABLE devices (
  id              uuid PRIMARY KEY,
  user_id         uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  platform        text NOT NULL CHECK (platform IN ('ios','android','web','desktop')),
  push_token      text,
  approval_pubkey text,   -- passkey credential (web) or Secure Enclave / StrongBox key (phones)
  last_seen       timestamptz
);
CREATE INDEX devices_user ON devices (user_id);

CREATE TABLE approvals (
  id             uuid PRIMARY KEY,
  turn_id        uuid NOT NULL REFERENCES turns ON DELETE CASCADE,
  requested_by   uuid REFERENCES users,
  approver_id    uuid REFERENCES users,
  category       text NOT NULL DEFAULT 'own'
                 CHECK (category IN ('own','arnav','shared_house','homelab','people')),
  summary        text NOT NULL,
  action         jsonb NOT NULL,   -- exact server, tool and input to run
  screenshot     text,
  status         text NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending','approved','rejected','expired')),
  expires_at     timestamptz NOT NULL,
  decided_by     uuid REFERENCES users,
  decided_at     timestamptz,
  decided_device uuid REFERENCES devices,
  outcome        text
);
CREATE INDEX approvals_pending ON approvals (approver_id) WHERE status = 'pending';

CREATE TABLE approval_grants (
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  category   text NOT NULL CHECK (category IN ('shared_house','homelab')),
  granted_by uuid NOT NULL REFERENCES users,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, category)
);

CREATE TABLE tool_calls (
  id             uuid PRIMARY KEY,
  turn_id        uuid NOT NULL REFERENCES turns ON DELETE CASCADE,
  server         text NOT NULL,
  tool           text NOT NULL,
  risk           text NOT NULL CHECK (risk IN ('read','write','sensitive','forbidden')),
  input          jsonb,
  result         text NOT NULL CHECK (result IN ('ok','denied','error','pending_approval')),
  output_summary text,
  duration_ms    int,
  approval_id    uuid REFERENCES approvals,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX tool_calls_turn ON tool_calls (turn_id, created_at);

-- Owner-only settings. Changing one is not routed yet: it should itself need an approval (Q19).
CREATE TABLE house_settings (
  key        text PRIMARY KEY,
  value      jsonb NOT NULL,
  updated_by uuid REFERENCES users,
  updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO house_settings (key, value) VALUES ('email.require_approval', 'true'::jsonb);

-- TRD "Safe retries": a write request's Idempotency-Key and its first answer, kept 24 hours.
-- Postgres, not Valkey (the Data model tab says Valkey): core has no Valkey client yet. Q20.
CREATE TABLE idempotency_keys (
  key        text NOT NULL,
  user_id    uuid NOT NULL,
  status     int NOT NULL,
  body       jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, key)
);

-- Q5: the email log points at the approval that allowed each send. Approvals go with their turn.
ALTER TABLE email_log
  ADD CONSTRAINT email_log_approval_id_fkey FOREIGN KEY (approval_id) REFERENCES approvals
  ON DELETE SET NULL;

-- migrate:down
ALTER TABLE email_log DROP CONSTRAINT email_log_approval_id_fkey;
DROP TABLE idempotency_keys;
DROP TABLE house_settings;
DROP TABLE tool_calls;
DROP TABLE approval_grants;
DROP TABLE approvals;
DROP TABLE devices;
ALTER TABLE users DROP COLUMN removed_at;
