"""Deliverable review chain (FR-CORRECTION-02, FR-FLAG-04/05, FR-REPORTING-03). Pure rules, no I/O.

Chain: AI draft -> Student -> Lead -> Chris -> Dana -> PI -> Campaign Ready. The status says who must
sign next. A return loops back exactly one tier with a mandatory note. Matters with export_status
'restricted' (MTA/DUA/EAR/ITAR) are workable and visible only to Chris and Dana.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

AI_DRAFT = "ai_draft"
CAMPAIGN_READY = "campaign_ready"
STATUSES = (AI_DRAFT, "awaiting_student", "awaiting_lead", "awaiting_chris", "awaiting_dana", "awaiting_pi",
            CAMPAIGN_READY)
INITIAL_STATUS = "awaiting_student"
TIER_ROLES = {
    "student": {"bd_student", "marketing_student"},
    "lead": {"bd_lead", "marketing_lead"},
    "chris": {"commercialization_specialist"},
    "dana": {"ip_lawyer"},
    "pi": {"pi"},
}
# Student and Lead tiers are team-scoped: each Lead oversees only their own team's staff and work.
TEAM_ROLES = {"bd": {"bd_student", "bd_lead"}, "marketing": {"marketing_student", "marketing_lead"}}
TEAM_TIERS = ("student", "lead")
RESTRICTED_ROLES = {"commercialization_specialist", "ip_lawyer"}
VIEW_ROLES = {"bd_student", "bd_lead", "marketing_student", "marketing_lead", "commercialization_specialist", "ip_lawyer",
              "leadership", "salesforce_specialist"}
MAX_NOTE = 2000
_ACTIONS = ("approve", "return", "resubmit")


class WorkflowError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code = code
        self.detail = detail  # short, safe phrase for the person; never submitted text


@dataclass(frozen=True)
class Transition:
    from_status: str
    to_status: str
    action_type: str
    note: str
    returned: bool


def _clean_note(note) -> str:
    text = note.strip() if isinstance(note, str) else ""
    if len(text) > MAX_NOTE:
        raise WorkflowError("note_too_long")
    return text


def team_of_role(role) -> Optional[str]:
    for team, roles in TEAM_ROLES.items():
        if role in roles:
            return team
    return None


def decide(status, action, *, role, user_id, matter_pi_id, matter_export_status, team,
           note="") -> Transition:
    if status not in STATUSES:
        raise WorkflowError("invalid_status")
    if status == CAMPAIGN_READY:
        raise WorkflowError("terminal")
    if action not in _ACTIONS:
        raise WorkflowError("invalid_action")
    if (status == AI_DRAFT) != (action == "resubmit"):
        raise WorkflowError("invalid_action")

    if team not in TEAM_ROLES:
        raise WorkflowError("invalid_team")

    tier = "student" if status == AI_DRAFT else status[len("awaiting_"):]
    if role not in TIER_ROLES[tier]:
        raise WorkflowError("forbidden")
    if tier in TEAM_TIERS and role not in TEAM_ROLES[team]:
        raise WorkflowError("forbidden")
    if matter_export_status == "restricted" and role not in RESTRICTED_ROLES:
        raise WorkflowError("forbidden")
    if tier == "pi" and user_id != matter_pi_id:
        raise WorkflowError("not_owner")

    text = _clean_note(note)
    index = STATUSES.index(status)
    if action == "resubmit":
        return Transition(status, INITIAL_STATUS, "deliverable_resubmitted", text, False)
    if action == "approve":
        return Transition(status, STATUSES[index + 1], "deliverable_approved", text, False)
    if not text:
        raise WorkflowError("note_required")
    return Transition(status, STATUSES[index - 1], "deliverable_returned", text, True)


def can_view(role, user_id, matter_pi_id, export_status) -> bool:
    if export_status == "restricted":
        return role in RESTRICTED_ROLES
    if role == "pi":
        return user_id == matter_pi_id
    return role in VIEW_ROLES


def statuses_awaiting(role) -> tuple:
    result = []
    if role in TIER_ROLES["student"]:
        result.append(AI_DRAFT)
    for tier, roles in TIER_ROLES.items():
        if role in roles:
            result.append(f"awaiting_{tier}")
    return tuple(result)


def badge(status, returned: bool = False) -> str:
    if status == CAMPAIGN_READY:
        return "[Human-Approved]"
    text = "[AI-Generated Draft] [Unverified]"
    return text + " [Returned for Revision]" if returned else text


def dispatch_blocked_reasons(status, *, export_status, disclosure_declared, wellspring_id,
                             disclosure_verified) -> List[str]:
    reasons = []
    if status != CAMPAIGN_READY:
        reasons.append("not_approved")
    if export_status != "clear":
        reasons.append("export_unverified")
    if disclosure_declared == "post_disclosure" and not (wellspring_id and disclosure_verified):
        reasons.append("disclosure_conflict")
    return reasons


PROGRESS_STEPS = (("AI Draft", AI_DRAFT), ("Staff Review", "awaiting_student"), ("Lead Review", "awaiting_lead"),
                  ("Commercialization Specialist", "awaiting_chris"), ("IP Lawyer", "awaiting_dana"),
                  ("PI", "awaiting_pi"), ("Campaign Ready", CAMPAIGN_READY))


def available_actions(status, *, role, user_id, matter_pi_id, matter_export_status, team) -> list:
    """Actions this person may take now. Uses decide() itself so the buttons can never disagree with the rules."""
    actions = []
    for action in ("approve", "return", "resubmit"):
        try:
            decide(status, action, role=role, user_id=user_id, matter_pi_id=matter_pi_id,
                   matter_export_status=matter_export_status, team=team, note="x")
        except WorkflowError:
            continue
        actions.append(action)
    return actions


def progress(status) -> list:
    """(label, state) per chain step; state is done, current or pending."""
    if status not in STATUSES:
        return [(label, "pending") for label, _ in PROGRESS_STEPS]
    position = STATUSES.index(status)
    done_all = status == CAMPAIGN_READY
    result = []
    for index, (label, _) in enumerate(PROGRESS_STEPS):
        if done_all or index < position:
            state = "done"
        elif index == position:
            state = "current"
        else:
            state = "pending"
        result.append((label, state))
    return result


_TEAM_LABEL = {"bd": "BD", "marketing": "Marketing"}


def waiting_on(status, team) -> str:
    """Plain-language holder of a deliverable, for the detail page."""
    label = _TEAM_LABEL.get(team, str(team))
    return {
        AI_DRAFT: "Revision by staff (returned)",
        "awaiting_student": f"Staff review ({label})",
        "awaiting_lead": f"Lead review ({label} Lead)",
        "awaiting_chris": "Commercialization Specialist",
        "awaiting_dana": "IP Lawyer",
        "awaiting_pi": "PI",
        CAMPAIGN_READY: "Complete",
    }.get(status, "Unknown")
