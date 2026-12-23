"""btv-sync — BTV-SYNC-STD-001 v0.1.1.

Synchronization provenance, freshness and circuit-breaker contracts.
Runtime dependency: pydantic>=2,<3 only.
"""

from .circuit_breaker import CircuitDecision, evaluate_circuit_breaker
from .freshness import Freshness, FreshnessResult, evaluate_freshness
from .hashing import canonical_item_hash, compare_item_delta
from .models import (
    MAX_FAILED_REFS,
    CircuitDecisionModel,
    ItemState,
    SourceKind,
    SyncDomain,
    SyncPolicy,
    SyncReport,
    cap_failed_refs,
)
from .protocols import SyncAdapter, SyncAuditSink, SyncRunStore
from .redaction import (
    assert_zero_pii_or_secrets,
    is_valid_cnpj,
    is_valid_cpf,
    sanitize_url_for_log,
)

__version__ = "0.1.1"

__all__ = [
    "__version__",
    "MAX_FAILED_REFS",
    "SourceKind",
    "SyncDomain",
    "SyncReport",
    "SyncPolicy",
    "ItemState",
    "CircuitDecisionModel",
    "cap_failed_refs",
    "Freshness",
    "FreshnessResult",
    "evaluate_freshness",
    "CircuitDecision",
    "evaluate_circuit_breaker",
    "canonical_item_hash",
    "compare_item_delta",
    "sanitize_url_for_log",
    "is_valid_cpf",
    "is_valid_cnpj",
    "assert_zero_pii_or_secrets",
    "SyncAdapter",
    "SyncRunStore",
    "SyncAuditSink",
]
