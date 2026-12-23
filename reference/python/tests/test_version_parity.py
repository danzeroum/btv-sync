"""Version parity: pyproject.toml <-> btv_sync.__version__ <-> package metadata."""

from __future__ import annotations

import importlib.metadata
import re
from pathlib import Path

import btv_sync

REPO_ROOT = Path(__file__).resolve().parents[3]
PYPROJECT = REPO_ROOT / "reference" / "python" / "pyproject.toml"


def _pyproject_version() -> str:
    text = PYPROJECT.read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    assert match is not None, "version not found in pyproject.toml"
    return match.group(1)


def test_version_is_0_1_0() -> None:
    assert _pyproject_version() == "0.1.0"
    assert btv_sync.__version__ == "0.1.0"


def test_pyproject_matches_module_version() -> None:
    assert _pyproject_version() == btv_sync.__version__


def test_metadata_matches_when_installed() -> None:
    try:
        dist_version = importlib.metadata.version("btv-sync")
    except importlib.metadata.PackageNotFoundError:
        return  # source-only test run; smoke install covers metadata in CI
    assert dist_version == btv_sync.__version__
