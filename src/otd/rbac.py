"""Role -> permission map. One source of truth for both the menu and the server-side checks.

Anything not listed is denied (fail closed). Export-control holds are visible only to the
Research Commercialization Specialist and the IP Lawyer; blind triage tickets only to IT Support.
"""
from __future__ import annotations

from typing import Optional

ROLES = ("pi", "bd_student", "bd_lead", "marketing_student", "marketing_lead", "salesforce_specialist",
         "it_support", "commercialization_specialist", "ip_lawyer", "leadership", "mentor")

PERMISSIONS = {
    "pi": {"intake.submit", "matters.view_own"},
    "bd_student": {"queue.view", "matters.view_all", "deliverable.create"},
    "bd_lead": {"queue.view", "matters.view_all"},
    "marketing_student": {"queue.view", "matters.view_all", "deliverable.create"},
    "marketing_lead": {"queue.view", "matters.view_all"},
    "salesforce_specialist": {"matters.view_all", "sync.view", "sync.refresh"},
    "it_support": {"triage.view", "pipelines.view"},
    "commercialization_specialist": {"queue.view", "matters.view_all", "holds.view", "export.set",
                                     "pipelines.view", "dashboard.view"},
    "ip_lawyer": {"queue.view", "matters.view_all", "holds.view", "export.set", "dashboard.view"},
    "leadership": {"dashboard.view", "matters.view_all", "pipelines.view"},
    "mentor": set(),
}

# path -> permission needed. "/" is open to any signed-in user with a known role.
PATH_PERMISSIONS = {
    "/intake": "intake.submit",
    "/matters": "matters.view",
    "/queue": "queue.view",
    "/holds": "holds.view",
    "/triage": "triage.view",
    "/dashboard": "dashboard.view",
    "/pipelines": "pipelines.view",
    "/sync": "sync.view",
}

_NAV = (
    ("Submit concept", "/intake", "intake.submit"),
    ("My matters", "/matters", "matters.view_own"),
    ("All matters", "/matters", "matters.view_all"),
    ("Review queue", "/queue", "queue.view"),
    ("Export holds", "/holds", "holds.view"),
    ("Blind triage", "/triage", "triage.view"),
    ("Dashboard", "/dashboard", "dashboard.view"),
    ("AI pipelines", "/pipelines", "pipelines.view"),
    ("Salesforce sync", "/sync", "sync.view"),
)
_NO_ONE = "deny.all"


def can(role, permission) -> bool:
    if not isinstance(role, str) or not isinstance(permission, str):
        return False
    if permission == "matters.view":
        return can(role, "matters.view_own") or can(role, "matters.view_all")
    return permission in PERMISSIONS.get(role, ())


def nav_for(role) -> list:
    if role not in PERMISSIONS:
        return []
    items, seen = [("Home", "/")], {"/"}
    for label, path, perm in _NAV:
        if can(role, perm) and path not in seen:
            items.append((label, path))
            seen.add(path)
    return items


def permission_for_path(path: str) -> Optional[str]:
    if path == "/":
        return None
    return PATH_PERMISSIONS.get(path, _NO_ONE)
