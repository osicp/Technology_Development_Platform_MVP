"""Slice 6: deliverable review chain (FR-CORRECTION-02, FR-FLAG-04/05, FR-REPORTING-03).
Chain: AI draft -> Student -> Lead -> Chris -> Dana -> PI -> Campaign Ready; rejections loop back one tier."""
import pytest

from otd.review import (AI_DRAFT, CAMPAIGN_READY, INITIAL_STATUS, STATUSES, TEAM_ROLES, TIER_ROLES, WorkflowError,
                        available_actions, badge, can_view, decide, dispatch_blocked_reasons, progress, statuses_awaiting, waiting_on,
                        team_of_role)
from otd.rbac import ROLES

CHAIN = ["awaiting_student", "awaiting_lead", "awaiting_chris", "awaiting_dana", "awaiting_pi", CAMPAIGN_READY]
ROLE_AT = {"awaiting_student": "bd_student", "awaiting_lead": "bd_lead",
           "awaiting_chris": "commercialization_specialist", "awaiting_dana": "ip_lawyer", "awaiting_pi": "pi"}
PI = "pi-1"


def act(status, action, role=None, user_id=PI, pi=PI, export="clear", note="", team="bd"):
    return decide(status, action, role=role or ROLE_AT.get(status, "bd_student"), user_id=user_id,
                  matter_pi_id=pi, matter_export_status=export, team=team, note=note)


def code_of(call):
    with pytest.raises(WorkflowError) as exc:
        call()
    return exc.value.code


def test_statuses_and_initial_state():
    assert STATUSES == ("ai_draft",) + tuple(CHAIN)
    assert INITIAL_STATUS == "awaiting_student"


def test_full_chain_approves_in_order_with_the_right_role_at_each_tier():
    status = INITIAL_STATUS
    for expected in CHAIN[1:]:
        t = act(status, "approve")
        assert (t.from_status, t.to_status, t.action_type) == (status, expected, "deliverable_approved")
        status = t.to_status
    assert status == CAMPAIGN_READY


@pytest.mark.parametrize("status,back", [("awaiting_student", "ai_draft"), ("awaiting_lead", "awaiting_student"),
                                         ("awaiting_chris", "awaiting_lead"), ("awaiting_dana", "awaiting_chris"),
                                         ("awaiting_pi", "awaiting_dana")])
def test_return_loops_back_exactly_one_tier_with_the_note(status, back):
    t = act(status, "return", note="  Needs source citations.  ")
    assert t.to_status == back and t.action_type == "deliverable_returned"
    assert t.returned is True and t.note == "Needs source citations."


@pytest.mark.parametrize("note", ["", "   ", None])
def test_return_requires_a_note(note):
    assert code_of(lambda: act("awaiting_lead", "return", note=note)) == "note_required"


def test_overlong_note_is_rejected():
    assert code_of(lambda: act("awaiting_lead", "return", note="x" * 2001)) == "note_too_long"


def test_approve_is_not_a_return():
    assert act("awaiting_lead", "approve", note="ok").returned is False


@pytest.mark.parametrize("status", list(ROLE_AT))
def test_only_the_tier_roles_may_act_and_everyone_else_is_forbidden(status):
    tier_roles = {ROLE_AT[status]}
    for role in ROLES:
        if role in tier_roles:
            continue
        assert code_of(lambda: act(status, "approve", role=role)) == "forbidden", (status, role)
        assert code_of(lambda: act(status, "return", role=role, note="n")) == "forbidden", (status, role)


def test_marketing_team_chain_uses_marketing_roles():
    assert act("awaiting_student", "approve", role="marketing_student", team="marketing").to_status == "awaiting_lead"
    assert act("awaiting_lead", "approve", role="marketing_lead", team="marketing").to_status == "awaiting_chris"
    assert act("awaiting_chris", "approve", team="marketing").to_status == "awaiting_dana"


def test_each_lead_oversees_only_their_own_team():
    assert code_of(lambda: act("awaiting_lead", "approve", role="marketing_lead", team="bd")) == "forbidden"
    assert code_of(lambda: act("awaiting_lead", "approve", role="bd_lead", team="marketing")) == "forbidden"
    assert code_of(lambda: act("awaiting_lead", "return", role="bd_lead", team="marketing", note="n")) == "forbidden"


def test_students_cannot_act_on_the_other_teams_deliverables():
    assert code_of(lambda: act("awaiting_student", "approve", role="marketing_student", team="bd")) == "forbidden"
    assert code_of(lambda: act("awaiting_student", "approve", role="bd_student", team="marketing")) == "forbidden"


def test_unknown_team_is_rejected():
    for team in ("sales", "", None):
        assert code_of(lambda: act("awaiting_lead", "approve", team=team)) == "invalid_team"


def test_team_does_not_restrict_chris_dana_or_the_pi():
    for team in ("bd", "marketing"):
        assert act("awaiting_chris", "approve", team=team).to_status == "awaiting_dana"
        assert act("awaiting_dana", "approve", team=team).to_status == "awaiting_pi"
        assert act("awaiting_pi", "approve", team=team).to_status == CAMPAIGN_READY


