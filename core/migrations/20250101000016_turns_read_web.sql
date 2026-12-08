-- migrate:up
-- Milestone 9 close: a turn that read web content is marked. Its reply may paraphrase the page, so
-- the next turns stay under the web taint rule while that reply is in the model's input, and the
-- summariser never sees YETI's side of it.
ALTER TABLE turns ADD COLUMN read_web boolean NOT NULL DEFAULT false;

-- migrate:down
ALTER TABLE turns DROP COLUMN IF EXISTS read_web;
