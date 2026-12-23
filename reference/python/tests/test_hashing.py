"""S5 — canonical cross-language hash."""

from __future__ import annotations

import unicodedata
from decimal import Decimal

import pytest

from btv_sync import canonical_item_hash
from btv_sync.hashing import FloatNotAllowedError, compare_item_delta


def test_rejects_float() -> None:
    with pytest.raises((FloatNotAllowedError, TypeError, ValueError)):
        canonical_item_hash({"price": 1.5})


def test_rejects_nested_float() -> None:
    with pytest.raises((FloatNotAllowedError, TypeError, ValueError)):
        canonical_item_hash({"nested": {"value": 2.0}})


def test_unicode_nfd_vs_nfc_same_hash() -> None:
    nfd = unicodedata.normalize("NFD", "café")
    nfc = unicodedata.normalize("NFC", "café")
    assert canonical_item_hash({"name": nfd}) == canonical_item_hash({"name": nfc})


def test_zero_none_false_empty_are_distinct() -> None:
    hashes = {
        canonical_item_hash({"v": 0}),
        canonical_item_hash({"v": None}),
        canonical_item_hash({"v": False}),
        canonical_item_hash({"v": ""}),
    }
    assert len(hashes) == 4


def test_key_order_independent() -> None:
    a = canonical_item_hash({"a": 1, "b": 2, "c": 3})
    b = canonical_item_hash({"c": 3, "b": 2, "a": 1})
    assert a == b


def test_nested_key_order_independent() -> None:
    a = canonical_item_hash({"outer": {"y": 1, "x": 2}})
    b = canonical_item_hash({"outer": {"x": 2, "y": 1}})
    assert a == b


def test_decimal_normalized_to_plain_string() -> None:
    assert canonical_item_hash({"v": Decimal("100")}) == canonical_item_hash({"v": "100"})


def test_compare_item_delta_none_previous_always_delta() -> None:
    assert compare_item_delta(None, {"a": 1}) is True


def test_compare_item_delta_detects_change() -> None:
    payload = {"a": 1}
    h = canonical_item_hash(payload)
    assert compare_item_delta(h, {"a": 1}) is False
    assert compare_item_delta(h, {"a": 2}) is True
