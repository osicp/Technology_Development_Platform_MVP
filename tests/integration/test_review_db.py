"""Slice 6 against real MySQL: review chain persistence, atomicity, visibility (FR-CORRECTION-02, FR-FLAG-05)."""
import threading

import pytest

pymysql = pytest.importorskip("pymysql")
from otd.repo import User  # noqa: E402
from otd.review import CAMPAIGN_READY, WorkflowError  # noqa: E402
from otd.workflow import (apply_decision, create_deliverable, matter_detail, matters_for,  # noqa: E402
                          queue_for)

from .conftest import errno_of  # noqa: E402
from .test_schema import CHECK_VIOLATED, NO_TABLE_PRIV, TRIGGER_SIGNAL, new_matter  # noqa: E402

pytestmark = pytest.mark.integration

IDS = {"pi": 1, "bd_student": 2, "marketing_student": 3, "marketing_lead": 4, "salesforce_specialist": 5,
       "it_support": 6, "commercialization_specialist": 7, "ip_lawyer": 8, "leadership": 9, "mentor": 10,
       "bd_lead": 11}
CHAIN = [("bd_student", "approve"), ("bd_lead", "approve"), ("commercialization_specialist", "approve"),
         ("ip_lawyer", "approve"), ("pi", "approve")]


def user(role):
    return User(f"00000000-0000-4000-8000-{IDS[role]:012d}", f"Synthetic {role}", role,
                "ENGR" if role == "pi" else None, f"{role}@demo.invalid")


def scalar(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]


def draft(conn, matter_uuid, role="bd_student", title="Draft summary"):
    return create_deliverable(conn, user(role), matter_uuid, "commercial_summary", title, "Synthetic draft body.")


def status_of(conn, did):
    return scalar(conn, "SELECT review_status FROM deliverable WHERE deliverable_id = %s", (did,))


def code_of(call):
    with pytest.raises(WorkflowError) as exc:
        call()
    return exc.value.code


def test_bd_lead_role_is_seeded(conn_factory):
    assert scalar(conn_factory("app"), "SELECT role FROM app_user WHERE user_id = %s",
                  (user("bd_lead").user_id,)) == "bd_lead"


