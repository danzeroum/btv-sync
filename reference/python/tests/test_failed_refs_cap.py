"""S3 — failed_refs is a bounded sample (max 500); items_failed keeps the real total."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from btv_sync import MAX_FAILED_REFS, SyncReport, cap_failed_refs

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = REPO_ROOT / "schemas" / "btv.sync.report.v1.schema.json"


def _payload(refs: list[str]) -> dict:
    return {
        "schema_version": "btv.sync.report.v1",
        "connector_id": "synthetic-connector",
        "sync_domain": "catalog",
        "source_kind": "xml_feed",
        "started_at": "2026-01-10T12:00:00Z",
        "finished_at": "2026-01-10T12:00:05Z",
        "status": "partial",
        "items_ok": 1,
        "items_failed": len(refs),
        "failed_refs": refs,
        "error_class": "schema_mismatch",
    }


def _refs(n: int) -> list[str]:
    return [f"SYNTH-REF-{i:05d}" for i in range(n)]


def test_model_accepts_exactly_500_refs() -> None:
    report = SyncReport.model_validate(_payload(_refs(MAX_FAILED_REFS)))
    assert report.failed_refs is not None
    assert len(report.failed_refs) == 500


def test_model_rejects_501_refs() -> None:
    with pytest.raises(ValidationError):
        SyncReport.model_validate(_payload(_refs(MAX_FAILED_REFS + 1)))


def test_schema_accepts_500_and_rejects_501() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    assert validator.is_valid(_payload(_refs(MAX_FAILED_REFS)))
    assert not validator.is_valid(_payload(_refs(MAX_FAILED_REFS + 1)))


def test_cap_failed_refs_truncates_and_flags() -> None:
    capped, truncated = cap_failed_refs(_refs(800))
    assert len(capped) == MAX_FAILED_REFS
    assert truncated is True
    assert capped == _refs(800)[:MAX_FAILED_REFS]


def test_cap_failed_refs_keeps_small_lists() -> None:
    capped, truncated = cap_failed_refs(_refs(3))
    assert capped == _refs(3)
    assert truncated is False


def test_capped_refs_build_a_valid_report_with_real_total() -> None:
    capped, truncated = cap_failed_refs(_refs(800))
    payload = _payload(capped)
    payload["items_failed"] = 800
    report = SyncReport.model_validate(payload)
    assert truncated is True
    assert report.items_failed == 800
    assert report.failed_refs is not None
    assert len(report.failed_refs) == MAX_FAILED_REFS
    assert datetime(2026, 1, 10, tzinfo=UTC) < report.finished_at
