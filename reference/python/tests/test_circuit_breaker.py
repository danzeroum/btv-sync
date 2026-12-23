"""S4 — deterministic circuit breaker."""

from __future__ import annotations

import pytest

from btv_sync import SyncDomain, SyncPolicy, evaluate_circuit_breaker


def _policy(**overrides) -> SyncPolicy:
    base = {
        "sync_domain": SyncDomain.CATALOG,
        "max_age_seconds": 3600,
        "max_drop_pct": 50,
        "min_drop_count": 5,
    }
    base.update(overrides)
    return SyncPolicy(**base)


def test_first_cycle_none_proceeds() -> None:
    d = evaluate_circuit_breaker(None, 0, _policy())
    assert d.action == "proceed"
    assert d.reason_code == "initial_sync"


def test_first_cycle_zero_proceeds() -> None:
    d = evaluate_circuit_breaker(0, 0, _policy())
    assert d.action == "proceed"
    assert d.reason_code == "initial_sync"


def test_empty_batch_block_on_empty_true_trips() -> None:
    d = evaluate_circuit_breaker(10, 0, _policy(block_on_empty=True))
    assert d.action == "trip_circuit"
    assert d.reason_code == "empty_incoming_batch"


def test_empty_batch_block_on_empty_false_proceeds() -> None:
    d = evaluate_circuit_breaker(10, 0, _policy(block_on_empty=False))
    assert d.action == "proceed"
    assert d.reason_code == "within_threshold"


def test_empty_batch_human_override_with_actor_and_reason() -> None:
    d = evaluate_circuit_breaker(
        10,
        0,
        _policy(block_on_empty=True),
        force_override=True,
        force_reason="tenant closed the catalog",
        actor_id="operator-7",
    )
    assert d.action == "human_override"
    assert d.reason_code == "human_override"
    assert d.drop_count == 10
    assert d.drop_pct == 100.0
    assert d.actor_id == "operator-7"
    assert d.force_reason == "tenant closed the catalog"


def test_empty_batch_override_without_reason_fails() -> None:
    with pytest.raises(ValueError):
        evaluate_circuit_breaker(
            10, 0, _policy(), force_override=True, force_reason="  ", actor_id="operator-7"
        )


def test_empty_batch_override_without_actor_fails() -> None:
    with pytest.raises(ValueError):
        evaluate_circuit_breaker(
            10, 0, _policy(), force_override=True, force_reason="legit", actor_id=None
        )


def test_drop_exceeds_pct_and_floor_trips() -> None:
    # 100 -> 20: drop 80 (80%) >= 50% and 80 >= 5
    d = evaluate_circuit_breaker(100, 20, _policy())
    assert d.action == "trip_circuit"
    assert d.reason_code == "drop_threshold_exceeded"
    assert d.drop_count == 80
    assert d.drop_pct == 80.0


def test_small_catalog_5_to_3_with_floor_5_does_not_trip() -> None:
    # drop 2 (40%) but floor 5 not met -> proceed
    d = evaluate_circuit_breaker(5, 3, _policy())
    assert d.action == "proceed"
    assert d.reason_code == "within_threshold"
    assert d.drop_count == 2


def test_drop_pct_below_threshold_does_not_trip() -> None:
    # 100 -> 60: drop 40 (40%) < 50% even though 40 >= 5
    d = evaluate_circuit_breaker(100, 60, _policy())
    assert d.action == "proceed"


def test_not_modified_never_trips() -> None:
    d = evaluate_circuit_breaker(100, 0, _policy(), batch_status="not_modified")
    assert d.action == "proceed"
    assert d.reason_code == "not_modified"


def test_force_override_without_reason_fails() -> None:
    with pytest.raises(ValueError):
        evaluate_circuit_breaker(
            100, 20, _policy(), force_override=True, force_reason=None, actor_id="op-1"
        )


def test_force_override_without_actor_fails() -> None:
    with pytest.raises(ValueError):
        evaluate_circuit_breaker(
            100, 20, _policy(), force_override=True, force_reason="legit", actor_id=""
        )


def test_force_override_complete_returns_human_override() -> None:
    d = evaluate_circuit_breaker(
        100,
        20,
        _policy(),
        force_override=True,
        force_reason="confirmed mass removal",
        actor_id="operator-42",
    )
    assert d.action == "human_override"
    assert d.reason_code == "human_override"
    assert d.actor_id == "operator-42"
    assert d.force_reason == "confirmed mass removal"
