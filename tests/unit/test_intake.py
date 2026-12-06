"""Slice 4: concept intake service (FR-Registration-01/02, FR-Compliance-01, FR-Registration-03)."""
import uuid
from contextlib import contextmanager

import pytest

from otd.intake import (ACCEPTED, BLOCKED, INVALID, TEXT_FIELDS, ConceptUser, process_submission,
                        validate_form)
from otd.tracking import is_valid_tracking_code

SSN = "123-45-6789"
USER = ConceptUser(user_id="00000000-0000-4000-8000-000000000001", college_code="ENGR",
                   email="pi@example.invalid")


def good_form(**over):
    form = {"title": "Synthetic water sensor", "inventor_bio": "Professor of civil engineering.",
            "problem_statement": "Leaks go undetected.", "solution_brief": "Low-cost acoustic sensor.",
            "technical_description": "Piezo element plus classifier.", "rd_steps": "Prototype, field test.",
            "competitive_advantage": "Ten times cheaper.", "target_markets": "Municipal utilities.",
            "disclosure_declared": "pre_disclosure", "irb_status": "not_applicable",
            "mta_dua_needed": "no", "export_control_declared": "no"}
    form.update(over)
    return form


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.conn.log.append((" ".join(sql.split()), params))
        if self.conn.fail_on and self.conn.fail_on in sql:
            raise RuntimeError("boom")

    def fetchone(self):
        return (7,)


class FakeConn:
    def __init__(self, fail_on=None):
        self.log, self.commits, self.rollbacks, self.fail_on = [], 0, 0, fail_on

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def statements(self):
        return [s for s, _ in self.log]


# ---- validation -------------------------------------------------------------------
def test_good_form_is_valid_and_trimmed():
    result = validate_form(good_form(title="  Padded  "))
    assert result.errors == {} and result.cleaned["title"] == "Padded"


@pytest.mark.parametrize("field", TEXT_FIELDS)
def test_every_text_field_is_required(field):
    assert field in validate_form(good_form(**{field: "   "})).errors
    assert field in validate_form({k: v for k, v in good_form().items() if k != field}).errors


def test_overlong_title_and_body_are_rejected():
    assert "title" in validate_form(good_form(title="x" * 201)).errors
    assert "solution_brief" in validate_form(good_form(solution_brief="x" * 20_001)).errors


@pytest.mark.parametrize("field,value", [("disclosure_declared", "maybe"), ("irb_status", "??"),
                                         ("mta_dua_needed", "perhaps"), ("export_control_declared", "")])
def test_enum_fields_reject_unknown_values(field, value):
    assert field in validate_form(good_form(**{field: value})).errors


def test_disclosure_declaration_is_mandatory():
    form = good_form()
    del form["disclosure_declared"]
    assert "disclosure_declared" in validate_form(form).errors


def test_non_string_values_are_rejected_not_crashed():
    assert "title" in validate_form(good_form(title=None)).errors
    assert "title" in validate_form(good_form(title=["a"])).errors


def test_optional_fields_default_to_unknown():
    form = good_form()
    for k in ("irb_status", "mta_dua_needed", "export_control_declared"):
        del form[k]
    cleaned = validate_form(form).cleaned
    assert cleaned["irb_status"] == cleaned["mta_dua_needed"] == cleaned["export_control_declared"] == "unknown"


# ---- invalid input touches nothing -------------------------------------------------------
def test_invalid_form_executes_no_sql():
    conn = FakeConn()
    result = process_submission(conn, USER, good_form(title=""), year=2099)
    assert result.status == INVALID and "title" in result.errors
    assert conn.log == [] and conn.commits == 0


# ---- Level 1 blocked: metadata only, zero bytes persisted -------------------------------
def test_level1_hit_stores_only_a_metadata_ticket():
    conn = FakeConn()
    result = process_submission(conn, USER, good_form(technical_description=f"Subject SSN {SSN}"), year=2099)
    assert result.status == BLOCKED and result.incident_id and "ssn" in result.categories
    inserts = [s for s in conn.statements() if s.startswith("INSERT")]
    assert len(inserts) == 1 and "blind_triage_ticket" in inserts[0]
    assert conn.commits == 1 and conn.rollbacks == 0


def test_blocked_submission_never_leaks_content_into_any_sql_parameter():
    conn = FakeConn()
    form = good_form(technical_description=f"Subject SSN {SSN}", title="Secret title for blocked case")
    process_submission(conn, USER, form, year=2099)
    dump = repr(conn.log)
    assert SSN not in dump and "123-45" not in dump and "Secret title" not in dump
    assert "Leaks go undetected" not in dump


def test_blocked_ticket_records_sender_channel_category_and_proof():
    conn = FakeConn()
    process_submission(conn, USER, good_form(solution_brief=f"ssn {SSN}"), year=2099, channel="portal")
    sql, params = next((s, p) for s, p in conn.log if "blind_triage_ticket" in s)
    assert "zero_bytes_persisted" in sql and 1 in params
    assert USER.email in params and "portal" in params and "ssn" in params
    uuid.UUID(params[0])  # incident id is a UUID


def test_blocked_result_names_fields_but_not_values():
    result = process_submission(FakeConn(), USER, good_form(solution_brief=f"ssn {SSN}"), year=2099)
    assert result.fields == ("solution_brief",) and SSN not in repr(result)


def test_unscannable_input_is_blocked_fail_closed():
    result = process_submission(FakeConn(), USER, good_form(title="ok\x00bad".encode()), year=2099)
    assert result.status in (BLOCKED, INVALID)


# ---- accepted path ----------------------------------------------------------------------
def test_accepted_submission_writes_matter_submission_and_audit_in_one_commit():
    conn = FakeConn()
    result = process_submission(conn, USER, good_form(), year=2099)
    assert result.status == ACCEPTED
    assert is_valid_tracking_code(result.tracking_code) and result.tracking_code == "2099-ENGR-0007"
    tables = [s.split()[2] for s in conn.statements() if s.startswith("INSERT INTO")]
    assert tables == ["tracking_sequence", "matter", "concept_submission", "audit_log"]
    assert conn.commits == 1 and conn.rollbacks == 0
    uuid.UUID(result.matter_uuid)


def test_accepted_matter_starts_fail_closed_and_pre_disclosure_is_recorded():
    conn = FakeConn()
    process_submission(conn, USER, good_form(disclosure_declared="post_disclosure"), year=2099)
    sql, params = next((s, p) for s, p in conn.log if s.startswith("INSERT INTO matter"))
    assert "wellspring_id" not in sql
    assert "post_disclosure" in params and "unknown" in params and "unassigned" in params


def test_audit_entry_is_attributed_and_does_not_store_form_text():
    conn = FakeConn()
    result = process_submission(conn, USER, good_form(), year=2099)
    sql, params = next((s, p) for s, p in conn.log if s.startswith("INSERT INTO audit_log"))
    assert USER.user_id in params and "concept_submitted" in params and result.tracking_code in params
    assert "Leaks go undetected" not in repr(params)


def test_failure_midway_rolls_back_and_reraises():
    conn = FakeConn(fail_on="INSERT INTO concept_submission")
    with pytest.raises(RuntimeError):
        process_submission(conn, USER, good_form(), year=2099)
    assert conn.rollbacks == 1 and conn.commits == 0
