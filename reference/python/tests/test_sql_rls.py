"""S6 — PostgreSQL 16 RLS, fail-closed, append-only sync_runs, vocabulary and caps.

Skipped unless BTV_SYNC_PG_DSN is set. In CI it is mandatory.
Requires scram-sha-256 (no trust) and a non-superuser owner role.
Ephemeral passwords are generated at runtime (secrets.token_hex).
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

import pytest

DSN = os.environ.get("BTV_SYNC_PG_DSN")

pytestmark = pytest.mark.skipif(not DSN, reason="BTV_SYNC_PG_DSN not set")

if DSN:
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    from psycopg.types.json import Jsonb
else:  # pragma: no cover - collection when skipped
    psycopg = None  # type: ignore[assignment]
    sql = None  # type: ignore[assignment]
    conninfo_to_dict = None  # type: ignore[assignment]
    make_conninfo = None  # type: ignore[assignment]
    Jsonb = None  # type: ignore[assignment]

REPO_ROOT = Path(__file__).resolve().parents[3]
SQL_DIR = REPO_ROOT / "sql"

LOOPBACK = {"127.0.0.1", "::1"}
WEAK_METHODS = {"trust", "password", "md5"}

RUN_INSERT = (
    "INSERT INTO btv_sync.sync_runs "
    "(tenant_id, connector_id, sync_domain, source_kind, status, "
    "started_at, finished_at, failed_refs) "
    "VALUES (%s, 'c1', %s, %s, 'ok', now(), now(), %s)"
)
SOURCE_INSERT = (
    "INSERT INTO btv_sync.sync_sources "
    "(tenant_id, connector_id, sync_domain, source_kind) VALUES (%s, %s, %s, %s)"
)


@pytest.fixture(scope="module")
def pg():
    """Provision roles/schema/tables once; yield DSNs for owner and app."""
    assert DSN is not None
    admin = psycopg.connect(DSN, autocommit=True)
    try:
        # Clean slate for repeatable local runs.
        admin.execute("DROP SCHEMA IF EXISTS btv_sync CASCADE")
        admin.execute("DROP ROLE IF EXISTS btv_sync_app")
        admin.execute("DROP ROLE IF EXISTS btv_sync_owner")

        # 000 — role template (btv_sync_app NOLOGIN).
        admin.execute((SQL_DIR / "000_roles_template.sql").read_text(encoding="utf-8"))

        # Owner role: non-superuser, no BYPASSRLS, no login needed.
        admin.execute(
            "CREATE ROLE btv_sync_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
        )

        dbname = admin.execute("SELECT current_database()").fetchone()[0]
        admin.execute(
            sql.SQL("GRANT CREATE ON DATABASE {} TO btv_sync_owner").format(sql.Identifier(dbname))
        )

        # 001 + 002 applied as the non-superuser owner role.
        admin.execute("SET ROLE btv_sync_owner")
        try:
            admin.execute((SQL_DIR / "001_btv_sync_core.sql").read_text(encoding="utf-8"))
            admin.execute((SQL_DIR / "002_btv_sync_rls.sql").read_text(encoding="utf-8"))
        finally:
            admin.execute("RESET ROLE")

        # Ephemeral login password for btv_sync_app (never hardcoded).
        app_password = secrets.token_hex(12)
        admin.execute(
            sql.SQL("ALTER ROLE btv_sync_app LOGIN PASSWORD {}").format(sql.Literal(app_password))
        )

        base = conninfo_to_dict(DSN)
        app_params = dict(base)
        app_params["user"] = "btv_sync_app"
        app_params["password"] = app_password
        app_dsn = make_conninfo("", **app_params)

        # Confirm password_encryption is scram-sha-256 (no trust).
        enc = admin.execute("SHOW password_encryption").fetchone()[0]
        yield {
            "admin": admin,
            "app_dsn": app_dsn,
            "password_encryption": enc,
        }
    finally:
        try:
            dbname = admin.execute("SELECT current_database()").fetchone()[0]
            admin.execute(
                "DO $$ BEGIN "
                "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'btv_sync_owner') THEN "
                f"REVOKE CREATE ON DATABASE {dbname} FROM btv_sync_owner; "
                "END IF; END $$;"
            )
            admin.execute("DROP SCHEMA IF EXISTS btv_sync CASCADE")
            admin.execute("DROP ROLE IF EXISTS btv_sync_app")
            admin.execute("DROP ROLE IF EXISTS btv_sync_owner")
        finally:
            admin.close()


def _app_connect(app_dsn: str):
    return psycopg.connect(app_dsn, autocommit=True)


def _set_tenant(conn, tenant: str) -> None:
    conn.execute("SELECT set_config('app.current_tenant_id', %s, false)", (tenant,))


def _insert_run(
    conn,
    tenant: str,
    *,
    domain: str = "catalog",
    kind: str = "xml_feed",
    failed_refs=None,
) -> None:
    refs = Jsonb(failed_refs) if failed_refs is not None else None
    conn.execute(RUN_INSERT, (tenant, domain, kind, refs))


def test_password_encryption_is_scram(pg) -> None:
    assert pg["password_encryption"] == "scram-sha-256"


def test_pg_hba_non_loopback_tcp_rules_are_not_weak(pg) -> None:
    rows = (
        pg["admin"]
        .execute(
            "SELECT type, address, auth_method FROM pg_hba_file_rules "
            "WHERE type IN ('host', 'hostssl', 'hostnossl', 'hostgssenc', 'hostnogssenc')"
        )
        .fetchall()
    )
    assert rows, "no TCP rules found in pg_hba_file_rules"
    offenders = [row for row in rows if row[1] not in LOOPBACK and row[2] in WEAK_METHODS]
    assert offenders == []


def test_guc_absent_fail_closed_select(pg) -> None:
    with _app_connect(pg["app_dsn"]) as conn:
        row = conn.execute("SELECT count(*) FROM btv_sync.sync_sources").fetchone()
        assert row[0] == 0


def test_guc_empty_string_fail_closed_select(pg) -> None:
    with _app_connect(pg["app_dsn"]) as conn:
        conn.execute("SET app.current_tenant_id = ''")
        row = conn.execute("SELECT count(*) FROM btv_sync.sync_sources").fetchone()
        assert row[0] == 0


def test_guc_absent_blocks_write(pg) -> None:
    with _app_connect(pg["app_dsn"]) as conn:
        with pytest.raises(psycopg.Error):
            conn.execute(
                "INSERT INTO btv_sync.sync_sources "
                "(tenant_id, connector_id, sync_domain, source_kind) "
                "VALUES ('tenant_a', 'c1', 'catalog', 'xml_feed')"
            )


def test_tenant_isolation_select_and_cross_tenant_insert(pg) -> None:
    with _app_connect(pg["app_dsn"]) as conn:
        conn.execute("SET app.current_tenant_id = 'tenant_a'")
        conn.execute(
            "INSERT INTO btv_sync.sync_sources "
            "(tenant_id, connector_id, sync_domain, source_kind) "
            "VALUES ('tenant_a', 'c1', 'catalog', 'xml_feed')"
        )
        conn.execute("SET app.current_tenant_id = 'tenant_b'")
        conn.execute(
            "INSERT INTO btv_sync.sync_sources "
            "(tenant_id, connector_id, sync_domain, source_kind) "
            "VALUES ('tenant_b', 'c1', 'catalog', 'xml_feed')"
        )
        conn.execute("SET app.current_tenant_id = 'tenant_a'")
        rows = conn.execute("SELECT tenant_id FROM btv_sync.sync_sources").fetchall()
        assert rows == [("tenant_a",)]

        # Cross-tenant insert must fail.
        with pytest.raises(psycopg.Error) as excinfo:
            conn.execute(
                "INSERT INTO btv_sync.sync_sources "
                "(tenant_id, connector_id, sync_domain, source_kind) "
                "VALUES ('tenant_b', 'c2', 'catalog', 'xml_feed')"
            )
        assert "row-level security" in str(excinfo.value)

        # Tenant A must not be able to update Tenant B's rows (0 affected).
        cur = conn.execute(
            "UPDATE btv_sync.sync_sources SET etag = 'x' WHERE tenant_id = 'tenant_b'"
        )
        assert cur.rowcount == 0


def test_sync_runs_is_append_only(pg) -> None:
    with _app_connect(pg["app_dsn"]) as conn:
        conn.execute("SET app.current_tenant_id = 'tenant_a'")
        conn.execute(
            "INSERT INTO btv_sync.sync_runs "
            "(tenant_id, connector_id, sync_domain, source_kind, status, started_at, finished_at) "
            "VALUES ('tenant_a', 'c1', 'catalog', 'xml_feed', 'ok', now(), now())"
        )
        with pytest.raises(psycopg.Error) as upd:
            conn.execute("UPDATE btv_sync.sync_runs SET status = 'failed'")
        assert "permission denied" in str(upd.value)
        with pytest.raises(psycopg.Error) as dele:
            conn.execute("DELETE FROM btv_sync.sync_runs")
        assert "permission denied" in str(dele.value)


def test_sync_runs_cross_tenant_isolation(pg) -> None:
    with _app_connect(pg["app_dsn"]) as conn:
        _set_tenant(conn, "tenant_a")
        _insert_run(conn, "tenant_a")
        _set_tenant(conn, "tenant_b")
        _insert_run(conn, "tenant_b")
        rows = conn.execute("SELECT DISTINCT tenant_id FROM btv_sync.sync_runs").fetchall()
        assert rows == [("tenant_b",)]
        with pytest.raises(psycopg.Error) as excinfo:
            _insert_run(conn, "tenant_a")
        assert "row-level security" in str(excinfo.value)


@pytest.mark.parametrize("domain,kind", [("bogus", "xml_feed"), ("catalog", "bogus")])
def test_db_rejects_invalid_vocabulary_in_sync_runs(pg, domain: str, kind: str) -> None:
    with _app_connect(pg["app_dsn"]) as conn:
        _set_tenant(conn, "tenant_a")
        with pytest.raises(psycopg.errors.CheckViolation):
            _insert_run(conn, "tenant_a", domain=domain, kind=kind)


@pytest.mark.parametrize("domain,kind", [("bogus", "xml_feed"), ("catalog", "bogus")])
def test_db_rejects_invalid_vocabulary_in_sync_sources(pg, domain: str, kind: str) -> None:
    with _app_connect(pg["app_dsn"]) as conn:
        _set_tenant(conn, "tenant_a")
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(SOURCE_INSERT, ("tenant_a", "c-bad", domain, kind))


def test_db_accepts_500_and_rejects_501_failed_refs(pg) -> None:
    refs = [f"SYNTH-REF-{i:05d}" for i in range(500)]
    with _app_connect(pg["app_dsn"]) as conn:
        _set_tenant(conn, "tenant_a")
        _insert_run(conn, "tenant_a", failed_refs=refs)
        with pytest.raises(psycopg.errors.CheckViolation):
            _insert_run(conn, "tenant_a", failed_refs=[*refs, "SYNTH-REF-00500"])
        with pytest.raises(psycopg.errors.CheckViolation):
            _insert_run(conn, "tenant_a", failed_refs={"not": "an array"})


def test_no_sync_item_states_table_exists(pg) -> None:
    with _app_connect(pg["app_dsn"]) as conn:
        row = conn.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema = 'btv_sync' AND table_name = 'sync_item_states'"
        ).fetchone()
        assert row[0] == 0
