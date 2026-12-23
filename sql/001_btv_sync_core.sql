-- 001_btv_sync_core.sql
-- Schema btv_sync with exactly TWO tables: sync_sources and sync_runs.
-- There is NO sync_item_states table (per-item state lives on the host resource).
-- Applied as a non-superuser owner role (btv_sync_owner).
-- Vocabulary CHECKs mirror btv_sync.models (SyncDomain, SourceKind); parity is
-- tested by tests/test_sql_vocab_parity.py. failed_refs is capped at 500 entries
-- (MAX_FAILED_REFS); items_failed always carries the real total.

CREATE SCHEMA IF NOT EXISTS btv_sync;

CREATE TABLE btv_sync.sync_sources (
  tenant_id            text        NOT NULL,
  connector_id         text        NOT NULL,
  sync_domain          text        NOT NULL CHECK (sync_domain IN ('catalog', 'calendar', 'rates', 'inventory', 'registry', 'custom')),
  source_kind          text        NOT NULL CHECK (source_kind IN ('crm', 'erp', 'manual', 'registry', 'sensor', 'xml_feed', 'ical')),
  etag                 text,
  last_modified        text,
  last_success_at      timestamptz,
  last_active_count    integer,
  max_age_seconds      integer     NOT NULL DEFAULT 86400 CHECK (max_age_seconds > 0),
  max_drop_pct         numeric     NOT NULL DEFAULT 50 CHECK (max_drop_pct >= 0 AND max_drop_pct <= 100),
  min_drop_count       integer     NOT NULL DEFAULT 5 CHECK (min_drop_count >= 0),
  block_on_empty       boolean     NOT NULL DEFAULT true,
  allow_manual_exempt  boolean     NOT NULL DEFAULT true,
  PRIMARY KEY (tenant_id, connector_id, sync_domain)
);

CREATE TABLE btv_sync.sync_runs (
  id                bigserial   PRIMARY KEY,
  tenant_id         text        NOT NULL,
  connector_id      text        NOT NULL,
  sync_domain       text        NOT NULL CHECK (sync_domain IN ('catalog', 'calendar', 'rates', 'inventory', 'registry', 'custom')),
  source_kind       text        NOT NULL CHECK (source_kind IN ('crm', 'erp', 'manual', 'registry', 'sensor', 'xml_feed', 'ical')),
  status            text        NOT NULL CHECK (status IN ('ok', 'not_modified', 'partial', 'failed', 'circuit_open')),
  items_ok          integer     NOT NULL DEFAULT 0 CHECK (items_ok >= 0),
  items_failed      integer     NOT NULL DEFAULT 0 CHECK (items_failed >= 0),
  failed_refs       jsonb       CHECK (failed_refs IS NULL OR CASE WHEN jsonb_typeof(failed_refs) = 'array' THEN jsonb_array_length(failed_refs) <= 500 ELSE false END),
  error_class       text        NOT NULL DEFAULT 'none' CHECK (error_class IN ('none', 'timeout', 'auth', 'schema_mismatch', 'source_unavailable', 'circuit_breaker', 'internal')),
  circuit_decision  jsonb,
  started_at        timestamptz NOT NULL,
  finished_at       timestamptz NOT NULL,
  last_success_at   timestamptz,
  CHECK (finished_at >= started_at)
);
