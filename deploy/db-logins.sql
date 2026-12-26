-- The two logins YETI uses, run once on the box before the first `docker compose up`, as a Postgres
-- superuser, connected to the `yeti` database:
--
--   psql -d yeti -v owner_password='...' -v app_password='...' -f db-logins.sql
--
-- `yeti` owns the schema and only yeti-migrate signs in with it. `yeti_app` is core, the worker and
-- the bot: it reads and writes rows and changes no schema. Running this again is safe, and resets the
-- passwords. Use passwords of letters and digits (openssl rand -hex 24): they go in URLs.
\set ON_ERROR_STOP on

SELECT 'CREATE ROLE yeti' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'yeti') \gexec
SELECT 'CREATE ROLE yeti_app' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'yeti_app') \gexec
ALTER ROLE yeti LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'owner_password';
ALTER ROLE yeti_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT PASSWORD :'app_password';

ALTER DATABASE :"DBNAME" OWNER TO yeti;
REVOKE ALL ON DATABASE :"DBNAME" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"DBNAME" TO yeti_app;
CREATE EXTENSION IF NOT EXISTS vector;  -- only a superuser may, so no migration does

ALTER SCHEMA public OWNER TO yeti;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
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
GRANT SELECT ON public.schema_migrations TO yeti_app;
