"""Slice 2: Level 1 scanner (FR-Registration-03, FR-COMMUNICATION-01, NFR-PRV-02).

All numbers below are synthetic. The scanner is fail-closed: anything it cannot
scan is blocked, and results never contain the matched text.
"""
import time

import pytest

from otd.level1 import FieldScan, ScanResult, scan_fields, scan_text


def cats(text):
    return scan_text(text).categories


# ---------- clean input ----------
@pytest.mark.parametrize(
    "text",
    [
        "",
        "Low-cost sensor for monitoring water quality in coastal areas.",
        "mRNA-based vaccine delivery using lipid nanoparticles.",
        "Call the office at 561-297-3000 or visit ZIP 33431-0991.",
        "Tracking code 2026-ENGR-0042 and patent US 10,123,456 B2.",
        "Grant award 1234567890 and DOI 10.1000/182.",
        "SSN handling policy is described in the appendix.",
        "She renewed her passport photos last year.",
        "The account was reviewed by the committee.",
    ],
)
def test_clean_text_is_not_blocked(text):
    r = scan_text(text)
    assert r == ScanResult(blocked=False, categories=(), match_count=0, reason="clean")


# ---------- social security numbers ----------
@pytest.mark.parametrize(
    "text",
    [
        "Inventor SSN is 123-45-6789 for payroll.",
        "123 45 6789",
        "id:123-45-6789.",
        "SSN: 123456789",
        "Social Security Number 123456789",
    ],
)
def test_ssn_is_blocked(text):
    r = scan_text(text)
    assert r.blocked and r.categories == ("ssn",) and r.reason == "level1_detected"


def test_bare_nine_digits_without_context_are_allowed():
    assert not scan_text("Reference 123456789 in the filing.").blocked


# ---------- payment cards ----------
@pytest.mark.parametrize(
    "text",
    ["4111 1111 1111 1111", "4111-1111-1111-1111", "4111111111111111", "3782 822463 10005",
     "5500 0000 0000 0004"],
)
def test_luhn_valid_card_numbers_are_blocked(text):
    assert cats(text) == ("payment_card",)


def test_luhn_invalid_digit_runs_are_allowed():
    assert not scan_text("4111 1111 1111 1112").blocked


# ---------- passports, health, financial ----------
@pytest.mark.parametrize(
    "text", ["Passport number: X1234567", "passport no. 123456789", "Passport # A1B2C3D4"]
)
def test_passport_numbers_are_blocked(text):
    assert cats(text) == ("passport",)


@pytest.mark.parametrize(
    "text",
    ["MRN: 00123456", "mrn 4455667", "Medical record number 123456", "ICD-10 code E11.9"],
)
def test_health_record_markers_are_blocked(text):
    assert cats(text) == ("health_record",)


@pytest.mark.parametrize(
    "text", ["Account number 123456789012", "routing: 021000021", "acct # 12345678"]
)
def test_financial_account_numbers_are_blocked(text):
    assert cats(text) == ("financial_account",)


# ---------- counts and categories ----------
def test_multiple_findings_are_counted_and_sorted():
    r = scan_text("SSN 123-45-6789 and again 987-65-4321, card 4111 1111 1111 1111.")
    assert r.categories == ("payment_card", "ssn")
    assert r.match_count == 3


# ---------- evasion resistance ----------
@pytest.mark.parametrize(
    "text",
    [
        "１２３-４５-６７８９",  # full-width digits
        "١٢٣-٤٥-٦٧٨٩",  # Arabic-Indic digits
        "123-45-​6789",  # zero-width space
        "123–45–6789",  # en dashes
        "123−45−6789",  # minus signs
    ],
)
def test_obfuscated_ssn_is_still_blocked(text):
    assert cats(text) == ("ssn",)


# ---------- fail closed ----------
def test_oversized_input_is_blocked_as_unscannable():
    r = scan_text("a" * 101, max_chars=100)
    assert r == ScanResult(blocked=True, categories=(), match_count=0, reason="unscannable_too_large")


def test_undecodable_bytes_are_blocked():
    r = scan_text(b"\xff\xfe\x00bad")
    assert r.blocked and r.reason == "unscannable_encoding"


def test_utf8_bytes_are_scanned_normally():
    assert cats("SSN 123-45-6789".encode("utf-8")) == ("ssn",)


@pytest.mark.parametrize("value", [None, 12345, ["a"]])
def test_non_text_input_is_blocked(value):
    r = scan_text(value)
    assert r.blocked and r.reason == "unscannable_type"


def test_long_digit_run_is_scanned_in_reasonable_time():
    start = time.perf_counter()
    r = scan_text("7" * 150_000)
    assert time.perf_counter() - start < 1.0
    assert not r.blocked


# ---------- no leakage ----------
def test_result_never_contains_matched_text():
    r = scan_text("SSN 123-45-6789 card 4111 1111 1111 1111")
    text = repr(r) + str(r)
    for secret in ("123-45-6789", "4111", "123456789"):
        assert secret not in text
    assert {f for f in r.__dataclass_fields__} == {"blocked", "categories", "match_count", "reason"}


# ---------- form fields ----------
def test_scan_fields_reports_field_names_and_categories_only():
    r = scan_fields({"title": "Water sensor", "description": "SSN 123-45-6789"})
    assert isinstance(r, FieldScan)
    assert r.blocked is True
    assert r.findings == {"description": ("ssn",)}
    assert "123-45-6789" not in repr(r)


def test_scan_fields_clean_form_passes():
    r = scan_fields({"title": "Water sensor", "problem": "Monitoring is expensive."})
    assert r.blocked is False and r.findings == {}


def test_scan_fields_blocks_unscannable_values():
    r = scan_fields({"title": "ok", "notes": None})
    assert r.blocked is True
    assert r.findings == {"notes": ("unscannable_type",)}
