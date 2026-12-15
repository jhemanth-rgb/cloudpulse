-- Bootstrap least-privilege runtime database role (NOSUPERUSER, NOBYPASSRLS)
-- Executed on fresh PostgreSQL volume initialization by docker-entrypoint-initdb.d.

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'cloudpulse_app') THEN
        CREATE ROLE cloudpulse_app LOGIN PASSWORD 'dev_app_change_me'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    END IF;
END
$$;

GRANT CONNECT ON DATABASE cloudpulse TO cloudpulse_app;
GRANT USAGE ON SCHEMA public TO cloudpulse_app;

-- Default privileges for tables/sequences created by cloudpulse_owner migrations
ALTER DEFAULT PRIVILEGES FOR ROLE cloudpulse_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO cloudpulse_app;
ALTER DEFAULT PRIVILEGES FOR ROLE cloudpulse_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO cloudpulse_app;
ALTER DEFAULT PRIVILEGES FOR ROLE cloudpulse_owner IN SCHEMA public
    GRANT EXECUTE ON FUNCTIONS TO cloudpulse_app;
