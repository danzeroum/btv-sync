-- 000_roles_template.sql
-- Creates the application role only. Idempotent. No hardcoded password,
-- no dependency on the btv_sync schema. btv_sync_app is NOLOGIN here;
-- a login is granted only at test/CI time with an ephemeral password.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'btv_sync_app') THEN
    CREATE ROLE btv_sync_app
      NOLOGIN
      NOINHERIT
      NOSUPERUSER
      NOCREATEDB
      NOCREATEROLE
      NOBYPASSRLS;
  END IF;
END
$$;
