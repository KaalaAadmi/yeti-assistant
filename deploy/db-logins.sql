-- YETI's logins and databases, run on the box before the first `docker compose up`, as a Postgres
-- superuser, from this folder:
--
--   psql -d postgres -v owner_password='...' -v app_password='...' \
--        -v hindsight_password='...' -v backup_password='...' -f db-logins.sql
--
-- `yeti` owns the `yeti` database and only yeti-migrate (and a restore) signs in with it.
-- `yeti_app` is core and the worker: it reads and writes rows and changes no schema.
-- `hindsight` owns the `hindsight` database, and Hindsight signs in with it.
-- `yeti_backup` can only read, those two databases and nothing else in the cluster. It passes
-- row-level security, or a dump would stop at the notes.
-- Running this again is safe, and resets the passwords. Use passwords of letters and digits
-- (openssl rand -hex 24): they go in URLs.
\set ON_ERROR_STOP on
\if :{?yeti_db}
\else
  \set yeti_db yeti
\endif
\if :{?hindsight_db}
\else
  \set hindsight_db hindsight
\endif

SELECT 'CREATE ROLE yeti' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'yeti') \gexec
SELECT 'CREATE ROLE yeti_app' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'yeti_app') \gexec
ALTER ROLE yeti LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'owner_password';
ALTER ROLE yeti_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT PASSWORD :'app_password';
SELECT 'CREATE ROLE hindsight' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'hindsight') \gexec
ALTER ROLE hindsight LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT PASSWORD :'hindsight_password';
SELECT 'CREATE ROLE yeti_backup' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'yeti_backup') \gexec
ALTER ROLE yeti_backup LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS NOINHERIT PASSWORD :'backup_password';
ALTER ROLE yeti_backup SET default_transaction_read_only = on;

SELECT format('CREATE DATABASE %I', d) FROM unnest(ARRAY[:'yeti_db', :'hindsight_db']) d
  WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = d) \gexec

\connect :hindsight_db
\set owner hindsight
\ir db-database.sql

\connect :yeti_db
\set owner yeti
\ir db-database.sql
GRANT CONNECT ON DATABASE :"DBNAME" TO yeti_app;
GRANT USAGE ON SCHEMA public TO yeti_app;

-- everything yeti-migrate makes from now on
ALTER DEFAULT PRIVILEGES FOR ROLE yeti IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO yeti_app;
ALTER DEFAULT PRIVILEGES FOR ROLE yeti IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO yeti_app;

-- and anything already there (a database that was migrated before this ran)
SELECT format('ALTER TABLE public.%I OWNER TO yeti', tablename) FROM pg_tables
  WHERE schemaname = 'public' AND tableowner <> 'yeti' \gexec
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO yeti_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO yeti_app;

-- dbmate's own list, made here so the app login can read it and never write it
CREATE TABLE IF NOT EXISTS public.schema_migrations (version varchar(128) PRIMARY KEY);
ALTER TABLE public.schema_migrations OWNER TO yeti;
REVOKE ALL ON public.schema_migrations FROM yeti_app;
GRANT SELECT ON public.schema_migrations TO yeti_app, yeti_backup;  -- made after the grants above
