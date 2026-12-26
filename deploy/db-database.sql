-- What every YETI database gets, run connected to it with `-v owner=<its login>`: by db-logins.sql,
-- and by the restore drill for its scratch databases.
ALTER DATABASE :"DBNAME" OWNER TO :"owner";
REVOKE ALL ON DATABASE :"DBNAME" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"DBNAME" TO yeti_backup;
CREATE EXTENSION IF NOT EXISTS vector;  -- only a superuser may, so no migration does

ALTER SCHEMA public OWNER TO :"owner";
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO yeti_backup;

-- the backup login reads what the owner makes from now on, and what is already there
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public GRANT SELECT ON TABLES TO yeti_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public GRANT SELECT ON SEQUENCES TO yeti_backup;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO yeti_backup;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO yeti_backup;
