# Host Security Checklist — one page for adapter implementers

> The adapter is the **first and primary line of defense**. `btv_sync.redaction` is defense in depth and does not replace these checks.

## 1. XML / VRSync feeds

- [ ] **Disable DTDs and external entities** (anti-XXE): reject `<!DOCTYPE ...>` before parsing.
- [ ] **Anti-XML Bomb / billion laughs**: cap entity expansion; reject deeply nested or huge entity counts.
- [ ] **Limit decompressed bytes**: enforce a maximum *uncompressed* size while streaming (do not trust `Content-Length` or gzip header).
- [ ] Use a hardened parser configuration (e.g., `defusedxml`-style: no external entities, no network access during parse).

## 2. iCal feeds

- [ ] Cap total payload bytes and line count.
- [ ] Reject or strip unexpected `ATTACH`/`URL` properties that point to private hosts.

## 3. Network / SSRF

- [ ] **Allow-list** schemes (`https`) and hosts per connector.
- [ ] **Revalidate every redirect** against the allow-list — never follow a redirect blindly (anti-SSRF).
- [ ] Block requests to loopback, link-local, and RFC1918/metadata ranges.
- [ ] Set connect and read timeouts; cap redirect count.

## 4. Credentials and logs

- [ ] Never log raw URLs with credentials or query tokens; call `sanitize_url_for_log(url)` before logging.
- [ ] Never persist secrets in `sync_runs`, `failed_refs`, or `error_summary`.
- [ ] Run `assert_zero_pii_or_secrets(...)` on anything leaving the adapter toward a report or log.

## 5. Tenancy

- [ ] Always set `app.current_tenant_id` for the transaction; never rely on defaults.
- [ ] Verify `actor_id` on every human override before calling the breaker with `force_override=True`.
- [ ] Record the override decision in the host `SyncAuditSink`.

## 6. Data honesty

- [ ] Absence = `None`; literal `0` = `0`; never treat transient zero-media as deletion of valid local media.
- [ ] Reject `float` in payloads destined for `canonical_item_hash`.
