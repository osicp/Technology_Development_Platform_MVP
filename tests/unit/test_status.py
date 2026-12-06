"""Slice 7: PI/staff status cards, matter progress and checklist (pure; derived from existing data)."""
import pytest

from otd.status import (ROLE_LABELS, attention_count, checklist, days_ago_text, matter_progress, role_label,
                        summarize)


def d(status, team="bd", actor="bd_student", idle=2):
    return {"review_status": status, "team": team, "last_actor_role": actor, "idle_days": idle}


def by_item(items):
    return {i["item"]: i for i in items}


def test_role_labels_are_team_level_not_personal():
    assert role_label("bd_student") == "BD staff" and role_label("marketing_student") == "Marketing staff"
    assert role_label("bd_lead") == "BD Lead" and role_label("marketing_lead") == "Marketing Lead"
    assert role_label("commercialization_specialist") == "Commercialization Specialist"
    assert role_label("ip_lawyer") == "IP Lawyer" and role_label("pi") == "PI"
    assert role_label("nope") == "OTD staff" and role_label(None) == "OTD staff"
    assert "bd_student" in ROLE_LABELS


@pytest.mark.parametrize("days,text", [(0, "today"), (1, "1 day ago"), (2, "2 days ago"), (30, "30 days ago"),
                                       (-1, "today"), (None, "date unknown")])
def test_days_ago_text(days, text):
    assert days_ago_text(days) == text


def test_matter_without_deliverables_is_concept_received():
    s = summarize([], created_idle_days=3)
    assert s["stage"] == "Concept received" and s["waiting_on"] == "OTD staff to start a draft"
    assert s["last_action"] == "Last action: PI, 3 days ago" and (s["total"], s["approved"], s["awaiting_pi"]) == (0, 0, 0)


def test_single_deliverable_summary_uses_role_label_and_days():
    s = summarize([d("awaiting_lead")])
    assert (s["stage"], s["waiting_on"]) == ("Lead Review", "Lead review (BD Lead)")
    assert s["last_action"] == "Last action: BD staff, 2 days ago"


def test_least_advanced_deliverable_defines_the_matter_stage():
    s = summarize([d("awaiting_pi", idle=5), d("awaiting_student", actor="marketing_student", team="marketing", idle=1)])
    assert s["stage"] == "Staff Review" and s["waiting_on"] == "Staff review (Marketing)"
    assert s["awaiting_pi"] == 1 and s["total"] == 2
    assert s["last_action"] == "Last action: Marketing staff, 1 day ago"  # most recent activity


def test_returned_deliverable_is_the_least_advanced():
    s = summarize([d("ai_draft"), d("awaiting_dana")])
    assert s["stage"] == "AI Draft" and s["waiting_on"] == "Revision by staff (returned)"


def test_all_approved_is_campaign_ready():
    s = summarize([d("campaign_ready"), d("campaign_ready")])
    assert (s["stage"], s["waiting_on"], s["approved"], s["total"]) == ("Campaign Ready", "Complete", 2, 2)


def test_matter_progress_without_deliverables_starts_at_concept_submitted():
    steps = matter_progress([])
    assert steps[0] == ("Concept Submitted", "current") and all(state == "pending" for _, state in steps[1:])


def test_matter_progress_follows_the_least_advanced_deliverable():
    steps = matter_progress([d("awaiting_lead")])
    assert [label for label, _ in steps] == ["Concept Submitted", "AI Draft", "Staff Review", "Lead Review",
                                             "Commercialization Specialist", "IP Lawyer", "PI", "Campaign Ready"]
    assert [state for _, state in steps] == ["done", "done", "done", "current", "pending", "pending", "pending",
                                             "pending"]
    assert all(state == "done" for _, state in matter_progress([d("campaign_ready")]))


INFO = {"disclosure_declared": "pre_disclosure", "disclosure_verified_at": None, "export_status": "unknown",
        "wellspring_id": None}
SUB = {"irb_status": "approved", "mta_dua_needed": "no", "export_control_declared": "no"}


def test_checklist_lists_every_tracked_item_in_order():
    names = [i["item"] for i in checklist(INFO, SUB, [])]
    assert names == ["Concept submitted", "IRB status", "MTA/DUA", "Export-control declaration", "Disclosure status",
                     "Export status", "Wellspring ID", "Deliverables approved", "Awaiting PI sign-off"]


def test_every_checklist_entry_has_a_status_text_and_a_valid_state():
    for entry in checklist(INFO, SUB, [d("awaiting_pi")]):
        assert entry["status"] and entry["state"] in ("ok", "pending", "attention"), entry


