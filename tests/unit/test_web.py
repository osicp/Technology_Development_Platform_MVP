"""Slice 5: sign-in stand-in, role-based navigation, server-side authorization, intake pages.
Runs where FastAPI + httpx are installed; uses a fake repository so no database is needed."""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from otd.app import create_app  # noqa: E402
from otd.config import Settings  # noqa: E402
from otd.intake import ACCEPTED, BLOCKED, INVALID, SubmissionResult  # noqa: E402
from otd.rbac import PATH_PERMISSIONS, ROLES, can, nav_for  # noqa: E402
from otd.repo import User  # noqa: E402
from otd.review import WorkflowError, decide  # noqa: E402,F401
from otd.sync import SyncResult  # noqa: E402

ENV = {"DB_APP_USER": "a", "DB_APP_PASSWORD": "pa", "DB_SYNC_USER": "s", "DB_SYNC_PASSWORD": "ps",
       "DB_VAULT_USER": "v", "DB_VAULT_PASSWORD": "pv", "APP_SECRET": "x-secret"}
SSN = "123-45-6789"
FORM = {"title": "Synthetic water sensor", "inventor_bio": "Prof.", "problem_statement": "Leaks.",
        "solution_brief": "Sensor.", "technical_description": "Piezo.", "rd_steps": "Test.",
        "competitive_advantage": "Cheap.", "target_markets": "Utilities.",
        "disclosure_declared": "pre_disclosure", "irb_status": "unknown", "mta_dua_needed": "no",
        "export_control_declared": "no"}


class FakeRepo:
    def __init__(self):
        self.users = {f"00000000-0000-4000-8000-{i + 1:012d}": User(
            user_id=f"00000000-0000-4000-8000-{i + 1:012d}", display_name=f"Synthetic {role}", role=role,
            college_code="ENGR", email=f"{role}@example.invalid") for i, role in enumerate(ROLES)}
        self.users["xss"] = User("xss", "<script>alert(1)</script>", "pi", "ENGR", "x@example.invalid")
        self.calls, self.decisions, self.created, self.workflow_error = [], [], [], None
        self.export_calls, self.ai_calls, self.workflow_detail = [], [], ""
        self.refresh_calls = []
        self.dashboard = {"matters_total": 7, "deliverables_total": 5, "contacts_cached": 3, "open_flags": 2,
                          "by_college": [{"college_code": "ENGR", "name": "Engineering (synthetic)", "matters": 4},
                                         {"college_code": "SCIE", "name": "Science (synthetic)", "matters": 3}]}
        self.refresh_result = SyncResult("ok", calls=2, matters_updated=1, contacts_cached=3, flags=2)
        self.sync_status = {"enabled": True, "budget": 25000, "calls_today": 4, "contacts_cached": 3,
            "last_run": {"trigger_type": "manual", "status": "ok", "reason": None, "started_at": "2026-12-06 12:00:00",
                         "calls_made": 2, "matters_updated": 1, "contacts_cached": 3, "flags_raised": 2},
            "flags": [{"sf_id": "003SYN0004", "object_type": "contact", "reason": "level1_data",
                       "first_seen_at": "2026-12-06 12:00:00"},
                      {"sf_id": "a01SYN0009", "object_type": "disclosure", "reason": "no_matching_matter",
                       "first_seen_at": "2026-12-06 12:00:00"}]}
        self.result = SubmissionResult(status=ACCEPTED, tracking_code="2099-ENGR-0001", matter_uuid="m")
        self.matters = [{"matter_uuid": MID, "tracking_code": "2099-ENGR-0042", "title": "Synthetic water sensor",
                         "lifecycle_state": "concept_submitted", "export_status": "unknown",
                         "card": {"stage": "Staff Review", "waiting_on": "Staff review (BD)",
                                  "last_action": "Last action: BD staff, 2 days ago", "attention": 2,
                                  "needs": ["IRB status: Not started", "1 awaiting your sign-off"]}}]
        self.queue = [{"deliverable_id": DID, "title": "Queue draft title", "team": "bd",
                       "review_status": "awaiting_lead", "returned_for_revision": 0, "idle_days": 3,
                       "matter_uuid": MID, "tracking_code": "2099-ENGR-0042"}]
        self.detail = {
            "matter": {"matter_uuid": MID, "tracking_code": "2099-ENGR-0042", "title": "Synthetic water sensor",
                       "lifecycle_state": "concept_submitted", "export_status": "unknown",
                       "disclosure_declared": "pre_disclosure", "wellspring_id": None,
                       "pi_user_id": uid("pi")},
            "deliverables": [{
                "deliverable_id": DID, "team": "bd", "kind": "commercial_summary", "title": "Draft summary title",
                "body": "Draft body text", "review_status": "awaiting_student", "returned_for_revision": 0,
                "last_actor_role": "bd_student", "idle_days": 2,
                "badge": "[AI-Generated Draft] [Unverified]", "blocked_reasons": ["not_approved", "export_unverified"],
                "decisions": [{"from_status": "awaiting_lead", "to_status": "awaiting_student",
                               "action_type": "deliverable_returned", "reviewer_role": "bd_lead",
                               "reviewer": "Synthetic bd_lead", "note": "Cite the source document."}]}],
            "submission": {"irb_status": "not_started", "mta_dua_needed": "no", "export_control_declared": "unknown",
                           "solution_brief": "A low-cost sensor that detects lead in tap water."},
            "created_idle_days": 4,
            "audit": [{"action_type": "deliverable_created", "actor": "Synthetic bd_student",
                       "field_changed": None, "old_value_masked": None, "new_value_masked": None}]}

    def list_users(self):
        return list(self.users.values())

    def get_user(self, user_id):
        return self.users.get(user_id)

    def submit(self, user, data):
        self.calls.append((user, dict(data)))
        return self.result

    # ---- review workflow ----
    def list_matters(self, user):
        return self.matters

    def get_matter_detail(self, user, matter_uuid):
        return self.detail if matter_uuid == self.detail["matter"]["matter_uuid"] else None

    def get_queue(self, user):
        return self.queue

    def apply_decision(self, user, deliverable_id, action, note=""):
        self.decisions.append((user.role, deliverable_id, action, note))
        if self.workflow_error:
            raise WorkflowError(self.workflow_error)

    def set_export_status(self, user, matter_uuid, status):
        self.export_calls.append((user.role, matter_uuid, status))
        if self.workflow_error:
            raise WorkflowError(self.workflow_error)

    def create_deliverable(self, user, matter_uuid, kind, title, body):
        self.created.append((user.role, matter_uuid, kind, title, body))
        if self.workflow_error:
            raise WorkflowError(self.workflow_error)
        return "new-deliverable"

    def get_dashboard(self, user):
        return self.dashboard

    def get_sync_status(self, user):
        return self.sync_status

    def refresh_sync(self, user):
        self.refresh_calls.append(user.role)
        return self.refresh_result

    def generate_ai_draft(self, user, matter_uuid, kind):
        self.ai_calls.append((user.role, matter_uuid, kind))
        if self.workflow_error:
            raise WorkflowError(self.workflow_error, detail=self.workflow_detail)
        return "ai-deliverable"


