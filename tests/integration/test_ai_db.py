"""Slice 9 against real MySQL: AI drafts become unverified deliverables; manual mode and failures create nothing."""
from dataclasses import replace

import pytest

pymysql = pytest.importorskip("pymysql")
from otd.review import WorkflowError  # noqa: E402
from otd.workflow import generate_ai_deliverable  # noqa: E402

from .test_review_db import scalar, user  # noqa: E402

pytestmark = pytest.mark.integration


def make_matter(app):
    from otd.intake import ConceptUser, process_submission
    from tests.unit.test_intake import good_form
    from .test_schema import PI_ID, YEAR
    pi = ConceptUser(user_id=PI_ID, college_code="ENGR", email="pi@example.invalid")
    return process_submission(app, pi, good_form(), year=YEAR).matter_uuid


def real(settings):
    return replace(settings, ai_mode="real", ai_attestation_verified=True, _ai_api_key="k", ai_model="m")


class Transport:
    def __init__(self, text="A synthetic AI draft."):
        self.text, self.payloads = text, []

    def __call__(self, payload):
        self.payloads.append(payload)
        return {"content": [{"type": "text", "text": self.text}]}


def count(conn, mid):
    return scalar(conn, "SELECT COUNT(*) FROM deliverable WHERE matter_uuid = %s", (mid,))


def code_of(call):
    with pytest.raises(WorkflowError) as exc:
        call()
    return exc.value.code


def test_real_mode_saves_an_unverified_ai_draft_and_audits_it(conn_factory, settings):
    app = conn_factory("app")
    mid = make_matter(app)
    transport = Transport()
    did = generate_ai_deliverable(app, user("bd_student"), mid, "commercial_summary", real(settings), transport)
    row = scalar(app, "SELECT CONCAT(review_status, '|', team, '|', body) FROM deliverable WHERE deliverable_id = %s",
                 (did,))
    assert row == "awaiting_student|bd|A synthetic AI draft."
    assert scalar(app, "SELECT COUNT(*) FROM audit_log WHERE action_type = 'ai_draft_generated' "
                       "AND entity_id = %s", (did,)) == 1
    assert len(transport.payloads) == 1


def test_manual_mode_creates_nothing_and_never_calls_the_model(conn_factory, settings):
    app = conn_factory("app")
    mid = make_matter(app)
    transport = Transport()
    manual = replace(settings, ai_mode="manual")
    assert code_of(lambda: generate_ai_deliverable(app, user("bd_student"), mid, "keyword_list", manual,
                                                   transport)) == "ai_manual"
    assert count(app, mid) == 0 and transport.payloads == []


def test_sensitive_model_output_creates_nothing(conn_factory, settings):
    app = conn_factory("app")
    mid = make_matter(app)
    bad = Transport("SSN 123-45-6789")
    assert code_of(lambda: generate_ai_deliverable(app, user("bd_student"), mid, "commercial_summary",
                                                   real(settings), bad)) == "ai_manual"
    assert count(app, mid) == 0


def test_only_student_roles_may_generate_and_unknown_matters_are_not_found(conn_factory, settings):
    app = conn_factory("app")
    mid = make_matter(app)
    t = Transport()
    assert code_of(lambda: generate_ai_deliverable(app, user("bd_lead"), mid, "commercial_summary",
                                                   real(settings), t)) == "forbidden"
    missing = "99999999-9999-4999-8999-999999999999"
    assert code_of(lambda: generate_ai_deliverable(app, user("bd_student"), missing, "commercial_summary",
                                                   real(settings), t)) == "not_found"
    assert code_of(lambda: generate_ai_deliverable(app, user("bd_student"), mid, "poem", real(settings),
                                                   t)) == "invalid"
    assert t.payloads == []


def test_restricted_matters_are_invisible_to_staff_so_no_draft_is_made(conn_factory, settings):
    app = conn_factory("app")
    mid = make_matter(app)
    with app.cursor() as cur:
        cur.execute("UPDATE matter SET export_status = 'restricted' WHERE matter_uuid = %s", (mid,))
    t = Transport()
    assert code_of(lambda: generate_ai_deliverable(app, user("bd_student"), mid, "commercial_summary",
                                                   real(settings), t)) == "not_found"
    assert t.payloads == []


def test_manual_mode_error_carries_a_readable_reason(conn_factory, settings):
    app = conn_factory("app")
    mid = make_matter(app)
    with pytest.raises(WorkflowError) as exc:
        generate_ai_deliverable(app, user("bd_student"), mid, "keyword_list", replace(settings, ai_mode="manual"),
                                Transport())
    assert exc.value.code == "ai_manual" and "off" in exc.value.detail.lower()
