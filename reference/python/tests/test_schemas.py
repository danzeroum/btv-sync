"""All valid examples accepted; all invalid examples rejected.

Rejection may come from JSON Schema validation, the Pydantic model, or the
defense-in-depth redaction assertion — whichever applies to the case.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from btv_sync import SyncReport, assert_zero_pii_or_secrets

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = REPO_ROOT / "schemas"
EXAMPLES = REPO_ROOT / "examples"
INVALID = EXAMPLES / "invalid"

VALID_FILES = [
    "sync-catalog-vrsync-ok.json",
    "sync-catalog-partial-with-failed-refs.json",
    "sync-calendar-ical-304.json",
    "sync-manual-edit.json",
]

INVALID_FILES = [
    "invalid-static-freshness.json",
    "invalid-not-modified-bool.json",
    "invalid-credential-leak.json",
    "invalid-timestamps.json",
    "invalid-source-kind.json",
    "invalid-negative-counts.json",
]


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _report_validator() -> jsonschema.Draft202012Validator:
    schema = _load(SCHEMAS / "btv.sync.report.v1.schema.json")
    return jsonschema.Draft202012Validator(schema)


@pytest.mark.parametrize("name", VALID_FILES)
def test_valid_examples_accepted(name: str) -> None:
    data = _load(EXAMPLES / name)
    _report_validator().validate(data)
    SyncReport.model_validate(data)
    assert_zero_pii_or_secrets(data)


@pytest.mark.parametrize("name", INVALID_FILES)
def test_invalid_examples_rejected(name: str) -> None:
    data = _load(INVALID / name)
    rejected = False

    try:
        _report_validator().validate(data)
    except jsonschema.ValidationError:
        rejected = True

    if not rejected:
        try:
            SyncReport.model_validate(data)
            assert_zero_pii_or_secrets(data)
        except (ValidationError, ValueError):
            rejected = True

    assert rejected, f"{name} should have been rejected"
