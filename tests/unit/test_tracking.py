"""Slice 3: tracking code YEAR-FACUL-ZZZZ (FR-Registration-02).

FACUL is 3-5 uppercase letters (reports show ENGR and the OTHER fallback).
The ZZZZ counter restarts for each year and college.
"""
import pytest

from otd.tracking import (
    OTHER,
    allocate_tracking_code,
    format_tracking_code,
    is_valid_tracking_code,
    resolve_faculty_code,
)


def test_format_matches_the_report_example():
    assert format_tracking_code(2026, "ENGR", 42) == "2026-ENGR-0042"
    assert format_tracking_code(2026, "OTHER", 1) == "2026-OTHER-0001"
    assert format_tracking_code(2026, "SCI", 9999) == "2026-SCI-9999"


@pytest.mark.parametrize(
    "year,code,seq",
    [
        (2026, "ENGR", 0), (2026, "ENGR", 10000), (2026, "ENGR", -1),
        (2026, "engr", 1), (2026, "EN", 1), (2026, "ENGINE", 1), (2026, "EN1R", 1),
        (99, "ENGR", 1), (10000, "ENGR", 1), ("2026", "ENGR", 1), (2026, "ENGR", "1"),
    ],
)
def test_format_rejects_invalid_parts(year, code, seq):
    with pytest.raises(ValueError):
        format_tracking_code(year, code, seq)


@pytest.mark.parametrize("value", ["2026-ENGR-0042", "2026-OTHER-0001", "1999-SCI-9999"])
def test_valid_codes(value):
    assert is_valid_tracking_code(value)


@pytest.mark.parametrize(
    "value",
    ["2026-ENGR-42", "2026-eng-0042", "2026-ENGRXX-0001", "26-ENGR-0001", "2026-ENGR-0042\n", "", None, 5],
)
def test_invalid_codes(value):
    assert not is_valid_tracking_code(value)


LOOKUP = {"college of engineering": "ENGR", "college of science": "SCIE"}


@pytest.mark.parametrize(
    "unit,expected",
    [
        ("College of Engineering", "ENGR"),
        ("  college of SCIENCE ", "SCIE"),
        ("Some Unmapped Unit", OTHER),
        ("", OTHER),
        (None, OTHER),
    ],
)
def test_faculty_code_resolution_falls_back_to_other(unit, expected):
    assert resolve_faculty_code(unit, LOOKUP) == expected


class FakeCursor:
    def __init__(self, value):
        self.value, self.calls = value, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchone(self):
        return (self.value,)


class FakeConn:
    def __init__(self, value):
        self.cur, self.committed = FakeCursor(value), False

    def cursor(self):
        return self.cur

    def commit(self):
        self.committed = True


def test_allocation_uses_one_atomic_upsert_and_leaves_commit_to_the_caller():
    conn = FakeConn(7)
    code = allocate_tracking_code(conn, 2026, "ENGR")
    assert code == "2026-ENGR-0007"
    sql, params = conn.cur.calls[0]
    assert "ON DUPLICATE KEY UPDATE" in sql and "LAST_INSERT_ID" in sql
    assert params == (2026, "ENGR")
    assert conn.committed is False


def test_allocation_validates_the_college_code_before_touching_the_database():
    conn = FakeConn(1)
    with pytest.raises(ValueError):
        allocate_tracking_code(conn, 2026, "bad code")
    assert conn.cur.calls == []
