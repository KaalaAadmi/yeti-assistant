-- migrate:up
ALTER TABLE approvals ALTER COLUMN turn_id DROP NOT NULL;
ALTER TABLE tool_calls ALTER COLUMN turn_id DROP NOT NULL;

-- migrate:down
ALTER TABLE tool_calls ALTER COLUMN turn_id SET NOT NULL;
ALTER TABLE approvals ALTER COLUMN turn_id SET NOT NULL;
