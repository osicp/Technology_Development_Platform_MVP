"""Tracking code YEAR-FACUL-ZZZZ (FR-Registration-02).

FACUL is 3-5 uppercase letters (reports show ENGR and the OTHER fallback). The
ZZZZ counter restarts for each year and college and is allocated atomically in MySQL.
"""
from __future__ import annotations

import re
from typing import Mapping, Optional

OTHER = "OTHER"
_FACULTY_RE = re.compile(r"[A-Z]{3,5}")
_CODE_RE = re.compile(r"[0-9]{4}-[A-Z]{3,5}-[0-9]{4}")


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def format_tracking_code(year: int, faculty_code: str, sequence: int) -> str:
    if not _is_int(year) or not 1000 <= year <= 9999:
        raise ValueError("year must be a four-digit integer")
    if not isinstance(faculty_code, str) or not _FACULTY_RE.fullmatch(faculty_code):
        raise ValueError("faculty code must be 3-5 uppercase letters")
    if not _is_int(sequence) or not 1 <= sequence <= 9999:
        raise ValueError("sequence must be an integer from 1 to 9999")
    return f"{year}-{faculty_code}-{sequence:04d}"


def is_valid_tracking_code(value) -> bool:
    return isinstance(value, str) and _CODE_RE.fullmatch(value) is not None


def resolve_faculty_code(unit: Optional[str], lookup: Mapping[str, str]) -> str:
    """Map an SSO unit name to a FACUL code; unknown or missing units become OTHER."""
    if not unit or not isinstance(unit, str):
        return OTHER
    return lookup.get(unit.strip().lower(), OTHER)


def allocate_tracking_code(conn, year: int, college_code: str) -> str:
    """Allocate the next code with one atomic upsert. The caller owns the transaction,
    so a rolled-back intake also rolls back its sequence number."""
    if not isinstance(college_code, str) or not _FACULTY_RE.fullmatch(college_code):
        raise ValueError("faculty code must be 3-5 uppercase letters")
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO tracking_sequence (year, college_code, last_number) "
            "VALUES (%s, %s, LAST_INSERT_ID(1)) "
            "ON DUPLICATE KEY UPDATE last_number = LAST_INSERT_ID(last_number + 1)",
            (year, college_code),
        )
        cur.execute("SELECT LAST_INSERT_ID()")
        sequence = cur.fetchone()[0]
    return format_tracking_code(year, college_code, sequence)
