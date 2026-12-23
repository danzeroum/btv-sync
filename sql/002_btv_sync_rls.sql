-- 002_btv_sync_rls.sql
-- Tenant helper, fail-closed ENABLE + FORCE RLS, minimal grants,
-- and append-only sync_runs. Applied as the owner role (btv_sync_owner).

CREATE OR REPLACE FUNCTION btv_sync.current_tenant_id() RETURNS text
LANGUAGE sql STABLE
SET search_path = pg_catalog, btv_sync
AS $$
  SELECT NULLIF(btrim(current_setting('app.current_tenant_id', true)), '')
$$;

REVOKE ALL ON SCHEMA btv_sync FROM PUBLIC;
GRANT USAGE ON SCHEMA btv_sync TO btv_sync_app;
GRANT EXECUTE ON FUNCTION btv_sync.current_tenant_id() TO btv_sync_app;

ALTER TABLE btv_sync.sync_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE btv_sync.sync_sources FORCE ROW LEVEL SECURITY;
ALTER TABLE btv_sync.sync_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE btv_sync.sync_runs FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON btv_sync.sync_sources
  USING (tenant_id = btv_sync.current_tenant_id())
  WITH CHECK (tenant_id = btv_sync.current_tenant_id());

CREATE POLICY tenant_isolation ON btv_sync.sync_runs
  USING (tenant_id = btv_sync.current_tenant_id())
  WITH CHECK (tenant_id = btv_sync.current_tenant_id());

GRANT SELECT, INSERT, UPDATE ON btv_sync.sync_sources TO btv_sync_app;

GRANT SELECT, INSERT ON btv_sync.sync_runs TO btv_sync_app;
GRANT USAGE, SELECT ON SEQUENCE btv_sync.sync_runs_id_seq TO btv_sync_app;

REVOKE UPDATE, DELETE ON btv_sync.sync_runs FROM btv_sync_app;