MID = "11111111-1111-4111-8111-111111111111"
DID = "22222222-2222-4222-8222-222222222222"


def uid(role):
    return f"00000000-0000-4000-8000-{ROLES.index(role) + 1:012d}"


@pytest.fixture
def repo():
    return FakeRepo()


@pytest.fixture
def make_client(repo):
    def _make(role=None):
        c = TestClient(create_app(Settings.from_env(ENV), db_check=lambda: True, repo=repo),
                       follow_redirects=False)
        if role:
            assert c.post("/login", data={"user_id": uid(role)}).status_code == 303
        return c
    return _make


# ---- sign-in --------------------------------------------------------------------------
def test_anonymous_users_are_redirected_to_login(make_client):
    c = make_client()
    for path in ("/", "/intake", "/matters", "/queue"):
        r = c.get(path)
        assert r.status_code == 303 and r.headers["location"] == "/login", path


def test_login_page_lists_users_and_says_it_is_a_stand_in(make_client):
    body = make_client().get("/login").text
    assert "stand-in" in body.lower() and "Synthetic pi" in body and "Synthetic ip_lawyer" in body


def test_display_names_are_html_escaped(make_client):
    body = make_client().get("/login").text
    assert "<script>alert(1)</script>" not in body and "&lt;script&gt;" in body


def test_login_sets_a_hardened_cookie_and_redirects_home(make_client):
    r = make_client().post("/login", data={"user_id": uid("pi")})
    cookie = r.headers["set-cookie"].lower()
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert "otd_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie


def test_unknown_user_cannot_sign_in(make_client):
    r = make_client().post("/login", data={"user_id": "nobody"})
    assert r.status_code == 401 and "set-cookie" not in r.headers


def test_missing_user_id_cannot_sign_in(make_client):
    r = make_client().post("/login", data={})
    assert r.status_code in (400, 401, 422) and "set-cookie" not in r.headers


def test_forged_or_garbage_cookie_is_treated_as_anonymous(make_client):
    c = make_client()
    c.cookies.set("otd_session", "garbage")
    assert c.get("/").status_code == 303
    c.cookies.set("otd_session", f"{uid('ip_lawyer')}.9999999999.deadbeef")
    assert c.get("/holds").status_code == 303


def test_session_for_a_user_who_no_longer_exists_is_rejected(make_client, repo):
    c = make_client("pi")
    del repo.users[uid("pi")]
    assert c.get("/").status_code == 303


def test_logout_ends_the_session(make_client):
    c = make_client("pi")
    assert c.post("/logout").status_code == 303
    c.cookies.clear()
    assert c.get("/").status_code == 303


