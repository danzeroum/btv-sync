"""S2 — freshness computed on read."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from btv_sync import Freshness, SourceKind, SyncDomain, SyncPolicy, evaluate_freshness

NOW = datetime(2026, 1, 10, 12, 0, 0, tzinfo=UTC)


def _policy(**overrides) -> SyncPolicy:
    base = {
        "sync_domain": SyncDomain.CATALOG,
        "max_age_seconds": 3600,
        "max_drop_pct": 50,
        "min_drop_count": 5,
    }
    base.update(overrides)
    return SyncPolicy(**base)


def test_fresh_within_window() -> None:
    last = NOW - timedelta(minutes=30)
    res = evaluate_freshness(last, _policy(), SourceKind.XML_FEED, NOW)
    assert res.freshness is Freshness.FRESH
    assert res.age_seconds == 1800.0


def test_exactly_at_boundary_is_fresh() -> None:
    last = NOW - timedelta(seconds=3600)
    res = evaluate_freshness(last, _policy(), SourceKind.XML_FEED, NOW)
    assert res.freshness is Freshness.FRESH


def test_stale_beyond_window() -> None:
    last = NOW - timedelta(seconds=3601)
    res = evaluate_freshness(last, _policy(), SourceKind.XML_FEED, NOW)
    assert res.freshness is Freshness.STALE


def test_unknown_when_last_success_is_none() -> None:
    res = evaluate_freshness(None, _policy(), SourceKind.XML_FEED, NOW)
    assert res.freshness is Freshness.UNKNOWN
    assert res.age_seconds is None


def test_unknown_when_last_success_in_future() -> None:
    future = NOW + timedelta(minutes=5)
    res = evaluate_freshness(future, _policy(), SourceKind.XML_FEED, NOW)
    assert res.freshness is Freshness.UNKNOWN


def test_manual_exempt_for_manual_source() -> None:
    res = evaluate_freshness(None, _policy(), SourceKind.MANUAL, NOW)
    assert res.freshness is Freshness.MANUAL_EXEMPT


def test_manual_not_exempt_when_policy_disallows() -> None:
    policy = _policy(allow_manual_exempt=False)
    last = NOW - timedelta(minutes=10)
    res = evaluate_freshness(last, policy, SourceKind.MANUAL, NOW)
    assert res.freshness is Freshness.FRESH


def test_not_modified_304_renews_last_success_at() -> None:
    """A 304 cycle renews last_success_at, so freshness becomes fresh."""
    old_last = NOW - timedelta(hours=5)  # stale
    assert (
        evaluate_freshness(old_last, _policy(), SourceKind.ICAL, NOW).freshness is Freshness.STALE
    )

    renewed_last = NOW  # 304 renewed last_success_at
    res = evaluate_freshness(renewed_last, _policy(), SourceKind.ICAL, NOW)
    assert res.freshness is Freshness.FRESH


def test_rates_domain_uses_short_window() -> None:
    policy = _policy(sync_domain=SyncDomain.RATES, max_age_seconds=60)
    last = NOW - timedelta(seconds=61)
    assert evaluate_freshness(last, policy, SourceKind.SENSOR, NOW).freshness is Freshness.STALE