@pytest.mark.parametrize("value,state,text", [("approved", "ok", "Approved"), ("not_applicable", "ok", "Not applicable"),
                                              ("in_progress", "pending", "In progress"),
                                              ("not_started", "attention", "Not started"),
                                              ("unknown", "attention", "Not provided")])
def test_irb_item(value, state, text):
    e = by_item(checklist(INFO, {**SUB, "irb_status": value}, []))["IRB status"]
    assert (e["state"], e["status"]) == (state, text)


@pytest.mark.parametrize("field,item", [("mta_dua_needed", "MTA/DUA"), ("export_control_declared",
                                                                         "Export-control declaration")])
def test_yes_no_unknown_items(field, item):
    assert by_item(checklist(INFO, {**SUB, field: "no"}, []))[item]["state"] == "ok"
    assert by_item(checklist(INFO, {**SUB, field: "yes"}, []))[item]["state"] == "pending"
    e = by_item(checklist(INFO, {**SUB, field: "unknown"}, []))[item]
    assert (e["state"], e["status"]) == ("attention", "Not provided")


def test_missing_submission_means_not_provided():
    items = by_item(checklist(INFO, None, []))
    for name in ("IRB status", "MTA/DUA", "Export-control declaration"):
        assert items[name]["state"] == "attention"


def test_disclosure_status_item():
    assert by_item(checklist(INFO, SUB, []))["Disclosure status"]["state"] == "ok"
    post = {**INFO, "disclosure_declared": "post_disclosure"}
    assert by_item(checklist(post, SUB, []))["Disclosure status"]["state"] == "attention"
    verified = {**post, "disclosure_verified_at": "2026-12-01"}
    assert by_item(checklist(verified, SUB, []))["Disclosure status"]["state"] == "ok"


def test_export_status_item():
    for value, state in (("clear", "ok"), ("restricted", "pending"), ("unknown", "pending")):
        assert by_item(checklist({**INFO, "export_status": value}, SUB, []))["Export status"]["state"] == state


def test_wellspring_item_shows_pending_sync_until_populated():
    e = by_item(checklist(INFO, SUB, []))["Wellspring ID"]
    assert (e["state"], e["status"]) == ("pending", "Pending Wellspring API Sync")
    e = by_item(checklist({**INFO, "wellspring_id": "WS-77"}, SUB, []))["Wellspring ID"]
    assert (e["state"], e["status"]) == ("ok", "WS-77")


def test_deliverable_items():
    none = by_item(checklist(INFO, SUB, []))
    assert none["Deliverables approved"]["status"] == "No deliverables yet" and none["Deliverables approved"]["state"] == "pending"
    mixed = by_item(checklist(INFO, SUB, [d("campaign_ready"), d("awaiting_pi")]))
    assert mixed["Deliverables approved"]["status"] == "1 of 2 approved" and mixed["Deliverables approved"]["state"] == "pending"
    assert mixed["Awaiting PI sign-off"]["state"] == "attention" and mixed["Awaiting PI sign-off"]["status"] == "1 awaiting PI sign-off"
    done = by_item(checklist(INFO, SUB, [d("campaign_ready")]))
    assert done["Deliverables approved"]["state"] == "ok" and done["Awaiting PI sign-off"]["state"] == "ok"


def test_attention_count_counts_only_attention_items():
    items = checklist(INFO, {"irb_status": "not_started", "mta_dua_needed": "unknown", "export_control_declared": "no"},
                      [d("awaiting_pi")])
    assert attention_count(items) == 3  # IRB, MTA/DUA, awaiting PI
    assert attention_count([]) == 0


def test_card_lists_only_what_the_pi_can_act_on_in_short_lines():
    from otd.status import build_card
    info = {**INFO}
    sub = {"irb_status": "not_started", "mta_dua_needed": "unknown", "export_control_declared": "no"}
    card = build_card(info, sub, [d("awaiting_pi"), d("awaiting_pi")], 0)
    assert card["needs"] == ["IRB status: Not started", "MTA/DUA: Not provided", "2 awaiting your sign-off"]


def test_needs_exclude_items_only_otd_can_resolve():
    from otd.status import build_card
    post = {**INFO, "disclosure_declared": "post_disclosure"}   # verification is OTD's job, not the PI's
    card = build_card(post, SUB, [d("awaiting_lead")], 0)
    assert card["needs"] == [] and card["attention"] == 1
