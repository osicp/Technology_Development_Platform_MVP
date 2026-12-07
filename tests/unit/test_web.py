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
        self.calls = []
        self.result = SubmissionResult(status=ACCEPTED, tracking_code="2099-ENGR-0001", matter_uuid="m")

    def list_users(self):
        return list(self.users.values())

    def get_user(self, user_id):
        return self.users.get(user_id)

    def submit(self, user, data):
        self.calls.append((user, dict(data)))
        return self.result


def uid(role):
    return next(u.user_id for u in FakeRepo().users.values() if u.role == role)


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