# ---- role-based navigation and enforcement -----------------------------------------
@pytest.mark.parametrize("role", ROLES)
def test_menu_shows_exactly_the_tabs_for_the_role(make_client, role):
    body = make_client(role).get("/").text
    allowed = {path for _, path in nav_for(role)}
    for path in set(PATH_PERMISSIONS):
        assert (f'href="{path}"' in body) == (path in allowed), (role, path)


@pytest.mark.parametrize("role", ROLES)
def test_every_protected_page_is_enforced_on_the_server(make_client, role):
    c = make_client(role)
    for path, perm in PATH_PERMISSIONS.items():
        expected = 200 if can(role, perm) else 403
        assert c.get(path).status_code == expected, (role, path)


def test_unknown_paths_are_404_not_a_permission_leak(make_client):
    assert make_client("pi").get("/admin/secret").status_code == 404


def test_home_greets_the_user_by_name_and_role(make_client):
    body = make_client("ip_lawyer").get("/").text
    assert "Synthetic ip_lawyer" in body


# ---- intake pages --------------------------------------------------------------------
def test_intake_form_has_the_disclosure_warning_and_all_fields(make_client):
    body = make_client("pi").get("/intake").text
    assert "public disclosure" in body.lower()
    for name in FORM:
        assert f'name="{name}"' in body, name


def test_accepted_submission_shows_the_tracking_code(make_client, repo):
    r = make_client("pi").post("/intake", data=FORM)
    assert r.status_code == 201 and "2099-ENGR-0001" in r.text
    user, data = repo.calls[0]
    assert user.role == "pi" and data["title"] == FORM["title"]


def test_invalid_submission_returns_422_with_field_errors(make_client, repo):
    repo.result = SubmissionResult(status=INVALID, errors={"title": "required"})
    r = make_client("pi").post("/intake", data={**FORM, "title": ""})
    assert r.status_code == 422 and "required" in r.text


def test_blocked_submission_returns_422_and_never_echoes_content(make_client, repo):
    repo.result = SubmissionResult(status=BLOCKED, incident_id="inc-123", categories=("ssn",),
                                   fields=("technical_description",))
    r = make_client("pi").post("/intake", data={**FORM, "technical_description": f"SSN {SSN}",
                                                 "title": "Echo canary title"})
    assert r.status_code == 422
    assert "inc-123" in r.text and "technical_description" in r.text
    assert SSN not in r.text and "Echo canary title" not in r.text and "Piezo" not in r.text


def test_only_the_pi_can_post_an_intake(make_client, repo):
    assert make_client("bd_student").post("/intake", data=FORM).status_code == 403
    assert make_client().post("/intake", data=FORM).status_code == 303
    assert repo.calls == []


# ---- headers ---------------------------------------------------------------------------
def test_security_headers_are_present_on_every_response(make_client):
    c = make_client("pi")
    for path in ("/login", "/", "/intake", "/health"):
        h = c.get(path).headers
        assert h["x-content-type-options"] == "nosniff", path
        assert "no-store" in h["cache-control"], path
        assert "default-src 'self'" in h["content-security-policy"], path
        assert h["x-frame-options"] == "DENY", path


# ---- slice 6: matters, detail, queue, decisions ------------------------------------------
def detail_page(make_client, role):
    return make_client(role).get(f"/matters/{MID}")


def test_matter_list_links_to_each_matter(make_client):
    body = make_client("bd_student").get("/matters").text
    assert "2099-ENGR-0042" in body and f'href="/matters/{MID}"' in body


def test_matter_detail_shows_code_deliverable_badge_history_and_audit(make_client):
    r = detail_page(make_client, "bd_lead")
    assert r.status_code == 200
    for text in ("2099-ENGR-0042", "Draft summary title", "[AI-Generated Draft] [Unverified]",
                 "Cite the source document.", "deliverable_created", "Synthetic bd_lead"):
        assert text in r.text, text


def test_detail_shows_the_progress_bar_steps(make_client):
    body = detail_page(make_client, "bd_lead").text
    for label in ("AI Draft", "Staff Review", "Lead Review", "Commercialization Specialist", "IP Lawyer",
                  "PI", "Campaign Ready"):
        assert label in body, label
    assert "Research Commercialization" not in body


def test_detail_explains_why_dispatch_is_blocked(make_client):
    body = detail_page(make_client, "bd_lead").text
    assert "blocked" in body.lower() and "not verified" in body.lower() and "not fully approved" in body.lower()


def test_hidden_or_unknown_matter_is_a_404_not_a_403(make_client):
    assert make_client("bd_student").get("/matters/does-not-exist").status_code == 404


def test_detail_escapes_user_supplied_text(make_client, repo):
    repo.detail["deliverables"][0]["title"] = "<img src=x onerror=alert(1)>"
    repo.detail["deliverables"][0]["decisions"][0]["note"] = "<script>bad()</script>"
    body = detail_page(make_client, "bd_lead").text
    assert "<img src=x" not in body and "<script>bad()" not in body and "&lt;img" in body


