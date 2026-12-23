"""S6 — defense-in-depth redaction."""

from __future__ import annotations

import pytest

from btv_sync import (
    assert_zero_pii_or_secrets,
    is_valid_cnpj,
    is_valid_cpf,
    sanitize_url_for_log,
)

# Synthetic valid CPF (check digits valid) and valid CNPJ.
VALID_CPF = "52998224725"
VALID_CNPJ = "11222333000181"

# 11-digit numeric id whose check digits are NOT valid -> not a CPF.
NON_CPF_11 = "12345678900"
# 14-digit numeric id whose check digits are NOT valid -> not a CNPJ.
NON_CNPJ_14 = "12345678901234"


def test_sanitize_url_strips_userinfo_and_sensitive_query() -> None:
    url = "https://user:supersecret@feed.example.test/path?token=abc123&page=2&api_key=xyz"
    out = sanitize_url_for_log(url)
    assert "user" not in out
    assert "supersecret" not in out
    assert "token" not in out
    assert "api_key" not in out
    assert "page=2" in out
    assert out.startswith("https://feed.example.test/path")


def test_cpf_validator_accepts_valid_and_rejects_invalid() -> None:
    assert is_valid_cpf(VALID_CPF) is True
    assert is_valid_cpf(NON_CPF_11) is False
    assert is_valid_cpf("123") is False
    assert is_valid_cpf("11111111111") is False


def test_cnpj_validator_accepts_valid_and_rejects_invalid() -> None:
    assert is_valid_cnpj(VALID_CNPJ) is True
    assert is_valid_cnpj(NON_CNPJ_14) is False
    assert is_valid_cnpj("123") is False


def test_blocks_email() -> None:
    with pytest.raises(ValueError):
        assert_zero_pii_or_secrets({"note": "contact ops@example.test"})


def test_blocks_phone() -> None:
    with pytest.raises(ValueError):
        assert_zero_pii_or_secrets({"ref": "(11) 91234-5678"})


def test_blocks_token() -> None:
    with pytest.raises(ValueError):
        assert_zero_pii_or_secrets({"header": "Bearer " + "A" * 40})


def test_blocks_valid_cpf() -> None:
    with pytest.raises(ValueError):
        assert_zero_pii_or_secrets({"ref": VALID_CPF})


def test_blocks_valid_cnpj() -> None:
    with pytest.raises(ValueError):
        assert_zero_pii_or_secrets({"ref": VALID_CNPJ})


def test_does_not_flag_non_cpf_11_digit_listing_id() -> None:
    assert_zero_pii_or_secrets({"failed_refs": [NON_CPF_11]})


def test_does_not_flag_non_cnpj_14_digit_listing_id() -> None:
    assert_zero_pii_or_secrets({"refs": [NON_CNPJ_14]})


def test_clean_payload_passes() -> None:
    assert_zero_pii_or_secrets(
        {
            "connector_id": "demo-vrsync-feed-01",
            "failed_refs": ["SYNTH-REF-0001", "SYNTH-REF-0002"],
            "sync_domain": "catalog",
        }
    )
