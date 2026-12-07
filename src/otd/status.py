"""Status cards, matter-level progress and the required-items checklist (FR-REPORTING).

Pure functions over rows the workflow layer already reads. "Who is handling it" is a team-level role
label, not a person: naming individuals would need staff assignment, which is out of scope.
"""
from __future__ import annotations

from otd.review import CAMPAIGN_READY, PROGRESS_STEPS, STATUSES, progress, waiting_on

ROLE_LABELS = {
    "bd_student": "BD staff", "marketing_student": "Marketing staff", "bd_lead": "BD Lead",
    "marketing_lead": "Marketing Lead", "commercialization_specialist": "Commercialization Specialist",
    "ip_lawyer": "IP Lawyer", "pi": "PI", "leadership": "Leadership",
    "salesforce_specialist": "Salesforce Specialist", "it_support": "IT Support", "mentor": "Mentor",
}
_STAGE_LABEL = {status: label for label, status in PROGRESS_STEPS}


def role_label(role) -> str:
    return ROLE_LABELS.get(role, "OTD staff")


def days_ago_text(days) -> str:
    if days is None:
        return "date unknown"
    if days <= 0:
        return "today"
    return "1 day ago" if days == 1 else f"{days} days ago"


def _last_action(role, days) -> str:
    return f"Last action: {role_label(role)}, {days_ago_text(days)}"


def summarize(deliverables, created_idle_days=0) -> dict:
    if not deliverables:
        return {"stage": "Concept received", "waiting_on": "OTD staff to start a draft",
                "last_action": _last_action("pi", created_idle_days), "total": 0, "approved": 0,
                "awaiting_pi": 0}
    total = len(deliverables)
    approved = sum(1 for x in deliverables if x["review_status"] == CAMPAIGN_READY)
    least = min(deliverables, key=lambda x: STATUSES.index(x["review_status"]))
    recent = min(deliverables, key=lambda x: x["idle_days"] if x.get("idle_days") is not None else 10 ** 9)
    if approved == total:
        stage, holder = "Campaign Ready", "Complete"
    else:
        stage, holder = _STAGE_LABEL[least["review_status"]], waiting_on(least["review_status"], least["team"])
    return {"stage": stage, "waiting_on": holder, "total": total, "approved": approved,
            "last_action": _last_action(recent.get("last_actor_role"), recent.get("idle_days")),
            "awaiting_pi": sum(1 for x in deliverables if x["review_status"] == "awaiting_pi")}


def matter_progress(deliverables) -> list:
    if not deliverables:
        return [("Concept Submitted", "current")] + [(label, "pending") for label, _ in progress("none")]
    least = min(deliverables, key=lambda x: STATUSES.index(x["review_status"]))
    return [("Concept Submitted", "done")] + progress(least["review_status"])


def _item(item, state, status) -> dict:
    return {"item": item, "state": state, "status": status}


def _irb(value):
    return {"approved": ("ok", "Approved"), "not_applicable": ("ok", "Not applicable"),
            "in_progress": ("pending", "In progress"),
            "not_started": ("attention", "Not started")}.get(value, ("attention", "Not provided"))


def _yes_no(value, no_text, yes_text):
    return {"no": ("ok", no_text), "yes": ("pending", yes_text)}.get(value, ("attention", "Not provided"))


def checklist(info, submission, deliverables) -> list:
    sub = submission or {}
    items = [_item("Concept submitted", "ok", "Received")]
    items.append(_item("IRB status", *_irb(sub.get("irb_status"))))
    items.append(_item("MTA/DUA", *_yes_no(sub.get("mta_dua_needed"), "Not needed", "Needed: OTD is handling it")))
    items.append(_item("Export-control declaration",
                       *_yes_no(sub.get("export_control_declared"), "None declared", "Declared: under OTD review")))
    if info.get("disclosure_declared") == "post_disclosure":
        if info.get("disclosure_verified_at"):
            items.append(_item("Disclosure status", "ok", "Post-disclosure, verified by OTD"))
        else:
            items.append(_item("Disclosure status", "attention", "Post-disclosure declared: verification pending"))
    else:
        items.append(_item("Disclosure status", "ok", "Pre-disclosure declared"))
    export = info.get("export_status")
    items.append(_item("Export status", *{"clear": ("ok", "Cleared"),
                                          "restricted": ("pending", "Restricted: handled by OTD")}
                       .get(export, ("pending", "Awaiting export review"))))
    wellspring = info.get("wellspring_id")
    items.append(_item("Wellspring ID", "ok", wellspring) if wellspring
                 else _item("Wellspring ID", "pending", "Pending Wellspring API Sync"))
    total = len(deliverables)
    approved = sum(1 for x in deliverables if x["review_status"] == CAMPAIGN_READY)
    if total == 0:
        items.append(_item("Deliverables approved", "pending", "No deliverables yet"))
    else:
        items.append(_item("Deliverables approved", "ok" if approved == total else "pending",
                           f"{approved} of {total} approved"))
    waiting = sum(1 for x in deliverables if x["review_status"] == "awaiting_pi")
    items.append(_item("Awaiting PI sign-off", "attention", f"{waiting} awaiting PI sign-off") if waiting
                 else _item("Awaiting PI sign-off", "ok", "None waiting"))
    return items


def attention_count(items) -> int:
    return sum(1 for entry in items if entry["state"] == "attention")


PI_ITEMS = ("IRB status", "MTA/DUA", "Export-control declaration")  # the PI supplies these


def pi_needs(items) -> list:
    """Short lines for what only the PI can resolve. Items OTD resolves (verification, export review) are left out."""
    needs = []
    for entry in items:
        if entry["state"] != "attention":
            continue
        if entry["item"] in PI_ITEMS:
            needs.append(f"{entry['item']}: {entry['status']}")
        elif entry["item"] == "Awaiting PI sign-off":
            needs.append(entry["status"].replace("PI sign-off", "your sign-off"))
    return needs


def build_card(info, submission, deliverables, created_idle_days=0) -> dict:
    card = summarize(deliverables, created_idle_days)
    items = checklist(info, submission, deliverables)
    card["attention"] = attention_count(items)
    card["needs"] = pi_needs(items)
    return card
