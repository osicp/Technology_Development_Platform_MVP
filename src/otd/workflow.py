"""Review workflow persistence: create deliverables, apply decisions atomically, queues and matter views.

Rules live in otd.review (pure); this module adds the transaction. A decision locks the deliverable row
(SELECT ... FOR UPDATE), re-checks the rules against the locked state, then writes the new status, an
append-only review_decision and an audit entry together. Hidden (restricted) matters answer not_found.
"""
from __future__ import annotations

import uuid
from typing import Optional

from otd.ai import AI_FIELDS, generate_draft
from otd.level1 import scan_fields
from otd.rbac import can
from otd.status import build_card
from otd.review import (TIER_ROLES, WorkflowError, badge, can_view, decide, dispatch_blocked_reasons,
                        statuses_awaiting, team_of_role)

KINDS = ("commercial_summary", "keyword_list", "marketing_brief")
MAX_BODY = 100_000
MAX_TITLE = 200
MAX_LIST = 500


def _dicts(cur) -> list:
    names = [c[0] for c in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def create_deliverable(conn, user, matter_uuid, kind, title, body, extra_audit: str = "") -> str:
    if user.role not in TIER_ROLES["student"]:
        raise WorkflowError("forbidden")
    if kind not in KINDS or not isinstance(title, str) or not isinstance(body, str):
        raise WorkflowError("invalid")
    title, body = title.strip(), body.strip()
    if not title or not body or len(title) > MAX_TITLE or len(body) > MAX_BODY:
        raise WorkflowError("invalid")
    if scan_fields({"title": title, "body": body}).blocked:
        raise WorkflowError("sensitive_content")
    deliverable_id = str(uuid.uuid4())
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pi_user_id, export_status FROM matter WHERE matter_uuid = %s", (matter_uuid,))
            row = cur.fetchone()
            if row is None or not can_view(user.role, user.user_id, row[0], row[1]):
                raise WorkflowError("not_found")
            cur.execute(
                "INSERT INTO deliverable (deliverable_id, matter_uuid, team, kind, title, body, created_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (deliverable_id, matter_uuid, team_of_role(user.role), kind, title, body, user.user_id))
            cur.execute(
                "INSERT INTO audit_log (actor_user_id, action_type, entity_type, entity_id) "
                "VALUES (%s, 'deliverable_created', 'deliverable', %s)", (user.user_id, deliverable_id))
            if extra_audit:
                cur.execute(
                    "INSERT INTO audit_log (actor_user_id, action_type, entity_type, entity_id) "
                    "VALUES (%s, %s, 'deliverable', %s)", (user.user_id, extra_audit, deliverable_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return deliverable_id


def apply_decision(conn, user, deliverable_id, action, note=""):
    conn.begin()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT d.review_status, d.team, m.pi_user_id, m.export_status, m.matter_uuid "
                "FROM deliverable d JOIN matter m ON m.matter_uuid = d.matter_uuid "
                "WHERE d.deliverable_id = %s FOR UPDATE OF d", (deliverable_id,))
            row = cur.fetchone()
            if row is None:
                raise WorkflowError("not_found")
            status, team, pi_user_id, export_status, matter_uuid = row
            if not can_view(user.role, user.user_id, pi_user_id, export_status):
                raise WorkflowError("not_found")
            t = decide(status, action, role=user.role, user_id=user.user_id, matter_pi_id=pi_user_id,
                       matter_export_status=export_status, team=team, note=note)
            cur.execute("UPDATE deliverable SET review_status = %s, returned_for_revision = %s, "
                        "last_activity_at = NOW(3) WHERE deliverable_id = %s",
                        (t.to_status, 1 if t.returned else 0, deliverable_id))
            cur.execute(
                "INSERT INTO review_decision (deliverable_id, from_status, to_status, action_type, "
                "reviewer_user_id, reviewer_role, note) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (deliverable_id, t.from_status, t.to_status, t.action_type, user.user_id, user.role,
                 t.note or None))
            cur.execute(
                "INSERT INTO audit_log (actor_user_id, action_type, entity_type, entity_id, field_changed, "
                "old_value_masked, new_value_masked) VALUES (%s, %s, 'deliverable', %s, 'review_status', %s, %s)",
                (user.user_id, t.action_type, deliverable_id, t.from_status, t.to_status))
            cur.execute("UPDATE matter SET last_activity_at = NOW(3) WHERE matter_uuid = %s", (matter_uuid,))
        conn.commit()
        return t
    except Exception:
        conn.rollback()
        raise


def matters_for(conn, user) -> list:
    with conn.cursor() as cur:
        cur.execute("SELECT matter_uuid, tracking_code, title, lifecycle_state, export_status, "
                    "disclosure_declared, disclosure_verified_at, pathway, wellspring_id, pi_user_id, created_at, "
                    "last_activity_at, DATEDIFF(NOW(3), created_at) AS created_idle_days "
                    "FROM matter ORDER BY created_at DESC LIMIT %s", (MAX_LIST,))
        rows = [r for r in _dicts(cur)
                if can_view(user.role, user.user_id, r["pi_user_id"], r["export_status"])]
        if not rows:
            return rows
        ids = [r["matter_uuid"] for r in rows]
        marks = ", ".join(["%s"] * len(ids))
        cur.execute(
            "SELECT d.matter_uuid, d.review_status, d.team, DATEDIFF(NOW(3), d.last_activity_at) AS idle_days, "
            "COALESCE((SELECT r.reviewer_role FROM review_decision r WHERE r.deliverable_id = d.deliverable_id "
            "ORDER BY r.decision_id DESC LIMIT 1), cu.role) AS last_actor_role "
            "FROM deliverable d JOIN app_user cu ON cu.user_id = d.created_by "
            f"WHERE d.matter_uuid IN ({marks})", ids)
        deliverables = {}
        for item in _dicts(cur):
            deliverables.setdefault(item["matter_uuid"], []).append(item)
        cur.execute("SELECT matter_uuid, irb_status, mta_dua_needed, export_control_declared "
                    f"FROM concept_submission WHERE matter_uuid IN ({marks})", ids)
        submissions = {s["matter_uuid"]: s for s in _dicts(cur)}
    for row in rows:
        row["card"] = build_card(row, submissions.get(row["matter_uuid"]),
                                 deliverables.get(row["matter_uuid"], []), row["created_idle_days"])
    return rows


def queue_for(conn, user) -> list:
    statuses = statuses_awaiting(user.role)
    if not statuses:
        return []
    team = team_of_role(user.role)
    sql = ("SELECT d.deliverable_id, d.title, d.team, d.review_status, d.returned_for_revision, "
           "d.last_activity_at, DATEDIFF(NOW(3), d.last_activity_at) AS idle_days, m.matter_uuid, "
           "m.tracking_code, m.pi_user_id, m.export_status FROM deliverable d "
           "JOIN matter m ON m.matter_uuid = d.matter_uuid WHERE d.review_status IN ("
           + ", ".join(["%s"] * len(statuses)) + ")")
    params = list(statuses)
    if team:
        sql += " AND d.team = %s"
        params.append(team)
    sql += " ORDER BY d.last_activity_at ASC LIMIT %s"
    params.append(MAX_LIST)
    with conn.cursor() as cur:
        cur.execute(sql, params)
        rows = _dicts(cur)
    return [r for r in rows if can_view(user.role, user.user_id, r["pi_user_id"], r["export_status"])]


def matter_detail(conn, user, matter_uuid) -> Optional[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT matter_uuid, tracking_code, title, lifecycle_state, export_status, "
                    "disclosure_declared, disclosure_verified_at, pathway, wellspring_id, pi_user_id, "
                    "created_at, last_activity_at, DATEDIFF(NOW(3), created_at) AS created_idle_days "
                    "FROM matter WHERE matter_uuid = %s", (matter_uuid,))
        found = _dicts(cur)
        if not found or not can_view(user.role, user.user_id, found[0]["pi_user_id"], found[0]["export_status"]):
            return None
        matter = found[0]
        cur.execute("SELECT d.deliverable_id, d.team, d.kind, d.title, d.body, d.review_status, "
                    "d.returned_for_revision, d.created_at, d.last_activity_at, "
                    "DATEDIFF(NOW(3), d.last_activity_at) AS idle_days, "
                    "(SELECT u.role FROM app_user u WHERE u.user_id = d.created_by) AS creator_role "
                    "FROM deliverable d WHERE d.matter_uuid = %s ORDER BY d.created_at", (matter_uuid,))
        deliverables = _dicts(cur)
        for item in deliverables:
            cur.execute("SELECT r.from_status, r.to_status, r.action_type, r.reviewer_role, r.note, r.decided_at, "
                        "u.display_name AS reviewer FROM review_decision r "
                        "JOIN app_user u ON u.user_id = r.reviewer_user_id "
                        "WHERE r.deliverable_id = %s ORDER BY r.decision_id", (item["deliverable_id"],))
            item["decisions"] = _dicts(cur)
            item["last_actor_role"] = item["decisions"][-1]["reviewer_role"] if item["decisions"] \
                else item["creator_role"]
            item["badge"] = badge(item["review_status"], bool(item["returned_for_revision"]))
            item["blocked_reasons"] = dispatch_blocked_reasons(
                item["review_status"], export_status=matter["export_status"],
                disclosure_declared=matter["disclosure_declared"], wellspring_id=matter["wellspring_id"],
                disclosure_verified=matter["disclosure_verified_at"] is not None)
        ids = [d["deliverable_id"] for d in deliverables]
        sql = ("SELECT a.audit_id, a.action_type, a.entity_type, a.field_changed, a.old_value_masked, "
               "a.new_value_masked, a.recorded_at, u.display_name AS actor FROM audit_log a "
               "LEFT JOIN app_user u ON u.user_id = a.actor_user_id "
               "WHERE (a.entity_type = 'matter' AND a.entity_id = %s)")
        params = [matter["tracking_code"]]
        if ids:
            sql += " OR (a.entity_type = 'deliverable' AND a.entity_id IN (" + ", ".join(["%s"] * len(ids)) + "))"
            params += ids
        sql += " ORDER BY a.audit_id DESC LIMIT 50"
        cur.execute(sql, params)
        audit = _dicts(cur)
        cur.execute("SELECT irb_status, mta_dua_needed, export_control_declared, solution_brief FROM concept_submission "
                    "WHERE matter_uuid = %s", (matter_uuid,))
        found_submission = _dicts(cur)
    return {"matter": matter, "deliverables": deliverables, "audit": audit,
            "submission": found_submission[0] if found_submission else None,
            "created_idle_days": matter["created_idle_days"]}


EXPORT_CHOICES = ("clear", "restricted")


def set_export_status(conn, user, matter_uuid, status) -> None:
    """Only the Commercialization Specialist and IP Lawyer decide export status (FR-FLAG-05). Audit-logged."""
    if not can(user.role, "export.set"):
        raise WorkflowError("forbidden")
    if status not in EXPORT_CHOICES:
        raise WorkflowError("invalid")
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT tracking_code, pi_user_id, export_status FROM matter WHERE matter_uuid = %s",
                        (matter_uuid,))
            row = cur.fetchone()
            if row is None or not can_view(user.role, user.user_id, row[1], row[2]):
                raise WorkflowError("not_found")
            code, _, old = row
            cur.execute("UPDATE matter SET export_status = %s, last_activity_at = NOW(3) WHERE matter_uuid = %s",
                        (status, matter_uuid))
            cur.execute(
                "INSERT INTO audit_log (actor_user_id, action_type, entity_type, entity_id, field_changed, "
                "old_value_masked, new_value_masked) VALUES (%s, 'export_status_changed', 'matter', %s, "
                "'export_status', %s, %s)", (user.user_id, code, old, status))
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def generate_ai_deliverable(conn, user, matter_uuid, kind, settings, transport=None) -> str:
    """Ask the AI adapter for a draft and save it as an unverified deliverable (ai_draft status).

    Manual mode, blocked input or any model failure raises WorkflowError("ai_manual") and saves nothing."""
    if user.role not in TIER_ROLES["student"]:
        raise WorkflowError("forbidden")
    if kind not in KINDS:
        raise WorkflowError("invalid")
    with conn.cursor() as cur:
        cur.execute("SELECT m.pi_user_id, m.export_status, c.problem_statement, c.solution_brief, "
                    "c.technical_description, c.competitive_advantage, c.target_markets "
                    "FROM matter m LEFT JOIN concept_submission c ON c.matter_uuid = m.matter_uuid "
                    "WHERE m.matter_uuid = %s", (matter_uuid,))
        row = cur.fetchone()
    if row is None or not can_view(user.role, user.user_id, row[0], row[1]):
        raise WorkflowError("not_found")
    if row[2] is None:
        raise WorkflowError("invalid")
    result = generate_draft(settings, kind, dict(zip(AI_FIELDS, row[2:])), transport)
    if result.mode != "real":
        raise WorkflowError("ai_manual", detail=result.detail)
    return create_deliverable(conn, user, matter_uuid, kind, result.title, result.body,
                              extra_audit="ai_draft_generated")