def test_action_buttons_appear_only_for_the_role_that_may_act(make_client):
    form = f'action="/deliverables/{DID}/decision"'
    assert form in detail_page(make_client, "bd_student").text          # student tier, BD team
    assert form not in detail_page(make_client, "marketing_student").text  # other team
    assert form not in detail_page(make_client, "bd_lead").text         # wrong tier
    assert form not in detail_page(make_client, "pi").text              # wrong tier and not their step


def test_draft_form_appears_only_for_student_roles(make_client):
    form = f'action="/matters/{MID}/deliverables"'
    assert form in detail_page(make_client, "bd_student").text
    assert "manual mode" in detail_page(make_client, "bd_student").text.lower()
    assert form not in detail_page(make_client, "bd_lead").text
    assert form not in detail_page(make_client, "ip_lawyer").text


def test_queue_lists_waiting_deliverables_with_links(make_client):
    body = make_client("bd_lead").get("/queue").text
    assert "Queue draft title" in body and "2099-ENGR-0042" in body and f'href="/matters/{MID}"' in body


def test_approve_calls_the_workflow_and_redirects_to_the_matter(make_client, repo):
    r = make_client("bd_student").post(f"/deliverables/{DID}/decision",
                                       data={"action": "approve", "matter_uuid": MID})
    assert r.status_code == 303 and r.headers["location"] == f"/matters/{MID}"
    assert repo.decisions == [("bd_student", DID, "approve", "")]


def test_return_passes_the_note(make_client, repo):
    make_client("bd_lead").post(f"/deliverables/{DID}/decision",
                                data={"action": "return", "note": "Needs sources", "matter_uuid": MID})
    assert repo.decisions == [("bd_lead", DID, "return", "Needs sources")]


@pytest.mark.parametrize("code,status", [("forbidden", 403), ("not_owner", 403), ("not_found", 404),
                                         ("note_required", 422), ("note_too_long", 422), ("terminal", 409),
                                         ("invalid_action", 409), ("invalid_status", 409)])
def test_workflow_errors_map_to_http_statuses(make_client, repo, code, status):
    repo.workflow_error = code
    r = make_client("bd_lead").post(f"/deliverables/{DID}/decision", data={"action": "approve", "matter_uuid": MID})
    assert r.status_code == status


def test_unknown_action_is_rejected_before_reaching_the_workflow(make_client, repo):
    r = make_client("bd_lead").post(f"/deliverables/{DID}/decision", data={"action": "delete", "matter_uuid": MID})
    assert r.status_code == 422 and repo.decisions == []


def test_redirect_target_is_never_built_from_untrusted_text(make_client):
    r = make_client("bd_lead").post(f"/deliverables/{DID}/decision",
                                    data={"action": "approve", "matter_uuid": "../../evil"})
    assert r.status_code == 303 and r.headers["location"] == "/matters"


def test_decisions_require_sign_in_and_a_role_with_matter_access(make_client, repo):
    assert make_client().post(f"/deliverables/{DID}/decision", data={"action": "approve"}).status_code == 303
    assert make_client("it_support").post(f"/deliverables/{DID}/decision",
                                          data={"action": "approve"}).status_code == 403
    assert repo.decisions == []


def test_student_can_add_a_draft_deliverable(make_client, repo):
    r = make_client("marketing_student").post(
        f"/matters/{MID}/deliverables",
        data={"kind": "marketing_brief", "title": "Brief", "body": "Synthetic body"})
    assert r.status_code == 303 and r.headers["location"] == f"/matters/{MID}"
    assert repo.created == [("marketing_student", MID, "marketing_brief", "Brief", "Synthetic body")]


def test_only_students_can_post_drafts(make_client, repo):
    for role in ("bd_lead", "pi", "ip_lawyer"):
        r = make_client(role).post(f"/matters/{MID}/deliverables",
                                   data={"kind": "marketing_brief", "title": "t", "body": "b"})
        assert r.status_code == 403, role
    assert repo.created == []


def test_sensitive_draft_is_refused_without_echoing_it(make_client, repo):
    repo.workflow_error = "sensitive_content"
    r = make_client("bd_student").post(
        f"/matters/{MID}/deliverables",
        data={"kind": "commercial_summary", "title": "Canary title", "body": "SSN 123-45-6789"})
    assert r.status_code == 422 and "123-45-6789" not in r.text and "Canary title" not in r.text


# ---- UI pass: export status control, waiting-on line, useful home page ---------------------------
def test_export_control_form_appears_only_for_chris_and_dana(make_client):
    form = f'action="/matters/{MID}/export-status"'
    assert form in detail_page(make_client, "commercialization_specialist").text
    assert form in detail_page(make_client, "ip_lawyer").text
    for role in ("bd_lead", "bd_student", "pi", "leadership"):
        assert form not in detail_page(make_client, role).text, role


