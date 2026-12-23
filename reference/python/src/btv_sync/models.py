"""Pydantic v2 models — strict parity with the 4 JSON Schemas (Draft 2020-12).

All models use extra="forbid". No silent defaults outside the schema.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_FAILED_REFS = 500


def cap_failed_refs(refs: Sequence[str]) -> tuple[list[str], bool]:
    """Return (refs capped to MAX_FAILED_REFS, truncated flag).

    `failed_refs` is a bounded sample; `items_failed` always carries the real total.
    """
    capped = list(refs[:MAX_FAILED_REFS])
    return capped, len(refs) > MAX_FAILED_REFS


class SourceKind(StrEnum):
    """The 7 source kinds shared with btv-qr@v0.1.1."""

    CRM = "crm"
    ERP = "erp"
    MANUAL = "manual"
    REGISTRY = "registry"
    SENSOR = "sensor"
    XML_FEED = "xml_feed"
    ICAL = "ical"


class SyncDomain(StrEnum):
    CATALOG = "catalog"
    CALENDAR = "calendar"
    RATES = "rates"
    INVENTORY = "inventory"
    REGISTRY = "registry"
    CUSTOM = "custom"


class SyncReport(BaseModel):
    """btv.sync.report.v1 — forbids data_freshness and boolean not_modified."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_version: Literal["btv.sync.report.v1"]
    connector_id: str = Field(min_length=1)
    sync_domain: SyncDomain
    source_kind: SourceKind
    started_at: datetime
    finished_at: datetime
    status: Literal["ok", "not_modified", "partial", "failed", "circuit_open"]
    items_ok: int = Field(ge=0)
    items_failed: int = Field(ge=0)
    failed_refs: list[str] | None = Field(default=None, max_length=MAX_FAILED_REFS)
    error_class: Literal[
        "none",
        "timeout",
        "auth",
        "schema_mismatch",
        "source_unavailable",
        "circuit_breaker",
        "internal",
    ]
    last_success_at: datetime | None = None
    hash_algorithm: str = "sha256"

    @model_validator(mode="after")
    def _validate_finished_after_started(self) -> SyncReport:
        if self.finished_at < self.started_at:
            raise ValueError("finished_at must be >= started_at")
        return self


class SyncPolicy(BaseModel):
    """btv.sync.policy.v1 — declared per tenant/domain."""

    model_config = ConfigDict(extra="forbid")

    sync_domain: SyncDomain
    max_age_seconds: int = Field(ge=1)
    max_drop_pct: float = Field(ge=0, le=100)
    min_drop_count: int = Field(ge=0)
    block_on_empty: bool = True
    allow_manual_exempt: bool = True


class ItemState(BaseModel):
    """btv.sync.item-state.v1 — per-resource per-domain contract (no table)."""

    model_config = ConfigDict(extra="forbid")

    external_ref: str = Field(min_length=1)
    sync_domain: SyncDomain
    source_kind: SourceKind
    item_synced_at: datetime
    content_hash: str = Field(min_length=1)
    hash_algorithm: str = "sha256"
    status: Literal["ok", "failed", "skipped"]


class CircuitDecisionModel(BaseModel):
    """btv.sync.circuit-decision.v1 — deterministic breaker decision."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["proceed", "trip_circuit", "human_override"]
    reason_code: str = Field(min_length=1)
    previous_active_count: int | None = Field(default=None, ge=0)
    incoming_count: int = Field(ge=0)
    drop_count: int = Field(ge=0)
    drop_pct: float = Field(ge=0, le=100)
    actor_id: str | None = None
    force_reason: str | None = None