def test_team_of_role():
    assert team_of_role("bd_student") == team_of_role("bd_lead") == "bd"
    assert team_of_role("marketing_student") == team_of_role("marketing_lead") == "marketing"
    for role in ("pi", "ip_lawyer", "nope", None):
        assert team_of_role(role) is None
    assert TEAM_ROLES["bd"] == {"bd_student", "bd_lead"}


def test_pi_may_only_act_on_their_own_matter():
    assert code_of(lambda: act("awaiting_pi", "approve", user_id="other-pi")) == "not_owner"
    assert act("awaiting_pi", "approve").to_status == CAMPAIGN_READY


def test_no_tier_can_be_skipped():
    for status in ("awaiting_student", "awaiting_lead"):
        assert act(status, "approve").to_status == CHAIN[CHAIN.index(status) + 1]
    assert code_of(lambda: act("awaiting_student", "approve", role="ip_lawyer")) == "forbidden"
    assert code_of(lambda: act("awaiting_lead", "approve", role="pi")) == "forbidden"


def test_campaign_ready_is_terminal():
    for action in ("approve", "return", "resubmit"):
        assert code_of(lambda: act(CAMPAIGN_READY, action, role="ip_lawyer", note="n")) == "terminal"


def test_ai_draft_only_accepts_resubmit_by_student_roles():
    t = act(AI_DRAFT, "resubmit", role="bd_student")
    assert (t.to_status, t.action_type) == ("awaiting_student", "deliverable_resubmitted")
    assert act(AI_DRAFT, "resubmit", role="marketing_student", team="marketing").to_status == "awaiting_student"
    assert code_of(lambda: act(AI_DRAFT, "resubmit", role="marketing_student", team="bd")) == "forbidden"
    assert code_of(lambda: act(AI_DRAFT, "resubmit", role="bd_lead")) == "forbidden"
    assert code_of(lambda: act(AI_DRAFT, "resubmit", role="marketing_lead", team="marketing")) == "forbidden"
    for action in ("approve", "return"):
        assert code_of(lambda: act(AI_DRAFT, action, role="bd_student", note="n")) == "invalid_action"


def test_resubmit_is_invalid_outside_ai_draft():
    assert code_of(lambda: act("awaiting_lead", "resubmit")) == "invalid_action"


def test_unknown_action_or_status_is_rejected():
    assert code_of(lambda: act("awaiting_lead", "delete")) == "invalid_action"
    assert code_of(lambda: act("done", "approve")) == "invalid_status"
    assert code_of(lambda: act(None, "approve")) == "invalid_status"


def test_restricted_matters_are_workable_only_by_chris_and_dana():
    assert code_of(lambda: act("awaiting_student", "approve", export="restricted")) == "forbidden"
    assert code_of(lambda: act("awaiting_lead", "approve", export="restricted")) == "forbidden"
    assert act("awaiting_chris", "approve", export="restricted").to_status == "awaiting_dana"
    assert act("awaiting_dana", "approve", export="restricted").to_status == "awaiting_pi"


def test_unknown_export_status_does_not_block_review():
    assert act("awaiting_student", "approve", export="unknown").to_status == "awaiting_lead"


# ---- visibility -------------------------------------------------------------------------
def test_restricted_matters_are_visible_only_to_chris_and_dana():
    for role in ROLES:
        expected = role in ("commercialization_specialist", "ip_lawyer")
        assert can_view(role, "u", PI, "restricted") == expected, role


def test_pi_sees_only_their_own_unrestricted_matters():
    assert can_view("pi", PI, PI, "clear") and can_view("pi", PI, PI, "unknown")
    assert not can_view("pi", "other", PI, "clear")


def test_it_support_and_mentor_never_see_deliverables():
    for role in ("it_support", "mentor"):
        assert not can_view(role, "u", PI, "clear")


def test_reviewers_and_leadership_see_unrestricted_matters():
    for role in ("bd_student", "bd_lead", "marketing_student", "marketing_lead", "commercialization_specialist",
                 "ip_lawyer", "leadership", "salesforce_specialist"):
        assert can_view(role, "u", PI, "clear"), role


def test_unknown_role_sees_nothing():
    assert not can_view("admin", "u", PI, "clear") and not can_view(None, "u", PI, "clear")


# ---- queue ----------------------------------------------------------------------------
def test_statuses_awaiting_each_role():
    assert statuses_awaiting("bd_student") == ("ai_draft", "awaiting_student")
    assert statuses_awaiting("marketing_student") == ("ai_draft", "awaiting_student")
    assert statuses_awaiting("marketing_lead") == ("awaiting_lead",)
    assert statuses_awaiting("bd_lead") == ("awaiting_lead",)
    assert statuses_awaiting("commercialization_specialist") == ("awaiting_chris",)
    assert statuses_awaiting("ip_lawyer") == ("awaiting_dana",)
    assert statuses_awaiting("pi") == ("awaiting_pi",)
    for role in ("it_support", "leadership", "mentor", "salesforce_specialist", "nope"):
        assert statuses_awaiting(role) == ()


