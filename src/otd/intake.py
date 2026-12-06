"""Concept intake service (FR-Registration-01/02, FR-Compliance-01, FR-Registration-03).

Flow: validate -> Level 1 scan -> either a metadata-only blind triage ticket (nothing else is
stored) or one transaction that allocates the tracking code and writes matter, concept
submission and audit entry. The audit entry carries identifiers only, never form text.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Tuple

from otd.level1 import scan_fields
from otd.tracking import allocate_tracking_code

ACCEPTED, BLOCKED, INVALID = "accepted", "blocked", "invalid"

TEXT_FIELDS = ("title", "inventor_bio", "problem_statement", "solution_brief",
               "technical_description", "rd_steps", "competitive_advantage", "target_markets")
MAX_TITLE = 200
MAX_BODY = 20_000

ENUMS = {
    "disclosure_declared": ("pre_disclosure", "post_disclosure"),
    "irb_status": ("not_started", "in_progress", "approved", "not_applicable", "unknown"),
    "mta_dua_needed": ("yes", "no", "unknown"),
    "export_control_declared": ("yes", "no", "unknown"),
}
OPTIONAL_ENUMS = ("irb_status", "mta_dua_needed", "export_control_declared")  # default "unknown"


@dataclass(frozen=True)
class ConceptUser:
    user_id: str
    college_code: str
    email: str


@dataclass(frozen=True)
class ValidationResult:
    errors: Mapping[str, str]
    cleaned: Mapping[str, str]


@dataclass(frozen=True)
class SubmissionResult:
    status: str
    errors: Mapping[str, str] = field(default_factory=dict)
    tracking_code: str = ""
    matter_uuid: str = ""
    incident_id: str = ""
    categories: Tuple[str, ...] = ()
    fields: Tuple[str, ...] = ()


def validate_form(data: Mapping[str, Any]) -> ValidationResult:
    errors, cleaned = {}, {}
    for name in TEXT_FIELDS:
        value = data.get(name)
        if not isinstance(value, str):
            errors[name] = "required"
            continue
        value = value.strip()
        if not value:
            errors[name] = "required"
        elif len(value) > (MAX_TITLE if name == "title" else MAX_BODY):
            errors[name] = "too long"
        else:
            cleaned[name] = value
    for name, allowed in ENUMS.items():
        if name not in data and name in OPTIONAL_ENUMS:
            cleaned[name] = "unknown"
        elif data.get(name) in allowed:
            cleaned[name] = data[name]
        else:
            errors[name] = "invalid choice"
    return ValidationResult(errors=errors, cleaned=cleaned)


def _blocked(conn, user: ConceptUser, scan, channel: str) -> SubmissionResult:
    categories = sorted({c for cats in scan.findings.values() for c in cats})
    incident_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO blind_triage_ticket (incident_id, sender_email, ingress_channel, rule_category, "
            "zero_bytes_persisted) VALUES (%s, %s, %s, %s, %s)",
            (incident_id, user.email, channel, ",".join(categories)[:40], 1),
        )
    conn.commit()
    fields = tuple(n for n in TEXT_FIELDS if n in scan.findings)
    return SubmissionResult(status=BLOCKED, incident_id=incident_id, categories=tuple(categories), fields=fields)


def _accepted(conn, user: ConceptUser, cleaned: Mapping[str, str], year: int) -> SubmissionResult:
    matter_uuid, submission_id = str(uuid.uuid4()), str(uuid.uuid4())
    code = allocate_tracking_code(conn, year, user.college_code)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO matter (matter_uuid, tracking_code, title, lifecycle_state, disclosure_declared, "
            "export_status, pathway, college_code, pi_user_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (matter_uuid, code, cleaned["title"], "concept_submitted", cleaned["disclosure_declared"],
             "unknown", "unassigned", user.college_code, user.user_id),
        )
        cur.execute(
            "INSERT INTO concept_submission (submission_id, matter_uuid, intake_channel, inventor_bio, "
            "problem_statement, solution_brief, technical_description, rd_steps, competitive_advantage, "
            "target_markets, irb_status, mta_dua_needed, export_control_declared) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (submission_id, matter_uuid, "fau_sso", cleaned["inventor_bio"], cleaned["problem_statement"],
             cleaned["solution_brief"], cleaned["technical_description"], cleaned["rd_steps"],
             cleaned["competitive_advantage"], cleaned["target_markets"], cleaned["irb_status"],
             cleaned["mta_dua_needed"], cleaned["export_control_declared"]),
        )
        cur.execute(
            "INSERT INTO audit_log (actor_user_id, action_type, entity_type, entity_id) VALUES (%s, %s, %s, %s)",
            (user.user_id, "concept_submitted", "matter", code),
        )
    conn.commit()
    return SubmissionResult(status=ACCEPTED, tracking_code=code, matter_uuid=matter_uuid)


def process_submission(conn, user: ConceptUser, data: Mapping[str, Any], *, year: int = None,
                       channel: str = "portal") -> SubmissionResult:
    validation = validate_form(data)
    if validation.errors:
        return SubmissionResult(status=INVALID, errors=dict(validation.errors))
    scan = scan_fields({name: validation.cleaned[name] for name in TEXT_FIELDS})
    try:
        if scan.blocked:
            return _blocked(conn, user, scan, channel)
        return _accepted(conn, user, validation.cleaned, year or datetime.now(timezone.utc).year)
    except Exception:
        conn.rollback()
        raise