def test_full_chain_persists_every_decision_and_audit_entry(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    did = draft(app, mid)
    for role, action in CHAIN:
        apply_decision(app, user(role), did, action)
    assert status_of(app, did) == CAMPAIGN_READY
    assert scalar(app, "SELECT COUNT(*) FROM review_decision WHERE deliverable_id = %s", (did,)) == 5
    assert scalar(app, "SELECT COUNT(*) FROM audit_log WHERE entity_type = 'deliverable' AND entity_id = %s",
                  (did,)) == 6  # created + five decisions


def test_return_stores_the_note_flags_revision_and_goes_back_one_tier(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    did = draft(app, mid)
    apply_decision(app, user("bd_student"), did, "approve")
    apply_decision(app, user("bd_lead"), did, "return", note="Cite the source document.")
    assert status_of(app, did) == "awaiting_student"
    assert scalar(app, "SELECT returned_for_revision FROM deliverable WHERE deliverable_id = %s", (did,)) == 1
    assert scalar(app, "SELECT note FROM review_decision WHERE deliverable_id = %s AND action_type = "
                       "'deliverable_returned'", (did,)) == "Cite the source document."
    apply_decision(app, user("bd_student"), did, "approve")
    assert scalar(app, "SELECT returned_for_revision FROM deliverable WHERE deliverable_id = %s", (did,)) == 0


def test_database_refuses_a_return_without_a_note(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    did = draft(app, mid)
    sql = ("INSERT INTO review_decision (deliverable_id, from_status, to_status, action_type, reviewer_user_id, "
           "reviewer_role, note) VALUES (%s, 'awaiting_lead', 'awaiting_student', 'deliverable_returned', %s, "
           "'bd_lead', %s)")
    for note in (None, "", "   "):
        with pytest.raises(pymysql.MySQLError) as exc:
            with app.cursor() as cur:
                cur.execute(sql, (did, user("bd_lead").user_id, note))
        assert errno_of(exc) == CHECK_VIOLATED, repr(note)


def test_review_decisions_are_append_only(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    did = draft(app, mid)
    apply_decision(app, user("bd_student"), did, "approve")
    rid = scalar(app, "SELECT decision_id FROM review_decision WHERE deliverable_id = %s", (did,))
    for role in ("app", "admin"):
        for sql in ("UPDATE review_decision SET note = 'x' WHERE decision_id = %s",
                    "DELETE FROM review_decision WHERE decision_id = %s"):
            with pytest.raises(pymysql.MySQLError) as exc:
                with conn_factory(role).cursor() as cur:
                    cur.execute(sql, (rid,))
            assert errno_of(exc) in (TRIGGER_SIGNAL, NO_TABLE_PRIV), (role, sql)
    with pytest.raises(pymysql.MySQLError) as exc:
        with conn_factory("admin").cursor() as cur:
            cur.execute("DELETE FROM review_decision WHERE decision_id = %s", (rid,))
    assert errno_of(exc) == TRIGGER_SIGNAL


def test_deliverable_identity_is_immutable_and_undeletable(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    did = draft(app, mid)
    with pytest.raises(pymysql.MySQLError) as exc:
        with app.cursor() as cur:
            cur.execute("UPDATE deliverable SET team = 'marketing' WHERE deliverable_id = %s", (did,))
    assert errno_of(exc) == TRIGGER_SIGNAL
    with pytest.raises(pymysql.MySQLError) as exc:
        with app.cursor() as cur:
            cur.execute("DELETE FROM deliverable WHERE deliverable_id = %s", (did,))
    assert errno_of(exc) == NO_TABLE_PRIV


def test_wrong_role_or_team_is_refused_and_writes_nothing(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    did = draft(app, mid)
    apply_decision(app, user("bd_student"), did, "approve")
    assert code_of(lambda: apply_decision(app, user("marketing_lead"), did, "approve")) == "forbidden"
    assert code_of(lambda: apply_decision(app, user("pi"), did, "approve")) == "forbidden"
    assert status_of(app, did) == "awaiting_lead"
    assert scalar(app, "SELECT COUNT(*) FROM review_decision WHERE deliverable_id = %s", (did,)) == 1


def test_pi_cannot_sign_another_pis_matter(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    did = draft(app, mid)
    for role, action in CHAIN[:-1]:
        apply_decision(app, user(role), did, action)
    other = User("00000000-0000-4000-8000-0000000000ff", "Other PI", "pi", "ENGR", "x@demo.invalid")
    assert code_of(lambda: apply_decision(app, other, did, "approve")) in ("not_found", "not_owner")
    assert status_of(app, did) == "awaiting_pi"


def test_restricted_matters_are_hidden_from_everyone_but_chris_and_dana(conn_factory):
    app = conn_factory("app")
    mid, code = new_matter(app)
    did = draft(app, mid)
    with app.cursor() as cur:
        cur.execute("UPDATE matter SET export_status = 'restricted' WHERE matter_uuid = %s", (mid,))
    assert code_of(lambda: apply_decision(app, user("bd_student"), did, "approve")) == "not_found"
    assert matter_detail(app, user("bd_student"), mid) is None
    assert mid not in [m["matter_uuid"] for m in matters_for(app, user("bd_student"))]
    assert mid in [m["matter_uuid"] for m in matters_for(app, user("commercialization_specialist"))]
    assert mid in [m["matter_uuid"] for m in matters_for(app, user("ip_lawyer"))]
    assert matter_detail(app, user("ip_lawyer"), mid) is not None


def test_concurrent_approvals_apply_exactly_once(conn_factory):
    mid, _ = new_matter(conn_factory("app"))
    did = draft(conn_factory("app"), mid)
    outcomes, barrier = [], threading.Barrier(2)

    def worker(conn):
        barrier.wait()
        try:
            apply_decision(conn, user("bd_student"), did, "approve")
            outcomes.append("ok")
        except WorkflowError as exc:
            outcomes.append(exc.code)

    threads = [threading.Thread(target=worker, args=(conn_factory("app"),)) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(outcomes) == ["forbidden", "ok"]
    check = conn_factory("app")
    assert status_of(check, did) == "awaiting_lead"
    assert scalar(check, "SELECT COUNT(*) FROM review_decision WHERE deliverable_id = %s", (did,)) == 1


def test_queue_is_scoped_to_role_and_team(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    bd_id = draft(app, mid, "bd_student")
    mk_id = draft(app, mid, "marketing_student")
    apply_decision(app, user("bd_student"), bd_id, "approve")
    apply_decision(app, user("marketing_student"), mk_id, "approve")
    bd_queue = {d["deliverable_id"] for d in queue_for(app, user("bd_lead"))}
    mk_queue = {d["deliverable_id"] for d in queue_for(app, user("marketing_lead"))}
    assert bd_id in bd_queue and mk_id not in bd_queue
    assert mk_id in mk_queue and bd_id not in mk_queue
    assert queue_for(app, user("it_support")) == [] and queue_for(app, user("leadership")) == []


def test_pi_only_lists_their_own_matters(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    other = User("00000000-0000-4000-8000-0000000000ff", "Other PI", "pi", "ENGR", "x@demo.invalid")
    assert mid in [m["matter_uuid"] for m in matters_for(app, user("pi"))]
    assert mid not in [m["matter_uuid"] for m in matters_for(app, other)]


def test_sensitive_draft_content_is_refused_and_not_stored(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    marker = "Level1 canary title"
    assert code_of(lambda: create_deliverable(app, user("bd_student"), mid, "commercial_summary", marker,
                                              "Subject SSN 123-45-6789")) == "sensitive_content"
    assert scalar(app, "SELECT COUNT(*) FROM deliverable WHERE title = %s", (marker,)) == 0


def test_only_students_create_deliverables_and_only_for_their_team(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    for role in ("bd_lead", "pi", "ip_lawyer", "it_support"):
        assert code_of(lambda: draft(app, mid, role)) == "forbidden", role
    did = draft(app, mid, "marketing_student")
    assert scalar(app, "SELECT team FROM deliverable WHERE deliverable_id = %s", (did,)) == "marketing"


def test_matter_detail_shows_deliverables_history_and_dispatch_lock(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    did = draft(app, mid)
    for role, action in CHAIN:
        apply_decision(app, user(role), did, action)
    detail = matter_detail(app, user("bd_lead"), mid)
    item = next(d for d in detail["deliverables"] if d["deliverable_id"] == did)
    assert item["review_status"] == CAMPAIGN_READY and len(item["decisions"]) == 5
    assert "export_unverified" in item["blocked_reasons"] and "not_approved" not in item["blocked_reasons"]
    assert item["badge"] == "[Human-Approved]"


# ---- export status control (FR-FLAG-05, FR-REPORTING-03) --------------------------------------
def export_of(conn, mid):
    return scalar(conn, "SELECT export_status FROM matter WHERE matter_uuid = %s", (mid,))


def test_chris_can_clear_export_status_and_the_lock_reason_disappears(conn_factory):
    from otd.workflow import set_export_status
    app = conn_factory("app")
    mid, code = new_matter(app)
    did = draft(app, mid)
    for role, action in CHAIN:
        apply_decision(app, user(role), did, action)
    before = matter_detail(app, user("bd_lead"), mid)["deliverables"][0]["blocked_reasons"]
    assert "export_unverified" in before
    set_export_status(app, user("commercialization_specialist"), mid, "clear")
    assert export_of(app, mid) == "clear"
    after = matter_detail(app, user("bd_lead"), mid)["deliverables"][0]["blocked_reasons"]
    assert after == []
    assert scalar(app, "SELECT COUNT(*) FROM audit_log WHERE entity_type = 'matter' AND entity_id = %s "
                       "AND action_type = 'export_status_changed' AND new_value_masked = 'clear'", (code,)) == 1


def test_restricting_hides_the_matter_and_only_chris_or_dana_can_undo_it(conn_factory):
    from otd.workflow import set_export_status
    app = conn_factory("app")
    mid, _ = new_matter(app)
    set_export_status(app, user("ip_lawyer"), mid, "restricted")
    assert matter_detail(app, user("bd_lead"), mid) is None
    assert code_of(lambda: set_export_status(app, user("bd_lead"), mid, "clear")) == "forbidden"
    set_export_status(app, user("commercialization_specialist"), mid, "clear")
    assert matter_detail(app, user("bd_lead"), mid) is not None


def test_export_status_rules_are_enforced(conn_factory):
    from otd.workflow import set_export_status
    app = conn_factory("app")
    mid, _ = new_matter(app)
    for role in ("bd_student", "bd_lead", "pi", "it_support", "leadership"):
        assert code_of(lambda: set_export_status(app, user(role), mid, "clear")) == "forbidden", role
    for bad in ("unknown", "", "CLEAR", None):
        assert code_of(lambda: set_export_status(app, user("ip_lawyer"), mid, bad)) == "invalid", bad
    assert code_of(lambda: set_export_status(app, user("ip_lawyer"), "no-such-matter", "clear")) == "not_found"
    assert export_of(app, mid) == "unknown"


# ---- slice 7: status cards and checklist data -------------------------------------------------
def test_matter_rows_carry_a_status_card_and_details_carry_submission_data(conn_factory):
    from otd.intake import ConceptUser, process_submission
    from tests.unit.test_intake import good_form
    from .test_schema import PI_ID, YEAR
    app = conn_factory("app")
    pi = ConceptUser(user_id=PI_ID, college_code="ENGR", email="pi@example.invalid")
    result = process_submission(app, pi, good_form(irb_status="not_started"), year=YEAR)
    mid = result.matter_uuid
    card = next(m for m in matters_for(app, user("pi")) if m["matter_uuid"] == mid)["card"]
    assert card["stage"] == "Concept received" and card["last_action"].startswith("Last action: PI")
    did = draft(app, mid)
    apply_decision(app, user("bd_student"), did, "approve")
    card = next(m for m in matters_for(app, user("bd_lead")) if m["matter_uuid"] == mid)["card"]
    assert card["stage"] == "Lead Review" and card["waiting_on"] == "Lead review (BD Lead)"
    assert card["last_action"] == "Last action: BD staff, today" and card["attention"] >= 1
    detail = matter_detail(app, user("bd_lead"), mid)
    assert detail["submission"]["irb_status"] == "not_started"
    assert detail["submission"]["solution_brief"]
    item = detail["deliverables"][0]
    assert item["last_actor_role"] == "bd_student" and item["idle_days"] == 0
    assert isinstance(detail["created_idle_days"], int)


def test_matter_without_a_submission_still_loads(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    detail = matter_detail(app, user("bd_lead"), mid)
    assert detail["submission"] is None
    card = next(m for m in matters_for(app, user("bd_lead")) if m["matter_uuid"] == mid)["card"]
    assert card["stage"] == "Concept received"
