"""S4 — deterministic circuit breaker (fail-secure)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .models import SyncPolicy

Action = Literal["proceed", "trip_circuit", "human_override"]


@dataclass(frozen=True)
class CircuitDecision:
    action: Action
    reason_code: str
    previous_active_count: int | None
    incoming_count: int
    drop_count: int
    drop_pct: float
    actor_id: str | None = None
    force_reason: str | None = None


def _non_empty(value: str | None) -> bool:
    return value is not None and value.strip() != ""


def _human_override(
    previous_active_count: int,
    incoming_count: int,
    drop_count: int,
    drop_pct: float,
    force_reason: str | None,
    actor_id: str | None,
) -> CircuitDecision:
    """Fail-closed human override: reason and actor are mandatory."""
    if not _non_empty(force_reason) or not _non_empty(actor_id):
        raise ValueError("force_override requires non-empty force_reason and actor_id")
    return CircuitDecision(
        action="human_override",
        reason_code="human_override",
        previous_active_count=previous_active_count,
        incoming_count=incoming_count,
        drop_count=drop_count,
        drop_pct=drop_pct,
        actor_id=actor_id,
        force_reason=force_reason,
    )


def evaluate_circuit_breaker(
    previous_active_count: int | None,
    incoming_count: int,
    policy: SyncPolicy,
    *,
    batch_status: str = "ok",
    force_override: bool = False,
    force_reason: str | None = None,
    actor_id: str | None = None,
) -> CircuitDecision:
    """Deterministic breaker decision.

    Precedence:
      1. batch_status == 'not_modified' -> proceed (reason 'not_modified')
      2. previous_active_count is None or 0 -> proceed ('initial_sync')
      3. incoming_count == 0 and policy.block_on_empty:
           - override with force_reason AND actor_id -> human_override
           - otherwise                               -> trip ('empty_incoming_batch')
      4. drop exceeds BOTH pct AND absolute floor:
           - override with force_reason AND actor_id -> human_override
           - otherwise                               -> trip ('drop_threshold_exceeded')
      5. proceed ('within_threshold')

    A force_override without non-empty force_reason and actor_id raises ValueError
    whenever an override would apply (steps 3 and 4). The host authenticates actor_id
    and MUST record every human_override decision in its SyncAuditSink.
    """
    if batch_status == "not_modified":
        return CircuitDecision(
            action="proceed",
            reason_code="not_modified",
            previous_active_count=previous_active_count,
            incoming_count=incoming_count,
            drop_count=0,
            drop_pct=0.0,
        )

    if previous_active_count is None or previous_active_count == 0:
        return CircuitDecision(
            action="proceed",
            reason_code="initial_sync",
            previous_active_count=previous_active_count,
            incoming_count=incoming_count,
            drop_count=0,
            drop_pct=0.0,
        )

    drop_count = previous_active_count - incoming_count
    drop_pct = (drop_count / previous_active_count) * 100.0 if drop_count > 0 else 0.0

    if incoming_count == 0:
        if policy.block_on_empty:
            if force_override:
                return _human_override(
                    previous_active_count,
                    incoming_count,
                    drop_count,
                    100.0,
                    force_reason,
                    actor_id,
                )
            return CircuitDecision(
                action="trip_circuit",
                reason_code="empty_incoming_batch",
                previous_active_count=previous_active_count,
                incoming_count=incoming_count,
                drop_count=drop_count,
                drop_pct=100.0,
            )
        return CircuitDecision(
            action="proceed",
            reason_code="within_threshold",
            previous_active_count=previous_active_count,
            incoming_count=incoming_count,
            drop_count=drop_count,
            drop_pct=100.0,
        )

    if drop_count > 0 and drop_pct >= policy.max_drop_pct and drop_count >= policy.min_drop_count:
        if force_override:
            return _human_override(
                previous_active_count,
                incoming_count,
                drop_count,
                drop_pct,
                force_reason,
                actor_id,
            )
        return CircuitDecision(
            action="trip_circuit",
            reason_code="drop_threshold_exceeded",
            previous_active_count=previous_active_count,
            incoming_count=incoming_count,
            drop_count=drop_count,
            drop_pct=drop_pct,
        )

    return CircuitDecision(
        action="proceed",
        reason_code="within_threshold",
        previous_active_count=previous_active_count,
        incoming_count=incoming_count,
        drop_count=drop_count,
        drop_pct=drop_pct,
    )
