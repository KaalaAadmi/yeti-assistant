-- migrate:up
-- Q19: grants are areas of the shared house, and an approval in `shared_house` carries its area.
-- Q18 follow-up: `approvals.outcome` becomes ran / failed / interrupted. What the action answered
-- moves to `result`. `told_at` records that the asker has been told it expired or didn't run.
ALTER TABLE approvals ADD COLUMN area text;
ALTER TABLE approvals ADD COLUMN result text;
ALTER TABLE approvals ADD COLUMN told_at timestamptz;

UPDATE approvals SET result = outcome WHERE outcome IS NOT NULL;
UPDATE approvals a SET outcome = CASE
  WHEN EXISTS (SELECT 1 FROM tool_calls c WHERE c.approval_id = a.id AND c.result = 'ok')
  THEN 'ran' ELSE 'failed' END
  WHERE a.outcome IS NOT NULL;
ALTER TABLE approvals ADD CONSTRAINT approvals_outcome_check
  CHECK (outcome IN ('ran','failed','interrupted'));
-- Every approval made so far was for the house's devices.
UPDATE approvals SET area = 'house_devices' WHERE category = 'shared_house';

-- Old grants named categories, not areas. None of them maps to an area, so they go: Arnav grants
-- again from the People screen.
DELETE FROM approval_grants;
ALTER TABLE approval_grants DROP CONSTRAINT approval_grants_category_check;
ALTER TABLE approval_grants ADD CONSTRAINT approval_grants_category_check
  CHECK (category IN ('shared_calendar','shared_lists','shared_notes','house_routines','house_devices'));

-- migrate:down
DELETE FROM approval_grants;
ALTER TABLE approval_grants DROP CONSTRAINT approval_grants_category_check;
ALTER TABLE approval_grants ADD CONSTRAINT approval_grants_category_check
  CHECK (category IN ('shared_house','homelab'));
ALTER TABLE approvals DROP CONSTRAINT approvals_outcome_check;
UPDATE approvals SET outcome = result;
ALTER TABLE approvals DROP COLUMN told_at;
ALTER TABLE approvals DROP COLUMN result;
ALTER TABLE approvals DROP COLUMN area;
