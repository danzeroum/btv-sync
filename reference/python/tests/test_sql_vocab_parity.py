"""SQL <-> model parity: vocabulary CHECKs and the failed_refs cap (no database needed)."""

from __future__ import annotations

import re
from pathlib import Path

from btv_sync import MAX_FAILED_REFS, SourceKind, SyncDomain

SQL_001 = Path(__file__).resolve().parents[3] / "sql" / "001_btv_sync_core.sql"


def _in_lists(column: str) -> list[set[str]]:
    text = SQL_001.read_text(encoding="utf-8")
    pattern = rf"{column}\s+text\s+NOT NULL\s+CHECK\s*\(\s*{column}\s+IN\s*\(([^)]*)\)\s*\)"
    return [set(re.findall(r"'([^']+)'", body)) for body in re.findall(pattern, text)]


def test_sync_domain_check_matches_enum_in_both_tables() -> None:
    lists = _in_lists("sync_domain")
    assert len(lists) == 2
    expected = {d.value for d in SyncDomain}
    assert all(values == expected for values in lists)


def test_source_kind_check_matches_enum_in_both_tables() -> None:
    lists = _in_lists("source_kind")
    assert len(lists) == 2
    expected = {k.value for k in SourceKind}
    assert all(values == expected for values in lists)


def test_failed_refs_cap_matches_model_constant() -> None:
    text = SQL_001.read_text(encoding="utf-8")
    caps = re.findall(r"jsonb_array_length\(failed_refs\)\s*<=\s*(\d+)", text)
    assert caps == [str(MAX_FAILED_REFS)]
