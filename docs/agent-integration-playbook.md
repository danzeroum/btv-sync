# Agent Integration Playbook — `btv-sync` in a FastAPI + PostgreSQL 16 + Alembic host

This guide shows how a host application integrates `btv-sync` without duplicating business state. The host owns fetching, parsing, persistence, authentication and audit. `btv-sync` owns the contracts, the freshness model and the breaker decision.

---

## 1. Mental model

```
host SyncAdapter.fetch()  ->  parse (hardened)  ->  build report + items
                                                        |
                                          evaluate_circuit_breaker(...)
                                                        |
                              proceed / trip_circuit / human_override
                                                        |
                          host persists resources + item-state on its own tables
                          host appends a sync_runs row (SyncRunStore)
                          host records overrides (SyncAuditSink)
```

`btv-sync` ships **no table for per-item state**. The `btv.sync.item-state.v1` model is the envelope the host writes onto its own resource rows.

---

## 2. Database setup (Alembic + PostgreSQL 16)

1. Apply `sql/000_roles_template.sql` once (role `btv_sync_app`, NOLOGIN).
2. In an Alembic migration, apply `sql/001_btv_sync_core.sql` then `sql/002_btv_sync_rls.sql` **in that order**, as a non-superuser owner role (`btv_sync_owner`).
3. Never create `btv_sync_reader`. Never create `sync_item_states`.
4. Run the app connected as `btv_sync_app` (with login granted out-of-band by ops, not hardcoded).

### Setting the tenant GUC

Every transaction that touches `btv_sync` must set the GUC:

```python
with engine.begin() as conn:
    conn.execute(text("SELECT set_config('app.current_tenant_id', :tid, true)"), {"tid": tenant_id})
    # ... queries ...
```

If the GUC is absent or empty, RLS is **fail-closed** — zero rows visible and writes blocked.

---

## 3. Plugar um `SyncAdapter` de feed XML (VRSync)

```python
from btv_sync import SyncAdapter

class VrsyncAdapter:
    def __init__(self, http, allowlist: set[str]):
        self.http = http
        self.allowlist = allowlist

    def fetch(self, connector_id: str, etag: str | None, last_modified: str | None):
        url = self._resolve(connector_id)
        resp = self.http.get(url, headers={"If-None-Match": etag or ""}, timeout=15)
        if resp.status_code == 304:
            return None                      # -> status="not_modified"
        # Harden before parse: no DTD, no external entities, cap decompressed bytes.
        self._assert_safe_xml(resp.content)
        return {"etag": resp.headers.get("ETag"), "body": resp.content}
```

Rules:
- `304` maps to `status="not_modified"` **only** — never a boolean field.
- Never parse untrusted XML without the checks in `spec/HOST-SECURITY-CHECKLIST.md`.
- Revalidate redirects against the allow-list (anti-SSRF).

---

## 4. Plugar um `SyncAdapter` de iCal

Same shape: return `None` on `304`, cap payload size and line count, reject `ATTACH`/`URL` to private hosts.

---

## 5. Persistir `item-state` na tabela de recursos do host

On the host resource table (e.g., `properties`), store the envelope keyed by `(tenant_id, sync_domain, external_ref)` so domains never collide:

```python
from btv_sync import ItemState, canonical_item_hash

state = ItemState(
    external_ref=ref,                 # opaque, Zero-PII
    sync_domain="catalog",
    source_kind="xml_feed",
    item_synced_at=now,
    content_hash=canonical_item_hash(payload),
    hash_algorithm="sha256",
    status="ok",
)
# write state fields onto your own resource row
```

Use `compare_item_delta(previous_hash, payload)` to skip unchanged items.

---

## 6. Decisão do disjuntor e relatório

```python
from btv_sync import SyncPolicy, SyncReport, evaluate_circuit_breaker

policy = SyncPolicy(
    sync_domain="catalog", max_age_seconds=3600,
    max_drop_pct=50, min_drop_count=5,
)
decision = evaluate_circuit_breaker(
    previous_active_count=source.last_active_count,
    incoming_count=len(valid_items),
    policy=policy,
    batch_status=batch_status,
)
if decision.action == "trip_circuit":
    # do NOT delete/overwrite active resources; record a circuit_open run
    ...
report = SyncReport(
    schema_version="btv.sync.report.v1",
    connector_id=connector_id, sync_domain="catalog", source_kind="xml_feed",
    started_at=started, finished_at=finished,
    status=batch_status, items_ok=len(valid_items), items_failed=len(failed),
    failed_refs=failed_refs or None, error_class=error_class,
    last_success_at=last_success_at,
)
```

---

## 7. Integração com `btv-qr` por contrato

No import. Share only:
- the 7 `source_kind` values (`crm`, `erp`, `manual`, `registry`, `sensor`, `xml_feed`, `ical`);
- `last_sync_at` (UTC `TIMESTAMPTZ`) written on the host resource;
- `external_refs` used as `item-state.external_ref`;
- `tenant_id` and the `app.current_tenant_id` GUC.

---

## 8. Override humano auditável

The host authenticates the operator. Only then:

```python
decision = evaluate_circuit_breaker(
    prev, incoming, policy,
    force_override=True,
    force_reason="confirmed mass removal after inventory audit",
    actor_id=verified_operator_id,
)
assert decision.action == "human_override"
audit_sink.record_override(connector_id, "catalog", verified_operator_id, reason, decision, policy)
```

`btv-sync` never authenticates `actor_id`.

---

## 9. Testar em TDD

1. Write the invalid example first (`examples/invalid/...`) and assert rejection.
2. Add the valid example and assert acceptance + parity (`test_schemas.py`, `test_schema_parity.py`).
3. Unit-test freshness and breaker branches (`test_freshness.py`, `test_circuit_breaker.py`).
4. For DB behaviour, run `tests/test_sql_rls.py` against a throwaway Postgres 16 container with `scram-sha-256` and an ephemeral password (`secrets.token_hex(12)`).
