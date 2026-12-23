# BTV-SYNC-STD-001 — Synchronization Provenance, Freshness & Circuit Breaker Standard

**Version:** 0.1.1
**Status:** Normative
**Package:** `btv-sync`

---

## 1. Scope and analogy

`btv-sync` is the **time clock** and the **circuit breaker** of any external data intake. It records what came in, where from, when it was last confirmed, what failed, and when to trip before damage is done — without dictating how host resources are fetched, parsed, or persisted.

**Golden rule:** if something does not help standardize provenance, freshness, partial failure, idempotency, or the circuit breaker of synchronizations, it is **out of scope**.

### 1.1 Out of scope (normative)

`btv-sync` does **not**:

- act as a connector catalog, ETL platform, scheduler/cron, job queue, or credential vault;
- duplicate host business-resource state (there is **no `sync_item_states` table**; per-item state lives on the host resource and exists here only as a **contract**, `btv.sync.item-state.v1`);
- implement HTTP clients, XML/VRSync parsers, iCal parsers, database drivers, or web panels;
- import or depend on `btv-qr` in code — interoperability is **100% by contract** (`source_kind`, `last_sync_at`, `external_refs`, `tenant_id`, GUC `app.current_tenant_id`);
- authenticate users/operators (`actor_id` in a human override is always verified by the host), implement forensic cryptographic signing (Ed25519/BLAKE3), or rate limiting.

---

## 2. Vocabulary

| Term | Meaning |
|------|---------|
| `sync_domain` | Business domain of the synchronization: `catalog`, `calendar`, `rates`, `inventory`, `registry`, `custom`. |
| `source_kind` | Provenance class of the data: `crm`, `erp`, `manual`, `registry`, `sensor`, `xml_feed`, `ical`. **The same 7 values as `btv-qr@v0.1.1`.** |
| `connector_id` | Host-defined identifier of the configured connector instance. |
| `last_success_at` | UTC `TIMESTAMPTZ` of the last confirmed successful synchronization (including a `304`). |
| `batch_status` | Outcome of one synchronization run: `ok`, `not_modified`, `partial`, `failed`, `circuit_open`. |
| `policy` | Declared per tenant/domain thresholds: `max_age_seconds`, `max_drop_pct`, `min_drop_count`, `block_on_empty`, `allow_manual_exempt`. |
| `item-state` | Minimal per-resource envelope the host persists on its own resource. |
| `circuit_decision` | Deterministic breaker output: `proceed`, `trip_circuit`, `human_override`. |

---

## 3. S1 — Provenance, Domain, and Unique `not_modified`

- Every run belongs to a `sync_domain` and a `source_kind`.
- All timestamps are `TIMESTAMPTZ` in UTC: `started_at`, `finished_at`, `last_success_at`.
- **`HTTP 304 Not Modified` is represented exclusively by `status = "not_modified"`.** There is **no boolean `not_modified` field** — a boolean would allow contradictory states (`status="ok"` + `not_modified=true`).
- A `not_modified` cycle:
  - renews `last_success_at`;
  - preserves the previous active-item count;
  - never trips the circuit breaker.

### 3.1 `source_kind` values (shared with `btv-qr@v0.1.1`)

`crm` · `erp` · `manual` · `registry` · `sensor` · `xml_feed` · `ical`

---

## 4. S2 — Freshness Computed on Read

- The batch report **forbids** a static `data_freshness` field. Freshness is **never** stored as `"fresh"`.
- Freshness is computed deterministically **at read time** with an injectable UTC `now`, comparing `now - last_success_at` against `policy.max_age_seconds`.

### 4.1 Algorithm

```
evaluate_freshness(last_success_at, policy, source_kind, now):

  1. if source_kind == "manual" and policy.allow_manual_exempt:
         return "manual_exempt"
  2. if last_success_at is None:
         return "unknown"
  3. if last_success_at > now:
         return "unknown"            # clock skew / clock ahead
  4. if (now - last_success_at) <= policy.max_age_seconds:
         return "fresh"
  5. return "stale"
```

### 4.2 Per-domain usage

- `catalog` — freshness reflects how recent the catalog pointer is; compared against `max_age_seconds` (typically hours).
- `calendar` — freshness reflects the last confirmed iCal fetch; 304 renews `last_success_at`.
- `rates` — freshness reflects the last confirmed rate feed; short `max_age_seconds`.