def test_tier_roles_mapping_is_consistent():
    assert TIER_ROLES["student"] == {"bd_student", "marketing_student"}
    assert TIER_ROLES["lead"] == {"bd_lead", "marketing_lead"}
    assert TIER_ROLES["pi"] == {"pi"}


# ---- badges and hard lock -----------------------------------------------------------------
def test_badges_stay_unverified_until_every_signoff():
    for status in STATUSES[:-1]:
        assert "[AI-Generated Draft]" in badge(status) and "[Unverified]" in badge(status)
    assert badge(CAMPAIGN_READY) == "[Human-Approved]"


def test_returned_status_is_flagged_for_revision():
    assert "[Returned for Revision]" in badge(AI_DRAFT, returned=True)
    assert "[Returned for Revision]" not in badge(AI_DRAFT)


GOOD = dict(export_status="clear", disclosure_declared="pre_disclosure", wellspring_id=None, disclosure_verified=False)


def blocked(status=CAMPAIGN_READY, **over):
    return dispatch_blocked_reasons(status, **{**GOOD, **over})


def test_dispatch_is_allowed_only_when_everything_is_clean():
    assert blocked() == []


def test_unapproved_deliverables_are_always_blocked():
    for status in STATUSES[:-1]:
        assert "not_approved" in blocked(status)


def test_unknown_or_restricted_export_status_blocks_dispatch():
    assert "export_unverified" in blocked(export_status="unknown")
    assert "export_unverified" in blocked(export_status="restricted")


def test_post_disclosure_without_verification_is_a_conflict():
    assert "disclosure_conflict" in blocked(disclosure_declared="post_disclosure")
    assert "disclosure_conflict" in blocked(disclosure_declared="post_disclosure", wellspring_id="WS-1")
    assert "disclosure_conflict" in blocked(disclosure_declared="post_disclosure", disclosure_verified=True)
    assert blocked(disclosure_declared="post_disclosure", wellspring_id="WS-1", disclosure_verified=True) == []


def test_multiple_reasons_are_all_reported():
    assert set(blocked("awaiting_lead", export_status="unknown", disclosure_declared="post_disclosure")) == {
        "not_approved", "export_unverified", "disclosure_conflict"}


# ---- UI helpers ---------------------------------------------------------------------------
def actions(status, role, user_id=PI, export="clear", team="bd"):
    return available_actions(status, role=role, user_id=user_id, matter_pi_id=PI, matter_export_status=export,
                             team=team)


def test_available_actions_follow_the_same_rules_as_decide():
    assert actions("awaiting_student", "bd_student") == ["approve", "return"]
    assert actions("awaiting_lead", "bd_lead") == ["approve", "return"]
    assert actions(AI_DRAFT, "bd_student") == ["resubmit"]
    assert actions("awaiting_pi", "pi") == ["approve", "return"]


def test_no_actions_when_not_permitted():
    assert actions("awaiting_student", "marketing_student") == []      # other team
    assert actions("awaiting_lead", "marketing_lead") == []            # other team
    assert actions("awaiting_lead", "bd_student") == []                # wrong tier
    assert actions("awaiting_pi", "pi", user_id="other") == []         # not the owner
    assert actions("awaiting_student", "bd_student", export="restricted") == []
    assert actions(CAMPAIGN_READY, "ip_lawyer") == []
    assert actions("bogus", "bd_student") == [] and actions("awaiting_lead", "nope") == []


def test_progress_marks_done_current_and_pending_steps():
    labels = [label for label, _ in progress("awaiting_lead")]
    assert labels == ["AI Draft", "Staff Review", "Lead Review", "Commercialization Specialist", "IP Lawyer",
                      "PI", "Campaign Ready"]
    assert [state for _, state in progress("awaiting_lead")] == ["done", "done", "current"] + ["pending"] * 4
    assert [state for _, state in progress(AI_DRAFT)] == ["current"] + ["pending"] * 6
    assert [state for _, state in progress("awaiting_student")] == ["done", "current"] + ["pending"] * 5
    assert [state for _, state in progress(CAMPAIGN_READY)] == ["done"] * 7


def test_progress_for_unknown_status_is_all_pending():
    assert [state for _, state in progress("bogus")] == ["pending"] * 7


def test_waiting_on_names_who_holds_the_deliverable():
    assert waiting_on("awaiting_student", "bd") == "Staff review (BD)"
    assert waiting_on("awaiting_student", "marketing") == "Staff review (Marketing)"
    assert waiting_on("awaiting_lead", "bd") == "Lead review (BD Lead)"
    assert waiting_on("awaiting_lead", "marketing") == "Lead review (Marketing Lead)"
    assert waiting_on("awaiting_chris", "bd") == "Commercialization Specialist"
    assert waiting_on("awaiting_dana", "marketing") == "IP Lawyer"
    assert waiting_on("awaiting_pi", "bd") == "PI"
    assert waiting_on(AI_DRAFT, "bd") == "Revision by staff (returned)"
    assert waiting_on(CAMPAIGN_READY, "bd") == "Complete"
    assert waiting_on("bogus", "bd") == "Unknown"
