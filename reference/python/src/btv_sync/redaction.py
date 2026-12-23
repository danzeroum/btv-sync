"""S6 — defense-in-depth redaction. NOT a substitute for host adapter validation.

Sanitizes URLs (user:pass@, sensitive query parameters) and detects leaked
tokens, e-mails, phones, and valid CPF/CNPJ. CPF/CNPJ detection requires real
check-digit validation so numeric ListingIDs of 11 or 14 digits are not
falsely flagged.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_SENSITIVE_QUERY_KEYS = {
    "token",
    "access_token",
    "api_key",
    "apikey",
    "key",
    "secret",
    "password",
    "passwd",
    "pwd",
    "auth",
    "authorization",
    "session",
    "sig",
    "signature",
}

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

# Brazilian phone with explicit formatting: (11) 91234-5678, 11 91234-5678,
# +55 11 91234-5678, 91234-5678. Requires separators to avoid bare-digit false positives.
_PHONE_RE = re.compile(r"(?:\+?55\s*)?(?:\(?\d{2}\)?\s*)?(?:9\d{4}|\d{4})-\d{4}\b")

# Token-like strings: long base64url/hex/bearer prefixes.
_TOKEN_RE = re.compile(r"(?i)\b(?:bearer\s+[A-Za-z0-9._~+/=-]{16,}|[A-Za-z0-9_-]{32,})\b")

_DIGITS_RE = re.compile(r"\d+")


def _only_digits(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def is_valid_cpf(value: str) -> bool:
    """Real CPF check-digit validation. False for non-11-digit or invalid DV."""
    digits = _only_digits(value)
    if len(digits) != 11:
        return False
    if len(set(digits)) == 1:
        return False
    nums = [int(d) for d in digits]
    total = sum(nums[i] * (10 - i) for i in range(9))
    dv1 = 11 - (total % 11)
    dv1 = 0 if dv1 > 9 else dv1
    if dv1 != nums[9]:
        return False
    total = sum(nums[i] * (11 - i) for i in range(10))
    dv2 = 11 - (total % 11)
    dv2 = 0 if dv2 > 9 else dv2
    return dv2 == nums[10]


def is_valid_cnpj(value: str) -> bool:
    """Real CNPJ check-digit validation. False for non-14-digit or invalid DV."""
    digits = _only_digits(value)
    if len(digits) != 14:
        return False
    if len(set(digits)) == 1:
        return False
    nums = [int(d) for d in digits]
    weights1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    total = sum(nums[i] * weights1[i] for i in range(12))
    dv1 = 11 - (total % 11)
    dv1 = 0 if dv1 > 9 else dv1
    if dv1 != nums[12]:
        return False
    weights2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    total = sum(nums[i] * weights2[i] for i in range(13))
    dv2 = 11 - (total % 11)
    dv2 = 0 if dv2 > 9 else dv2
    return dv2 == nums[13]


def sanitize_url_for_log(url: str) -> str:
    """Strip user:pass@ and sensitive query parameters from a URL for logging."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<invalid-url>"

    netloc = parts.netloc
    if "@" in netloc:
        _, host = netloc.rsplit("@", 1)
        netloc = host

    if parts.query:
        kept = [
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if k.lower() not in _SENSITIVE_QUERY_KEYS
        ]
        query = urlencode(kept)
    else:
        query = ""

    return urlunsplit((parts.scheme, netloc, parts.path, query, parts.fragment))


def _iter_strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _iter_strings(v)
    elif isinstance(value, (list, tuple, set)):
        for v in value:
            yield from _iter_strings(v)


def _find_leaks(text: str) -> list[str]:
    findings: list[str] = []
    for match in _EMAIL_RE.finditer(text):
        findings.append(f"email:{match.group(0)}")
    for match in _PHONE_RE.finditer(text):
        findings.append(f"phone:{match.group(0)}")
    for _match in _TOKEN_RE.finditer(text):
        findings.append("token")
    for match in _DIGITS_RE.finditer(text):
        candidate = match.group(0)
        if len(candidate) == 11 and is_valid_cpf(candidate):
            findings.append("cpf")
        elif len(candidate) == 14 and is_valid_cnpj(candidate):
            findings.append("cnpj")
    return findings


def assert_zero_pii_or_secrets(data: Any) -> None:
    """Raise ValueError if leaked PII/secrets are found in any string of data.

    Defense in depth only — the host adapter must validate at the source.
    """
    findings: list[str] = []
    for text in _iter_strings(data):
        findings.extend(_find_leaks(text))
    if findings:
        raise ValueError("zero-PII/secrets assertion failed: " + ", ".join(sorted(set(findings))))