def test_setting_export_status_calls_the_workflow_and_redirects(make_client, repo):
    repo.export_calls = []
    r = make_client("ip_lawyer").post(f"/matters/{MID}/export-status", data={"export_status": "clear"})
    assert r.status_code == 303 and r.headers["location"] == f"/matters/{MID}"
    assert repo.export_calls == [("ip_lawyer", MID, "clear")]


def test_only_chris_and_dana_can_post_export_status(make_client, repo):
    repo.export_calls = []
    for role in ("bd_lead", "pi", "bd_student", "it_support"):
        r = make_client(role).post(f"/matters/{MID}/export-status", data={"export_status": "clear"})
        assert r.status_code == 403, role
    assert make_client().post(f"/matters/{MID}/export-status", data={"export_status": "clear"}).status_code == 303
    assert repo.export_calls == []


def test_invalid_export_status_is_rejected_before_the_workflow(make_client, repo):
    repo.export_calls = []
    r = make_client("ip_lawyer").post(f"/matters/{MID}/export-status", data={"export_status": "unknown"})
    assert r.status_code == 422 and repo.export_calls == []


def test_export_status_workflow_errors_map_to_http(make_client, repo):
    repo.export_calls, repo.workflow_error = [], "not_found"
    r = make_client("ip_lawyer").post(f"/matters/{MID}/export-status", data={"export_status": "clear"})
    assert r.status_code == 404


def test_detail_says_who_the_deliverable_is_waiting_on(make_client):
    assert "Waiting on: Staff review (BD)" in detail_page(make_client, "bd_lead").text


def test_returned_deliverables_are_visibly_flagged(make_client, repo):
    repo.detail["deliverables"][0]["badge"] = "[AI-Generated Draft] [Unverified] [Returned for Revision]"
    assert "[Returned for Revision]" in detail_page(make_client, "bd_lead").text


def test_home_shows_counts_for_the_role_and_no_shortcuts_table(make_client):
    body = make_client("bd_lead").get("/").text
    assert "Waiting for your review: 1" in body and "Matters you can see: 1" in body
    assert "Shortcuts" not in body


def test_home_for_pi_has_no_review_queue_count(make_client):
    body = make_client("pi").get("/").text
    assert "Waiting for your review" not in body and "Your matters: 1" in body


def test_home_for_it_support_shows_no_matter_counts(make_client):
    body = make_client("it_support").get("/").text
    assert "Matters you can see" not in body and "Waiting for your review" not in body


# ---- slice 7: status cards, matter progress, checklist, upload mock-up ------------------------
def test_matter_list_shows_a_status_card_per_matter(make_client):
    body = make_client("pi").get("/matters").text
    for text in ("Staff Review", "Waiting on: Staff review (BD)", "Last action: BD staff, 2 days ago",
                 "Needs attention: 2"):
        assert text in body, text


def test_matter_list_tolerates_rows_without_a_card(make_client, repo):
    del repo.matters[0]["card"]
    assert make_client("pi").get("/matters").status_code == 200


def test_matter_page_header_shows_last_action_with_a_role_label(make_client):
    left, _, _ = _columns(detail_page(make_client, "pi").text)
    assert '<th scope="row">Last action</th>' in left and "BD staff, 2 days ago" in left


def test_matter_page_has_a_matter_level_progress_bar(make_client):
    body = detail_page(make_client, "pi").text
    assert "<h2>Progress</h2>" in body
    for label in ("Concept Submitted", "AI Draft", "Staff Review", "Lead Review", "Commercialization Specialist",
                  "IP Lawyer", "PI", "Campaign Ready"):
        assert label in body, label


def test_matter_page_lists_required_items_with_their_status(make_client):
    body = detail_page(make_client, "pi").text
    assert "Required items" in body
    for item in ("Concept submitted", "IRB status", "MTA/DUA", "Export-control declaration", "Disclosure status",
                 "Export status", "Wellspring ID", "Deliverables approved", "Awaiting PI sign-off"):
        assert item in body, item
    assert "Not started" in body and "Not provided" in body and "Pending Wellspring API Sync" in body


def test_attention_items_are_marked_for_the_reader(make_client):
    body = detail_page(make_client, "pi").text
    assert 'class="state attention"' in body and 'class="state ok"' in body


def test_documents_section_is_a_labeled_mock_up_that_stores_nothing(make_client):
    body = detail_page(make_client, "bd_lead").text
    assert "Documents" in body and "Prototype mock-up" in body and "nothing is uploaded or stored" in body
    for slot in ("Invention disclosure form", "IRB approval letter", "MTA/DUA agreement", "Export-control form",
                 "Supporting data or Excel workbook"):
        assert slot in body, slot
    assert body.count("Not uploaded") >= 5
    assert "Drop file here or choose" in body and 'type="file"' in body
    assert "multipart/form-data" not in body  # no upload route exists; the file never leaves the browser