The algorithm is domain-agnostic; the domain only supplies the policy values and the `source_kind`.

### 4.3 Clock skew and null

- `last_success_at is None` → `unknown`.
- `last_success_at > now` → `unknown` (a clock ahead must not be reported as fresh).

### 4.4 Manual exemption

When `source_kind == "manual"` and `policy.allow_manual_exempt` is `true`, freshness is `manual_exempt` regardless of `last_success_at`. Manual edits have no external clock.

---

## 5. S3 — Partial Failure and Opaque Per-Item Tracing

### 5.1 Batch status

`ok` | `not_modified` | `partial` | `failed` | `circuit_open`

### 5.2 Partial failure

An invalid item **never** takes the whole batch down. The report records:

- `items_ok` — count of valid items;
- `items_failed` — **total** count of failed items (always the real number);
- optional `failed_refs` — **opaque** external references (Zero-PII), a **bounded sample of at most 500 entries**;
- `error_class` — `none`, `timeout`, `auth`, `schema_mismatch`, `source_unavailable`, `circuit_breaker`, `internal`.

`failed_refs` is a sample, not an exhaustive list. A report with more than 500 `failed_refs` is invalid (JSON Schema `maxItems: 500`, Pydantic `max_length=500`). Hosts with more failures MUST truncate before building the report — the reference helper `cap_failed_refs(refs)` returns `(refs[:500], truncated)` — and keep the real total in `items_failed`. This way a large failure never prevents the run from being recorded.

### 5.3 Item-state contract (`btv.sync.item-state.v1`)

The host persists the minimal envelope on its **own** resource table, keyed so that domains cannot collide (e.g., `catalog` vs. `calendar`):

| Field | Meaning |
|-------|---------|
| `external_ref` | Opaque external reference (Zero-PII). |
| `sync_domain` | Domain the reference was synced under. |
| `source_kind` | Provenance class. |
| `item_synced_at` | UTC `TIMESTAMPTZ` of the item's last confirmed sync. |
| `content_hash` | Canonical hash of the item payload. |
| `hash_algorithm` | Default `"sha256"`. |
| `status` | Item-level status. |

`btv-sync` ships the schema and the Pydantic model only; it ships **no table**.

---

## 6. S4 — Deterministic Circuit Breaker (Fail-Secure)

### 6.1 Decision precedence (exact)

```
evaluate_circuit_breaker(previous_active_count, incoming_count, policy,
                         batch_status="ok", force_override=False,
                         force_reason=None, actor_id=None):

  1. if batch_status == "not_modified":
         return proceed, reason_code="not_modified"
  2. if previous_active_count is None or previous_active_count == 0:
         return proceed, reason_code="initial_sync"      # even if incoming_count == 0
  3. if incoming_count == 0 and policy.block_on_empty:
         if force_override:
             require non-empty force_reason and actor_id (else raise ValueError)
             return human_override, reason_code="human_override"
         return trip_circuit, reason_code="empty_incoming_batch"
  4. drop_count = previous_active_count - incoming_count
     drop_pct   = drop_count / previous_active_count * 100
     if drop_count > 0 and drop_pct >= policy.max_drop_pct
        and drop_count >= policy.min_drop_count:
         if force_override:
             require non-empty force_reason and actor_id (else raise ValueError)
             return human_override, reason_code="human_override"
         return trip_circuit, reason_code="drop_threshold_exceeded"
  5. return proceed, reason_code="within_threshold"
```

### 6.2 Rules

- **`batch_status == "not_modified"`** → `proceed` (`reason_code="not_modified"`). Nothing is deactivated.
- **First cycle** (`previous_active_count is None` or `== 0`) → `proceed` (`reason_code="initial_sync"`), even if `incoming_count == 0`.
- **Empty batch with an active catalog** (`previous_active_count > 0` and `incoming_count == 0`): when `policy.block_on_empty` is `true` (default), **trip** (`reason_code="empty_incoming_batch"`) — unless a valid human override is supplied.
- **Sudden drop:** trips (`reason_code="drop_threshold_exceeded"`) **only when both** the percentage **and** the absolute floor are exceeded:
  `drop_pct >= policy.max_drop_pct` **AND** `drop_count >= policy.min_drop_count`.
  This avoids false positives on small catalogs — e.g., `5 → 3` does **not** trip when `min_drop_count = 5`, because `drop_count = 2 < 5`.
