-- Apply with psql -X -f schema/schema.sql. The PostgreSQL image runs this on first init.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path TO public;
SELECT pg_advisory_xact_lock(731004);

-- Adopt the previous tool's revision, or start at zero on a fresh database.
DO $$
DECLARE
    previous text;
    installed integer;
BEGIN
    IF to_regclass('public.schema_version') IS NOT NULL THEN
        SELECT version INTO STRICT installed FROM schema_version;
        IF installed NOT BETWEEN 0 AND 4 OR to_regclass('public.alembic_version') IS NOT NULL THEN
            RAISE EXCEPTION 'Unsupported or conflicting schema version: %', installed;
        END IF;
        RETURN;
    END IF;

    IF to_regclass('public.alembic_version') IS NOT NULL THEN
        SELECT version_num INTO STRICT previous FROM alembic_version;
        installed := CASE previous
            WHEN '0001_create_users' THEN 1
            WHEN '0002_monitoring_schema' THEN 2
            WHEN '0003_add_username' THEN 3
        END;
        IF installed IS NULL THEN
            RAISE EXCEPTION 'Unrecognized legacy revision: %', previous;
        END IF;
        DROP TABLE alembic_version;
    ELSE
        IF EXISTS (SELECT FROM pg_class WHERE relnamespace = 'public'::regnamespace
                   AND relkind IN ('r','p','v','m','S','f')) THEN
            RAISE EXCEPTION 'Existing objects without a recognized schema version';
        END IF;
        installed := 0;
    END IF;
    CREATE TABLE schema_version (version integer PRIMARY KEY);
    INSERT INTO schema_version VALUES (installed);
END $$;

SELECT version < 1 AS need_users, version < 2 AS need_monitoring,
       version < 3 AS need_username, version < 4 AS need_sessions FROM schema_version \gset
\if :need_users
    \ir steps/01_users.sql
\endif
\if :need_monitoring
    \ir steps/02_monitoring.sql
\endif
\if :need_username
    \ir steps/03_username.sql
\endif
\if :need_sessions
    \ir steps/04_sessions_and_simulation.sql
\endif
UPDATE schema_version SET version = 4 WHERE version < 4;
COMMIT;