def test_upload_mock_script_is_served_from_our_own_origin(make_client):
    body = detail_page(make_client, "pi").text
    assert '<script src="/static/upload-mock.js"' in body
    r = make_client().get("/static/upload-mock.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert "innerHTML" not in r.text  # file names are written with textContent only


def test_documents_mock_is_visible_to_every_role_that_can_open_the_matter(make_client):
    for role in ("pi", "bd_student", "ip_lawyer", "leadership"):
        assert "Prototype mock-up" in detail_page(make_client, role).text, role


# ---- slice 8: PI "Needs from you", red intake warning, three-column matter page -----------------
def test_pi_home_has_a_brief_needs_from_you_list_linking_to_the_matter(make_client):
    body = make_client("pi").get("/").text
    assert "Needs from you" in body
    assert "2099-ENGR-0042" in body and "IRB status: Not started" in body and "1 awaiting your sign-off" in body
    assert f'href="/matters/{MID}"' in body


def test_pi_needs_list_is_capped_and_says_how_many_more(make_client, repo):
    repo.matters = [{**repo.matters[0], "matter_uuid": f"{i}" * 8 + "-1111-4111-8111-111111111111",
                     "tracking_code": f"2099-ENGR-00{i}0",
                     "card": {**repo.matters[0]["card"], "needs": ["a: x", "b: y", "c: z"]}} for i in (1, 2, 3)]
    body = make_client("pi").get("/").text
    assert body.count("2099-ENGR-00") == 5 and "+4 more" in body


def test_pi_with_nothing_outstanding_sees_a_short_all_clear(make_client, repo):
    repo.matters[0]["card"]["needs"] = []
    body = make_client("pi").get("/").text
    assert "Nothing needs your attention" in body and "IRB status" not in body


def test_needs_from_you_is_only_for_the_pi(make_client):
    for role in ("bd_lead", "ip_lawyer", "it_support", "leadership"):
        assert "Needs from you" not in make_client(role).get("/").text, role


def test_intake_sensitive_data_warning_is_red(make_client):
    body = make_client("pi").get("/intake").text
    assert 'class="banner err">Do not enter Social Security' in body
    assert 'class="banner warn"><strong>Warning:</strong>' in body  # the disclosure warning stays amber


def _columns(body):
    left, rest = body.split('class="matter-left"', 1)[1].split('class="matter-main"', 1)
    main, right = rest.split('class="matter-right"', 1)
    return left, main, right


def test_matter_page_has_left_main_and_right_columns_in_that_order(make_client):
    body = detail_page(make_client, "bd_lead").text
    assert body.index('class="matter-left"') < body.index('class="matter-main"') < body.index('class="matter-right"')


def test_left_column_has_only_the_matter_card_and_progress_bar(make_client):
    left, _, _ = _columns(detail_page(make_client, "bd_lead").text)
    assert "2099-ENGR-0042" in left and "<h2>Progress</h2>" in left
    for other in ("Audit trail", "Required items", "Documents", "Draft summary title", "Add a draft"):
        assert other not in left, other


def test_right_column_has_only_the_audit_trail(make_client):
    _, _, right = _columns(detail_page(make_client, "bd_lead").text)
    assert "Audit trail" in right and "deliverable_created" in right
    for other in ("Required items", "<h2>Progress</h2>", "Documents", "Draft summary title"):
        assert other not in right, other


def test_main_column_has_everything_else(make_client):
    _, main, _ = _columns(detail_page(make_client, "bd_student").text)
    for text in ("Required items", "Draft summary title", "Documents", "Add a draft deliverable"):
        assert text in main, text
    for other in ("Audit trail", "<h2>Progress</h2>"):
        assert other not in main, other


def test_three_column_layout_applies_to_every_role_that_opens_a_matter(make_client):
    for role in ("pi", "ip_lawyer", "leadership"):
        body = detail_page(make_client, role).text
        assert 'class="matter-left"' in body and 'class="matter-right"' in body, role


def test_matter_card_is_a_table_of_labeled_rows(make_client):
    left, _, _ = _columns(detail_page(make_client, "bd_lead").text)
    labels = ["Tracking code", "Title", "Description", "Waiting on", "Last action", "Disclosure", "Export status",
              "Wellspring ID"]
    assert '<th scope="row">Stage</th>' not in left
    positions = [left.index(f'<th scope="row">{label}</th>') for label in labels]
    assert positions == sorted(positions)
    for value in ("2099-ENGR-0042", "Synthetic water sensor", "A low-cost sensor that detects lead in tap water.",
                  "Staff review (BD)", "Pre-disclosure", "Unknown", "Pending Wellspring API Sync"):
        assert value in left, value
    assert "<h1>2099-ENGR-0042 · Synthetic water sensor</h1>" in left


def test_progress_is_a_vertical_list_with_one_row_per_step_and_a_state_word(make_client):
    left, _, _ = _columns(detail_page(make_client, "bd_lead").text)
    assert "Where this matter stands" not in left and "<h2>Progress</h2>" in left
    labels = ["Concept Submitted", "AI Draft", "Staff Review", "Lead Review", "Commercialization Specialist",
              "IP Lawyer", "PI", "Campaign Ready"]
    steps = left.split('<ol class="steps"', 1)[1]
    positions = [steps.index(f'<span class="label">{label}</span>') for label in labels]
    assert positions == sorted(positions)
    assert 'class="step done"' in steps and 'class="step current"' in steps and 'class="step pending"' in steps
    for word in ("Done", "Current", "Pending"):
        assert f'<span class="state-text">{word}</span>' in steps, word


def test_matter_card_description_is_shortened_and_escaped(make_client, repo):
    repo.detail["submission"]["solution_brief"] = "<b>x</b> " + "word " * 100
    left, _, _ = _columns(detail_page(make_client, "bd_lead").text)
    assert "&lt;b&gt;x&lt;/b&gt;" in left and "<b>x</b>" not in left
    assert "word " * 60 not in left


def test_matter_card_description_falls_back_when_there_is_no_submission(make_client, repo):
    repo.detail["submission"] = None
    left, _, _ = _columns(detail_page(make_client, "bd_lead").text)
    assert "No description provided" in left


# ---- slice 9: AI drafting ---------------------------------------------------------------------
def test_ai_draft_button_appears_only_for_student_roles(make_client):
    action = f'action="/matters/{MID}/ai-draft"'
    assert action in detail_page(make_client, "bd_student").text
    assert "Generate AI draft" in detail_page(make_client, "marketing_student").text
    for role in ("bd_lead", "pi", "ip_lawyer"):
        assert action not in detail_page(make_client, role).text, role


def test_student_can_request_an_ai_draft(make_client, repo):
    r = make_client("bd_student").post(f"/matters/{MID}/ai-draft", data={"kind": "keyword_list"})
    assert r.status_code == 303 and r.headers["location"] == f"/matters/{MID}"
    assert repo.ai_calls == [("bd_student", MID, "keyword_list")]


def test_only_students_can_request_ai_drafts(make_client, repo):
    for role in ("bd_lead", "pi", "ip_lawyer", "leadership"):
        assert make_client(role).post(f"/matters/{MID}/ai-draft", data={"kind": "keyword_list"}).status_code == 403
    assert repo.ai_calls == []


def test_ai_draft_rejects_unknown_kinds_and_bad_ids(make_client, repo):
    client = make_client("bd_student")
    assert client.post(f"/matters/{MID}/ai-draft", data={"kind": "poem"}).status_code == 422
    assert client.post("/matters/not-a-uuid/ai-draft", data={"kind": "keyword_list"}).status_code == 404
    assert repo.ai_calls == []


def test_manual_mode_tells_the_student_to_write_the_draft_by_hand(make_client, repo):
    repo.workflow_error = "ai_manual"
    r = make_client("bd_student").post(f"/matters/{MID}/ai-draft", data={"kind": "commercial_summary"})
    assert r.status_code == 409 and "by hand" in r.text.lower()


def test_manual_fallback_page_shows_the_safe_reason(make_client, repo):
    repo.workflow_error, repo.workflow_detail = "ai_manual", "provider returned HTTP 401"
    r = make_client("bd_student").post(f"/matters/{MID}/ai-draft", data={"kind": "commercial_summary"})
    assert r.status_code == 409 and "provider returned HTTP 401" in r.text


def test_the_reason_is_escaped_and_other_errors_have_no_detail_suffix(make_client, repo):
    repo.workflow_error, repo.workflow_detail = "ai_manual", "<script>x()</script>"
    body = make_client("bd_student").post(f"/matters/{MID}/ai-draft", data={"kind": "keyword_list"}).text
    assert "<script>x()" not in body and "&lt;script&gt;" in body
    repo.workflow_error, repo.workflow_detail = "forbidden", "should not appear"
    body = make_client("bd_student").post(f"/matters/{MID}/ai-draft", data={"kind": "keyword_list"}).text
    assert "should not appear" not in body


# ---- slice 11c: Salesforce sync page ----------------------------------------------------------
def test_sync_page_shows_last_run_budget_and_flags_by_salesforce_id(make_client):
    body = make_client("salesforce_specialist").get("/sync").text
    for text in ("Last run", "manual", "4 of 25000", "Contacts cached", "003SYN0004", "a01SYN0009",
                 "discarded", "No matter here has that tracking code"):
        assert text in body, text
    assert "Pending Wellspring API Sync" not in body


def test_sync_page_has_a_refresh_button_with_a_cooldown_note(make_client):
    body = make_client("salesforce_specialist").get("/sync").text
    assert 'action="/sync/refresh"' in body and "Refresh now" in body and "2 minutes" in body


def test_sync_page_handles_no_runs_no_flags_and_no_credential(make_client, repo):
    repo.sync_status.update(last_run=None, flags=[], enabled=False)
    body = make_client("salesforce_specialist").get("/sync").text
    assert "No sync has run yet" in body and "No open flags" in body and "not configured" in body.lower()
    assert 'action="/sync/refresh"' not in body


def test_sync_page_escapes_unexpected_values(make_client, repo):
    repo.sync_status["flags"][0].update(sf_id="<script>x()</script>", reason="<b>new</b>")
    body = make_client("salesforce_specialist").get("/sync").text
    assert "<script>x()" not in body and "<b>new</b>" not in body


def test_sync_page_is_closed_to_other_roles(make_client):
    for role in ("pi", "bd_student", "bd_lead", "it_support", "leadership", "mentor"):
        assert make_client(role).get("/sync").status_code == 403, role


def test_refresh_runs_the_sync_as_the_specialist_and_redirects_with_a_result(make_client, repo):
    r = make_client("salesforce_specialist").post("/sync/refresh")
    assert r.status_code == 303 and r.headers["location"] == "/sync?r=ok"
    assert repo.refresh_calls == ["salesforce_specialist"]


def test_refresh_reports_the_cooldown_wait_and_other_refusals(make_client, repo):
    repo.refresh_result = SyncResult("refused", "cooldown", retry_after=30)
    r = make_client("salesforce_specialist").post("/sync/refresh")
    assert r.headers["location"] == "/sync?r=cooldown&wait=30"
    repo.refresh_result = SyncResult("failed", "unreachable")
    assert make_client("salesforce_specialist").post("/sync/refresh").headers["location"] == "/sync?r=unreachable"


def test_only_the_specialist_may_refresh(make_client, repo):
    for role in ("pi", "bd_lead", "commercialization_specialist", "it_support"):
        assert make_client(role).post("/sync/refresh").status_code == 403, role
    assert repo.refresh_calls == []


def test_sync_page_shows_the_result_message_and_ignores_junk(make_client):
    client = make_client("salesforce_specialist")
    assert "Wait 30 seconds" in client.get("/sync?r=cooldown&wait=30").text
    assert "Sync finished" in client.get("/sync?r=ok").text
    body = client.get("/sync?r=<script>x()</script>&wait=abc").text
    assert "<script>x()" not in body and "Sync finished" not in body
    assert "Wait" not in client.get("/sync?r=cooldown&wait=abc").text.split("Last run")[0]


# ---- slice 12: leadership dashboard and AI pipelines ------------------------------------------
def test_dashboard_shows_four_labeled_mock_charts_a_table_and_live_counts(make_client):
    body = make_client("leadership").get("/dashboard").text
    assert "Mock-up: synthetic sample data" in body and body.count('<svg class="chart"') == 4
    assert body.count('role="img"') == 4 and "Idle time vs deliverables" not in body
    for text in ("Opportunities by faculty", "Activity by account", "Activity report by faculty",
                 "Gross revenue vs cumulative patent legal costs", "Commercialization output vs innovation input",
                 "Live from this database", "ENGR", "Engineering (synthetic)",
                 "Contacts cached", "Open sync flags", "Matters in the database"):
        assert text in body, text


def test_dashboard_escapes_live_values(make_client, repo):
    repo.dashboard["by_college"][0]["name"] = "<script>x()</script>"
    body = make_client("leadership").get("/dashboard").text
    assert "<script>x()" not in body and "&lt;script&gt;" in body


def test_dashboard_is_open_to_leadership_the_ip_lawyer_and_the_commercialization_specialist(make_client):
    for role in ("leadership", "ip_lawyer", "commercialization_specialist"):
        assert make_client(role).get("/dashboard").status_code == 200, role


def test_dashboard_is_closed_to_every_other_role(make_client):
    for role in ("pi", "bd_student", "bd_lead", "marketing_student", "marketing_lead", "salesforce_specialist",
                 "it_support", "mentor"):
        assert make_client(role).get("/dashboard").status_code == 403, role


def test_pipelines_page_lists_every_pipeline_with_honest_status(make_client):
    for role in ("leadership", "it_support", "commercialization_specialist"):
        body = make_client(role).get("/pipelines").text
        for text in ("Pipeline 1", "Document Intelligence", "Pipeline 2", "Knowledge Intelligence", "Pipeline 3",
                     "Data Intelligence", "Pipeline 4", "Decision Intelligence", "Pipeline 6",
                     "Case &amp; Workflow Intelligence", "Partial", "Designed", "Mock-up",
                     "Built in this prototype", "Not built"):
            assert text in body, (role, text)
        assert "AI pipelines" in body


def test_pipelines_page_is_closed_to_other_roles(make_client):
    for role in ("pi", "bd_student", "bd_lead", "salesforce_specialist", "ip_lawyer", "mentor"):
        assert make_client(role).get("/pipelines").status_code == 403, role
