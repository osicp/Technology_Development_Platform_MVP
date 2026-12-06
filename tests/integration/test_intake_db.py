"""Slice 4 against real MySQL: the intake service end to end with the least-privilege app role."""
import pytest

pymysql = pytest.importorskip("pymysql")
from otd.intake import ACCEPTED, BLOCKED, ConceptUser, process_submission  # noqa: E402

from .test_schema import PI_ID, YEAR  # noqa: E402
from tests.unit.test_intake import SSN, good_form  # noqa: E402

pytestmark = pytest.mark.integration
USER = ConceptUser(user_id=PI_ID, college_code="ENGR", email="pi@example.invalid")


def count(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]


def test_accepted_concept_is_persisted_with_audit_trail(conn_factory):
    app = conn_factory("app")
    result = process_submission(app, USER, good_form(title="Integration accepted"), year=YEAR)
    assert result.status == ACCEPTED
    assert count(app, "SELECT COUNT(*) FROM matter WHERE tracking_code = %s", (result.tracking_code,)) == 1
    assert count(app, "SELECT COUNT(*) FROM concept_submission WHERE matter_uuid = %s", (result.matter_uuid,)) == 1
    assert count(app, "SELECT COUNT(*) FROM audit_log WHERE entity_id = %s AND action_type = 'concept_submitted'",
                 (result.tracking_code,)) == 1
    with app.cursor() as cur:
        cur.execute("SELECT export_status, pathway, wellspring_id FROM matter WHERE matter_uuid = %s",
                    (result.matter_uuid,))
        assert cur.fetchone() == ("unknown", "unassigned", None)


def test_blocked_concept_leaves_no_matter_no_text_only_a_ticket(conn_factory):
    app = conn_factory("app")
    before_matters = count(app, "SELECT COUNT(*) FROM matter")
    before_tickets = count(app, "SELECT COUNT(*) FROM blind_triage_ticket")
    marker = "Integration blocked marker"
    result = process_submission(app, USER, good_form(title=marker, solution_brief=f"ssn {SSN}"), year=YEAR)
    assert result.status == BLOCKED
    assert count(app, "SELECT COUNT(*) FROM matter") == before_matters
    assert count(app, "SELECT COUNT(*) FROM blind_triage_ticket") == before_tickets + 1
    assert count(app, "SELECT COUNT(*) FROM matter WHERE title = %s", (marker,)) == 0
    with app.cursor() as cur:
        cur.execute("SELECT zero_bytes_persisted, matter_tracking_code, rule_category "
                    "FROM blind_triage_ticket WHERE incident_id = %s", (result.incident_id,))
        assert cur.fetchone() == (1, None, "ssn")


def test_blocked_submission_does_not_consume_a_tracking_number(conn_factory):
    app = conn_factory("app")
    first = process_submission(app, USER, good_form(), year=YEAR)
    process_submission(app, USER, good_form(solution_brief=f"ssn {SSN}"), year=YEAR)
    second = process_submission(app, USER, good_form(), year=YEAR)
    assert int(second.tracking_code[-4:]) == int(first.tracking_code[-4:]) + 1
