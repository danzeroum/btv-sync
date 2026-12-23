# AGENTS.md — `btv-sync`

> Standard: `BTV-SYNC-STD-001` v0.1.1 | Package: `btv-sync` 0.1.1

This file is the operating checklist for any agent (human or automated) working in this repository. Read it before touching code, SQL, schemas, or examples.

---

## Reading order

1. `README.md` — analogy, scope, what `btv-sync` is **not**.
2. `spec/BTV-SYNC-STD-001.md` — the 6 normative rules (S1–S6).
3. `spec/HOST-SECURITY-CHECKLIST.md` — adapter-side security (XXE, SSRF, bombs).
4. `schemas/*.schema.json` — the 4 machine-readable contracts.
5. `sql/000 → 001 → 002` — linear migration order.
6. `reference/python/src/btv_sync/` — reference implementation.
7. `reference/python/tests/` — the executable contract.
8. `docs/agent-integration-playbook.md` — FastAPI + Postgres 16 + Alembic host guide.

---

## MUST

- **Keep runtime lean.** `btv_sync` runtime dependency is only `pydantic>=2,<3`. No `httpx`, `lxml`, `sqlalchemy`, `psycopg` at runtime. Test-only tooling goes under `[project.optional-dependencies] dev`.
- **Keep JSON Schema ↔ Pydantic parity.** Any change to a schema MUST be mirrored in `models.py` and proven by `tests/test_schema_parity.py`.
- **Keep version parity.** `pyproject.toml` `version`, `btv_sync.__version__`, package metadata, and the smoke-install assertion in `.github/workflows/ci.yml` MUST all equal the current version (`0.1.1`).
- **Keep SQL linear.** Apply `000 → 001 → 002` in order. Never add tables beyond `sync_sources` and `sync_runs`.
- **Keep RLS fail-closed.** Every table has `tenant_id` + `ENABLE` + `FORCE ROW LEVEL SECURITY`, keyed on `NULLIF(btrim(current_setting('app.current_tenant_id', true)), '')`.
- **Keep `sync_runs` append-only.** `REVOKE UPDATE, DELETE ON btv_sync.sync_runs FROM btv_sync_app`.
- **Keep `status = "not_modified"`** as the *only* representation of HTTP 304. Never introduce a boolean `not_modified` field.
- **Keep freshness computed on read.** Never store `data_freshness` as `"fresh"`.
- **Keep `failed_refs` bounded.** At most 500 entries (JSON Schema, Pydantic, and SQL). Truncate with `cap_failed_refs()` and keep the real total in `items_failed`.
- **Keep `canonical_item_hash` float-free.** Reject `float`; normalize NFC; sort keys recursively; distinguish `0`, `None`, `False`, `""`.
- **Keep examples synthetic.** Zero real client names, domains, IPs, credentials, or PII.
- **Remember the host authenticates `actor_id`.** `btv-sync` never authenticates the actor. The host verifies the operator and MUST record every `human_override` decision in its `SyncAuditSink`.
- **Remember per-item state lives on the host resource.** The `btv.sync.item-state.v1` contract is the only artifact here; there is no `sync_item_states` table.
- **Treat `redaction.py` as defense in depth.** It does not replace validation in the host adapter.

---

## MUST NOT

- **Do not create a `sync_item_states` table** or duplicate host business-resource state.
- **Do not import or depend on `btv-qr` in code.** Interoperability is by contract only.
- **Do not implement** HTTP clients, XML/VRSync parsers, iCal parsers, DB drivers, web panels, schedulers, job queues, or credential vaults.
- **Do not create a `btv_sync_reader` role.** Only `btv_sync_app` exists.
- **Do not hardcode passwords, tokens, domains, IPs, or client names.** Ephemeral passwords are generated at runtime with `secrets.token_hex(12)`.
- **Do not use `trust` or a fixed `POSTGRES_PASSWORD` in tests/CI.** Use `scram-sha-256` with an ephemeral password.
- **Do not add a boolean `not_modified` field** to any schema or model.
- **Do not store a static `data_freshness` field** in the report.
- **Do not relax `additionalProperties: false`** on the 4 schemas.
- **Do not allow floats in the canonical hash.**
- **Do not create a git remote, push, or tag** without explicit instruction.
- **Do not ship real data.** Every fixture and example is synthetic.

---

## Package vs. host boundary (exact)

| Concern | `btv-sync` (this package) | Host application |
|---------|--------------------------|------------------|
| Fetch external data | ❌ | ✅ (`SyncAdapter.fetch`)
| Parse XML/VRSync/iCal | ❌ | ✅ (adapter + security checklist)
| Persist business resources | ❌ | ✅ (host tables)
| Per-item state | ❌ (contract only) | ✅ (`btv.sync.item-state.v1` on the resource)
| Provenance / freshness model | ✅ | consumes
| Circuit breaker decision | ✅ (`evaluate_circuit_breaker`) | applies decision, persists to `sync_runs`
| Truncate `failed_refs` to 500 | ✅ (`cap_failed_refs`) | calls it before building the report
| Batch report contract | ✅ (`btv.sync.report.v1`) | emits
| Authenticate `actor_id` | ❌ | ✅ (host verifies operator)
| Audit sink for overrides | ✅ protocol (`SyncAuditSink`) | ✅ implementation (mandatory on `human_override`)
| Multi-tenant RLS | ✅ (SQL + GUC) | ✅ sets `app.current_tenant_id`
| Defense-in-depth redaction | ✅ (`redaction.py`) | ✅ primary validation in adapter
| Forensic signing / rate limit | ❌ | ❌ (out of scope)

---

## Commit hygiene

Split commits by concern: `docs/spec`, `schemas/examples`, `sql`, `python`, `ci`. Validate before every commit: `pytest`, `ruff check`, `ruff format --check`, smoke install, and (when Postgres is available) `test_sql_rls.py`.
