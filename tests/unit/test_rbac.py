"""Slice 5: role-based navigation and permissions (NFR-SEC, FR-Export holds visibility)."""
import pytest

from otd.rbac import PATH_PERMISSIONS, ROLES, can, nav_for, permission_for_path

ALL_ROLES = ("pi", "bd_student", "bd_lead", "marketing_student", "marketing_lead", "salesforce_specialist",
             "it_support", "commercialization_specialist", "ip_lawyer", "leadership", "mentor")


def test_roles_match_the_database_enum():
    assert set(ROLES) == set(ALL_ROLES)


def test_unknown_or_missing_role_is_denied_everything():
    for role in ("admin", "", None, "PI", "root"):
        assert not can(role, "intake.submit") and nav_for(role) == []


def test_unknown_permission_is_denied():
    assert not can("pi", "made.up") and not can("ip_lawyer", "")


def test_only_the_pi_submits_concepts():
    assert [r for r in ALL_ROLES if can(r, "intake.submit")] == ["pi"]


def test_export_control_holds_are_visible_only_to_chris_and_dana():
    assert {r for r in ALL_ROLES if can(r, "holds.view")} == {"commercialization_specialist", "ip_lawyer"}


def test_blind_triage_tickets_are_visible_only_to_it_support():
    assert {r for r in ALL_ROLES if can(r, "triage.view")} == {"it_support"}


def test_review_queue_excludes_pi_it_support_and_leadership():
    holders = {r for r in ALL_ROLES if can(r, "queue.view")}
    assert holders == {"bd_student", "bd_lead", "marketing_student", "marketing_lead",
                       "commercialization_specialist", "ip_lawyer"}


def test_dashboard_is_for_leadership_the_ip_lawyer_and_the_commercialization_specialist():
    holders = {"leadership", "ip_lawyer", "commercialization_specialist"}
    assert {r for r in ALL_ROLES if can(r, "dashboard.view")} == holders
    for role in holders:
        assert ("Dashboard", "/dashboard") in nav_for(role)


def test_leadership_sees_the_dashboard_and_nothing_operational():
    assert can("leadership", "dashboard.view")
    assert not any(can("leadership", p) for p in ("intake.submit", "queue.view", "holds.view", "triage.view"))


def test_every_role_has_a_home_tab_first():
    for role in ALL_ROLES:
        assert nav_for(role)[0] == ("Home", "/")


def test_every_nav_entry_is_permitted_for_that_role():
    for role in ALL_ROLES:
        for _, path in nav_for(role):
            perm = permission_for_path(path)
            assert perm is None or can(role, perm), (role, path)


def test_every_protected_path_appears_in_some_role_nav():
    shown = {path for r in ALL_ROLES for _, path in nav_for(r)}
    assert set(PATH_PERMISSIONS) <= shown


def test_unlisted_paths_require_a_permission_that_nobody_has():
    perm = permission_for_path("/admin/secret")
    assert perm is not None and not any(can(r, perm) for r in ALL_ROLES)


def test_home_needs_only_a_valid_role():
    assert permission_for_path("/") is None


def test_team_leads_have_the_same_access_as_each_other():
    from otd.rbac import PERMISSIONS
    assert PERMISSIONS["bd_lead"] == PERMISSIONS["marketing_lead"]


def test_only_student_roles_may_add_draft_deliverables():
    assert {r for r in ALL_ROLES if can(r, "deliverable.create")} == {"bd_student", "marketing_student"}


def test_only_chris_and_dana_may_set_export_status():
    assert {r for r in ALL_ROLES if can(r, "export.set")} == {"commercialization_specialist", "ip_lawyer"}


# ---- slice 11c: manual Salesforce refresh -----------------------------------------------------
def test_only_the_salesforce_specialist_may_refresh_the_sync():
    from otd.rbac import ROLES, can
    assert can("salesforce_specialist", "sync.refresh")
    assert [r for r in ROLES if can(r, "sync.refresh")] == ["salesforce_specialist"]
    assert not can("not_a_role", "sync.refresh")


# ---- slice 12: AI pipelines overview ----------------------------------------------------------
def test_pipelines_view_is_for_leadership_it_support_and_the_commercialization_specialist():
    from otd.rbac import PATH_PERMISSIONS, ROLES, can, nav_for
    allowed = [r for r in ROLES if can(r, "pipelines.view")]
    assert allowed == ["it_support", "commercialization_specialist", "leadership"]
    assert PATH_PERMISSIONS["/pipelines"] == "pipelines.view"
    for role in allowed:
        assert ("AI pipelines", "/pipelines") in nav_for(role)
    assert ("AI pipelines", "/pipelines") not in nav_for("pi")
