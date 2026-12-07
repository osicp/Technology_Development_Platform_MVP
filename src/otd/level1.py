"""Level 1 data scanner (FAU Policy 10.7): pure functions, standard library only.

Fail-closed: input that cannot be scanned is blocked. Results carry only a rule
category and a count, never the matched text, so they are safe to log or store.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping

DEFAULT_MAX_CHARS = 200_000

_ZERO_WIDTH = {"​", "‌", "‍", "⁠", "﻿"}
_DASHES = {"‐", "‑", "‒", "–", "—", "―", "−"}

_FLAGS = re.IGNORECASE
_RULES = {
    # Formatted SSNs (NNN-NN-NNNN with - or space) are always blocked, even if the
    # area number would be invalid: fail-closed favors a false positive. Bare nine
    # digits are blocked only next to an SSN label.
    "ssn": [
        re.compile(r"(?<!\d)\d{3}[- ]\d{2}[- ]\d{4}(?!\d)"),
        re.compile(r"\b(?:ssn|social\s+security(?:\s+(?:no\.?|number|#))?)\s*[:#]?\s*\d{9}(?!\d)", _FLAGS),
    ],
    "passport": [
        re.compile(
            r"\bpassport(?:\s*(?:no\.?|number|num|#))?\s*[:#]?\s*(?:is\s+)?(?=[A-Z0-9]*\d)[A-Z0-9]{6,9}\b",
            _FLAGS,
        )
    ],
    "health_record": [
        re.compile(
            r"\b(?:mrn|medical\s+record\s+(?:no\.?|number|#))\b\s*[:#]?\s*(?:is\s+)?(?=[A-Z0-9-]*\d)[A-Z0-9-]{5,}",
            _FLAGS,
        ),
        re.compile(r"\bICD-?10(?:-CM)?(?:\s+code)?\s*[:#]?\s*[A-TV-Z]\d{2}(?:\.\d{1,4})?\b", _FLAGS),
    ],
    "financial_account": [
        re.compile(
            r"\b(?:account|acct|routing|iban)(?:\s+(?:no\.?|number|num|#))?\s*[:#]?\s*(?:is\s+)?\d{8,17}(?!\d)",
            _FLAGS,
        )
    ],
}
_CARD_CANDIDATE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")


@dataclass(frozen=True)
class ScanResult:
    blocked: bool
    categories: tuple
    match_count: int
    reason: str  # "clean", "level1_detected", or an "unscannable_*" code


@dataclass(frozen=True)
class FieldScan:
    blocked: bool
    findings: Mapping  # field name -> categories (or an unscannable reason code)


def _blocked_unscannable(reason: str) -> ScanResult:
    return ScanResult(blocked=True, categories=(), match_count=0, reason=reason)


def _normalize(text: str) -> str:
    """Defeat simple obfuscation: non-ASCII digits, odd dashes, zero-width characters."""
    out = []
    for ch in unicodedata.normalize("NFKC", text):
        if ch in _ZERO_WIDTH:
            continue
        if ch in _DASHES:
            out.append("-")
            continue
        digit = unicodedata.decimal(ch, None)
        out.append(str(digit) if digit is not None else ch)
    return "".join(out)


def _luhn_valid(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def scan_text(text: Any, max_chars: int = DEFAULT_MAX_CHARS) -> ScanResult:
    """Scan one value. Never raises; anything unscannable is blocked."""
    if isinstance(text, (bytes, bytearray)):
        try:
            text = bytes(text).decode("utf-8")
        except UnicodeDecodeError:
            return _blocked_unscannable("unscannable_encoding")
    if not isinstance(text, str):
        return _blocked_unscannable("unscannable_type")
    if len(text) > max_chars:
        return _blocked_unscannable("unscannable_too_large")

    normalized = _normalize(text)
    counts: dict = {}
    for category, patterns in _RULES.items():
        n = sum(len(p.findall(normalized)) for p in patterns)
        if n:
            counts[category] = n

    cards = 0
    for match in _CARD_CANDIDATE.finditer(normalized):
        digits = re.sub(r"\D", "", match.group())
        if 13 <= len(digits) <= 19 and _luhn_valid(digits):
            cards += 1
    if cards:
        counts["payment_card"] = cards

    if not counts:
        return ScanResult(blocked=False, categories=(), match_count=0, reason="clean")
    return ScanResult(
        blocked=True,
        categories=tuple(sorted(counts)),
        match_count=sum(counts.values()),
        reason="level1_detected",
    )


def scan_fields(fields: Mapping[str, Any], max_chars: int = DEFAULT_MAX_CHARS) -> FieldScan:
    """Scan a form. Findings list field names and categories only, never values."""
    findings = {}
    for name, value in fields.items():
        result = scan_text(value, max_chars=max_chars)
        if result.blocked:
            findings[name] = result.categories or (result.reason,)
    return FieldScan(blocked=bool(findings), findings=findings)
