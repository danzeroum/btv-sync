"""JSON Schema <-> Pydantic parity and source_kind parity with btv-qr@v0.1.1."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema

from btv_sync import (
    CircuitDecisionModel,
    ItemState,
    SourceKind,
    SyncDomain,
    SyncPolicy,
    SyncReport,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = REPO_ROOT / "schemas"
EXAMPLES = REPO_ROOT / "examples"

# Fixed copy of the 7 source_kind values from btv-qr@v0.1.1.
# Interoperability is 100% by contract; no code import from btv-qr.
BTV_QR_SOURCE_KINDS = ("crm", "erp", "manual", "registry", "sensor", "xml_feed", "ical")


def _schema(name: str) -> dict:
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


def test_source_kind_parity_with_btv_qr() -> None:
    assert tuple(sorted(k.value for k in SourceKind)) == tuple(sorted(BTV_QR_SOURCE_KINDS))
    report_props = _schema("btv.sync.report.v1.schema.json")["properties"]
    assert tuple(sorted(report_props["source_kind"]["enum"])) == tuple(sorted(BTV_QR_SOURCE_KINDS))


def test_source_kind_parity_item_state() -> None:
    props = _schema("btv.sync.item-state.v1.schema.json")["properties"]
    assert tuple(sorted(props["source_kind"]["enum"])) == tuple(sorted(BTV_QR_SOURCE_KINDS))


def _model_field_names(model) -> set[str]:
    return set(model.model_fields.keys())


def test_report_schema_vs_pydantic_fields() -> None:
    props = _schema("btv.sync.report.v1.schema.json")["properties"]
    assert set(props.keys()) == _model_field_names(SyncReport)


def test_policy_schema_vs_pydantic_fields() -> None:
    props = _schema("btv.sync.policy.v1.schema.json")["properties"]
    assert set(props.keys()) == _model_field_names(SyncPolicy)


def test_item_state_schema_vs_pydantic_fields() -> None:
    props = _schema("btv.sync.item-state.v1.schema.json")["properties"]
    assert set(props.keys()) == _model_field_names(ItemState)


def test_circuit_decision_schema_vs_pydantic_fields() -> None:
    props = _schema("btv.sync.circuit-decision.v1.schema.json")["properties"]
    assert set(props.keys()) == _model_field_names(CircuitDecisionModel)


def test_domain_enums_match_between_schema_and_model() -> None:
    expected = {d.value for d in SyncDomain}
    for name in (
        "btv.sync.report.v1.schema.json",
        "btv.sync.policy.v1.schema.json",
        "btv.sync.item-state.v1.schema.json",
    ):
        props = _schema(name)["properties"]
        assert set(props["sync_domain"]["enum"]) == expected


def test_schemas_are_draft_2020_12_and_additional_properties_false() -> None:
    for name in (
        "btv.sync.report.v1.schema.json",
        "btv.sync.policy.v1.schema.json",
        "btv.sync.item-state.v1.schema.json",
        "btv.sync.circuit-decision.v1.schema.json",
    ):
        schema = _schema(name)
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema.get("additionalProperties") is False


def test_report_schema_forbids_freshness_and_not_modified_bool() -> None:
    props = _schema("btv.sync.report.v1.schema.json")["properties"]
    assert "data_freshness" not in props
    assert "not_modified" not in props


def test_report_schema_validates_valid_example() -> None:
    schema = _schema("btv.sync.report.v1.schema.json")
    validator = jsonschema.Draft202012Validator(schema)
    data = json.loads((EXAMPLES / "sync-catalog-vrsync-ok.json").read_text(encoding="utf-8"))
    validator.validate(data)


def test_item_state_roundtrip() -> None:
    data = {
        "external_ref": "SYNTH-REF-0001",
        "sync_domain": "catalog",
        "source_kind": "xml_feed",
        "item_synced_at": "2026-01-10T12:00:00Z",
        "content_hash": "abc123",
        "hash_algorithm": "sha256",
        "status": "ok",
    }
    model = ItemState.model_validate(data)
    assert model.external_ref == "SYNTH-REF-0001"
