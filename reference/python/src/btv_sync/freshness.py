"""S2 — freshness computed on read (never stored as 'fresh')."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from .models import SourceKind, SyncPolicy


class Freshness(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    UNKNOWN = "unknown"
    MANUAL_EXEMPT = "manual_exempt"


@dataclass(frozen=True)
class FreshnessResult:
    freshness: Freshness
    age_seconds: float | None
    max_age_seconds: int


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware UTC")
    return value.astimezone(UTC)


def evaluate_freshness(
    last_success_at: datetime | None,
    policy: SyncPolicy,
    source_kind: SourceKind | str,
    now: datetime | None = None,
) -> FreshnessResult:
    """Deterministic freshness at read time.

    Order (normative, S2):
      1. manual + allow_manual_exempt -> manual_exempt
      2. last_success_at is None      -> unknown
      3. last_success_at > now        -> unknown (clock skew)
      4. (now - last_success_at) <= max_age_seconds -> fresh
      5. otherwise                    -> stale
    """
    kind = SourceKind(source_kind)
    current = _to_utc(now if now is not None else datetime.now(UTC))

    if kind is SourceKind.MANUAL and policy.allow_manual_exempt:
        return FreshnessResult(
            freshness=Freshness.MANUAL_EXEMPT,
            age_seconds=None,
            max_age_seconds=policy.max_age_seconds,
        )

    if last_success_at is None:
        return FreshnessResult(
            freshness=Freshness.UNKNOWN,
            age_seconds=None,
            max_age_seconds=policy.max_age_seconds,
        )

    last = _to_utc(last_success_at)
    if last > current:
        return FreshnessResult(
            freshness=Freshness.UNKNOWN,
            age_seconds=None,
            max_age_seconds=policy.max_age_seconds,
        )

    age = (current - last).total_seconds()
    if age <= policy.max_age_seconds:
        return FreshnessResult(
            freshness=Freshness.FRESH,
            age_seconds=age,
            max_age_seconds=policy.max_age_seconds,
        )
    return FreshnessResult(
        freshness=Freshness.STALE,
        age_seconds=age,
        max_age_seconds=policy.max_age_seconds,
    )
