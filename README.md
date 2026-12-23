# btv-sync

**`btv-sync` is the time clock and the circuit breaker of any external data intake.**

It answers: *what came in, where from, when it was last confirmed, what failed, and when to trip before damage is done* — without dictating how host resources are fetched, parsed, or persisted.

> Standard: **`BTV-SYNC-STD-001` v0.1.1**
> Runtime: Python 3.11+ | only `pydantic>=2,<3` at runtime

---

## The analogy

A factory floor has two safety devices: the **time clock** (who entered, when, and whether they showed up today) and the **circuit breaker** (a deterministic switch that cuts power when a surge would burn the line). `btv-sync` plays both roles for external data:

- **Time clock** — provenance (`source_kind`), freshness (`last_success_at` vs. policy), and a per-run ledger (`sync_runs`).
- **Circuit breaker** — deterministic trip decisions before a suspicious batch (empty or with a sudden drop) deletes valid local state.

---

## What `btv-sync` does NOT do

- It is **not** a connector catalog, ETL platform, scheduler/cron, job queue, or credential vault.
- It does **not** duplicate host business-resource state. There is **no `sync_item_states` table** — per-item state lives on the host resource and exists here only as a **contract** (JSON Schema + Pydantic).
- It does **not** implement HTTP clients, XML/VRSync parsers, iCal parsers, database drivers, or web panels.
- It does **not** import or depend on `btv-qr` in code — interoperability is **100% by contract** (`source_kind`, `last_sync_at`, `external_refs`, `tenant_id`, and the `app.current_tenant_id` GUC).
- It does **not** authenticate users/operators (`actor_id` in a human override is always verified by the host), implement forensic cryptographic signing (Ed25519/BLAKE3), or rate limiting.

---

## The 6 normative rules (`BTV-SYNC-STD-001`)

| Rule | Summary |
|------|---------|
| **S1** | Provenance (`sync_domain` + `source_kind`), UTC `TIMESTAMPTZ` timestamps, and `HTTP 304 Not Modified` represented **exclusively** as `status = "not_modified"` (no boolean `not_modified` field). |
| **S2** | Freshness is **computed on read**, never stored as `"fresh"`. `manual_exempt` for `manual` sources; `unknown` for `None`/future `last_success_at`; otherwise `fresh` vs. `stale` by `max_age_seconds`. |
| **S3** | Partial failure never takes the whole batch down: `items_ok`, `items_failed` (always the real total), optional opaque `failed_refs` (a sample of at most 500, see `cap_failed_refs`), and `error_class`. The `btv.sync.item-state.v1` contract is per host resource + domain. |
| **S4** | Deterministic circuit breaker: `not_modified` → proceed; first cycle → proceed; empty batch with active catalog → trip (when `block_on_empty`); drop trips only when **both** percentage **and** absolute floor are exceeded; auditable human override (also for an empty batch) requires `force_reason` **and** `actor_id`, and the host must audit it. |
| **S5** | Cross-language canonical hash: **no `float`**, Unicode **NFC** normalization, recursive key sort, strict distinction between `0`, `None`, `False`, `""`. |
| **S6** | Multi-tenant isolation with `tenant_id` + `FORCE ROW LEVEL SECURITY` fail-closed (`NULLIF(btrim(current_setting('app.current_tenant_id', true)), '')`). `redaction.py` is **defense in depth** — it does **not** replace validation in the host adapter. |

---

## Important note on `redaction.py`

`btv_sync.redaction` is **defense in depth**. It sanitizes URLs (removing `user:pass@` and sensitive query parameters) and detects leaked tokens, e-mails, phones, and valid CPF/CNPJ check digits. **It is not a substitute for validation/redaction in the host adapter.** The host adapter is the first and primary line of defense.

---

## SQL linear order

Apply migrations in strict order — do not skip or reorder:

```
sql/000_roles_template.sql   → role btv_sync_app (NOLOGIN, no SUPERUSER/BYPASSRLS)
sql/001_btv_sync_core.sql    → schema btv_sync + 2 tables (sync_sources, sync_runs)
sql/002_btv_sync_rls.sql     → current_tenant_id(), ENABLE + FORCE RLS, grants, append-only
```

**Only 2 tables exist:** `sync_sources` (policy/pointer) and `sync_runs` (append-only history). **No `sync_item_states` table.**

The SQL defaults for the circuit breaker (`max_drop_pct = 50`, `min_drop_count = 5`) are conservative starting values; each host declares its own explicit values.

---

## Installation (Python reference implementation)

```bash
pip install "git+https://github.com/danzeroum/btv-sync.git@v0.1.1#subdirectory=reference/python"
```

> **Available after the `v0.1.1` tag is published.** Until then, install from a local checkout:
> ```bash
> pip install ./reference/python
> ```

---

## Interoperability with `btv-qr@v0.1.1`

`btv-sync` and `btv-qr` share the **same 7 `source_kind` values**:

`crm`, `erp`, `manual`, `registry`, `sensor`, `xml_feed`, `ical`

Interoperability is by **contract only**:

- `source_kind` — 7 shared values;
- `last_sync_at` — UTC `TIMESTAMPTZ`, written to the host resource;
- `external_refs` — opaque references used as `item-state.external_ref`;
- `tenant_id` — same tenant key on every row;
- `app.current_tenant_id` — the canonical GUC both packages read.

No code import between the two packages is needed or desired.

---

## Repository map

```
spec/         BTV-SYNC-STD-001.md, HOST-SECURITY-CHECKLIST.md
schemas/      4 JSON Schema Draft 2020-12 contracts
examples/     valid + invalid payloads (synthetic data only)
sql/          000 → 001 → 002 (linear, Postgres 16)
reference/    Python reference implementation (btv_sync)
docs/         host integration playbook
AGENTS.md     MUST / MUST NOT checklist for agents
llms.txt      machine-friendly index
```

---

## License

Apache-2.0 — see [`LICENSE`](LICENSE).
