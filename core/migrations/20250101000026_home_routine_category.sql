-- migrate:up
-- Which rule approved a routine: a shared room that later becomes someone's private one must not
-- keep running just because the approver is the same person.
ALTER TABLE home_routines ADD COLUMN category text NOT NULL DEFAULT 'own'
  CHECK (category IN ('own', 'arnav', 'shared_house'));

-- migrate:down
ALTER TABLE home_routines DROP COLUMN category;
