-- migrate:up
-- The web pages under an answer: [{title, url}].
ALTER TABLE turns ADD COLUMN sources jsonb NOT NULL DEFAULT '[]';

-- migrate:down
ALTER TABLE turns DROP COLUMN IF EXISTS sources;
