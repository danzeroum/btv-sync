"""Host-side protocol boundaries.

These are contracts only; btv-sync ships no implementation of fetching,
persistence, or audit storage.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from .circuit_breaker import CircuitDecision
from .models import SyncPolicy, SyncReport


@runtime_checkable
class SyncAdapter(Protocol):
    """Implemented by the host to fetch and parse one source.

    `fetch` returns the raw payload plus an opaque etag/last_modified pair so the
    breaker can decide. Returning `None` signals HTTP 304 Not Modified.
    """

    def fetch(self, connector_id: str, etag: str | None, last_modified: str | None) -> Any: ...


@runtime_checkable
class SyncRunStore(Protocol):
    """Implemented by the host (e.g., Postgres) to persist sync_runs append-only."""

    def record_run(self, report: SyncReport, decision: CircuitDecision) -> None: ...


@runtime_checkable
class SyncAuditSink(Protocol):
    """Implemented by the host to record auditable human overrides.

    `actor_id` authentication is the host's responsibility.
    """

    def record_override(
        self,
        connector_id: str,
        sync_domain: str,
        actor_id: str,
        force_reason: str,
        decision: CircuitDecision,
        policy: SyncPolicy,
    ) -> None: ...