- **Auditable human override:** a legitimate mass removal — including a legitimately emptied catalog — proceeds only with `force_override=True` accompanied by a non-empty `force_reason` **and** a non-empty `actor_id` (`action="human_override"`, `reason_code="human_override"`). Authentication of `actor_id` is the **host's** responsibility.

### 6.3 Override validation

`force_override=True` with an empty/`None`/whitespace-only `force_reason` or `actor_id` MUST fail (raise `ValueError`) whenever an override would apply (steps 3 and 4), never silently proceed.

### 6.4 Mandatory audit of overrides

The package only decides. Whenever `action == "human_override"`, the **host MUST** record the decision (`actor_id`, `force_reason`, counts, timestamp) through its `SyncAuditSink` before applying the removal.

### 6.5 Policy defaults are per host

The SQL defaults (`max_drop_pct = 50`, `min_drop_count = 5`) are conservative starting values. Each host declares its own explicit values per tenant/domain (for example, a host may choose `30` percent with its own floor).

---

## 7. S5 — Canonical Cross-Language Hash & Factual Honesty

`canonical_item_hash(payload, algorithm="sha256")` guarantees interoperable idempotency across Python, TypeScript, and Rust.

### 7.1 Rules

- **Forbid `float`.** A `float` raises `TypeError`/`ValueError`. Use `int` or `Decimal`/normalized decimal string — avoiding divergence between `100` and `100.0`.
- **Normalize strings in Unicode NFC.**
- **Sort keys recursively.**
- **Preserve strict distinction** between `0`, `None`, `False`, and `""`.
- Canonical serialization is UTF-8, then hashed with `algorithm` (default `sha256`).

### 7.2 Factual honesty rule (`0 ≠ None ≠ ""`)

For adapters:

- absence of value = `None` (`"não informado"` / "not informed");
- a literal `0` value = explicit `0`;
- a transient zero-media must **never** erase existing valid local media.

The canonical hash enforces this distinction so a payload with `0` and one with `None` or `""` never collide.

---

## 8. S6 — Multi-Tenant Isolation and Zero-PII / Zero-Secrets Defense in Depth

### 8.1 RLS

- Every SQL table uses `tenant_id` + `FORCE ROW LEVEL SECURITY`, fail-closed via:
  `NULLIF(btrim(current_setting('app.current_tenant_id', true)), '')`
- When the GUC is absent or empty, the policy denies all rows.

### 8.2 Redaction (defense in depth)

`redaction.py` is **defense in depth** — it explicitly does **not** replace validation in the host adapter.

- `sanitize_url_for_log(url)` strips `user:pass@` and sensitive query parameters.
- `assert_zero_pii_or_secrets(data)` detects leaked tokens, e-mails, phones, and CPF/CNPJ — **requiring real check-digit validation for CPF and CNPJ**, so numeric `ListingID`s of 11 or 14 digits are not falsely flagged.

---

## 9. Interoperability by contract with `btv-qr@v0.1.1`

| Contract surface | Shared value |
|------------------|--------------|
| `source_kind` | the same 7 values: `crm`, `erp`, `manual`, `registry`, `sensor`, `xml_feed`, `ical` |
| `last_sync_at` | UTC `TIMESTAMPTZ` on the host resource |
| `external_refs` | opaque references used as `item-state.external_ref` |
| `tenant_id` | same tenant key on every row |
| GUC | `app.current_tenant_id` |

No code import between the two packages is required or permitted. The contract is validated by `tests/test_schema_parity.py` against a fixed copy of the 7 `btv-qr@v0.1.1` values.

---

## 10. Changes in 0.1.1

- Human override is accepted for an empty batch (S4, step 3); `reason_code` is `human_override` (the earlier `human_override_override` was a typo).
- `failed_refs` is bounded to 500 entries; `cap_failed_refs()` helper added; `items_failed` keeps the real total.
- SQL files `001` and `002` were edited in place: `0.1.0` was never tagged and has no consumers, so no migration between `0.1.0` and `0.1.1` is provided.
