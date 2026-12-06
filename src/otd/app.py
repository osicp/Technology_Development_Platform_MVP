"""FastAPI application factory: demo sign-in, role-based pages, concept intake."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.concurrency import run_in_threadpool

from otd.config import Settings
from otd.db import check_database
from otd.intake import ACCEPTED, BLOCKED
from otd.rbac import PATH_PERMISSIONS, can, nav_for
from otd.repo import MySqlRepo
from otd.session import sign, verify

COOKIE = "otd_session"
SESSION_SECONDS = 8 * 3600
MAX_BODY_BYTES = 1_000_000
SECTION_NOTES = {
    "/matters": ("Matters", "The matter list is built in a later slice."),
    "/queue": ("Review queue", "The review queue is built in a later slice."),
    "/holds": ("Export holds", "Export-control holds are built in a later slice."),
    "/triage": ("Blind triage", "The triage ticket list is built in a later slice."),
    "/dashboard": ("Dashboard", "The status dashboard is built in a later slice."),
    "/sync": ("Salesforce sync", "The read-only Salesforce sync is built in a later slice."),
}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "form-action 'self'; frame-ancestors 'none'",
}
_env = Environment(loader=FileSystemLoader(str(Path(__file__).parent / "templates")),
                   autoescape=select_autoescape(["html"]))


def _render(name: str, status: int = 200, **context) -> HTMLResponse:
    return HTMLResponse(_env.get_template(name).render(**context), status_code=status)


def create_app(settings: Settings, db_check: Optional[Callable[[], bool]] = None, repo=None) -> FastAPI:
    app = FastAPI(title="OTD Work Management Platform (prototype)")
    app.state.settings = settings
    check = db_check or (lambda: check_database(settings, role="app"))
    repo = repo or MySqlRepo(settings)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            response.headers[key] = value
        return response

    async def current_user(request: Request):
        user_id = verify(settings.app_secret, request.cookies.get(COOKIE), SESSION_SECONDS)
        if not user_id:
            return None
        return await run_in_threadpool(repo.get_user, user_id)

    def page(user, name, status=200, path="", **context):
        return _render(name, status, user=user, nav=nav_for(user.role), current_path=path, **context)

    async def authorize(request: Request, permission: Optional[str]):
        """Returns (user, early_response). The early response is a login redirect or a 403 page."""
        user = await current_user(request)
        if user is None:
            return None, RedirectResponse("/login", status_code=303)
        if permission and not can(user.role, permission):
            return user, page(user, "forbidden.html", 403, request.url.path)
        return user, None

    @app.get("/health")
    def health():
        if bool(check()):
            return {"status": "ok", "database": "up"}
        return JSONResponse(status_code=503, content={"status": "degraded", "database": "down"})

    @app.get("/login")
    async def login_page():
        users = await run_in_threadpool(repo.list_users)
        return _render("login.html", users=users, user=None)

    @app.post("/login")
    async def login(user_id: str = Form(...)):
        user = await run_in_threadpool(repo.get_user, user_id)
        if user is None:
            users = await run_in_threadpool(repo.list_users)
            return _render("login.html", 401, users=users, user=None, error="Unknown user.")
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(COOKIE, sign(settings.app_secret, user.user_id), max_age=SESSION_SECONDS,
                            httponly=True, samesite="lax", path="/")
        return response

    @app.post("/logout")
    async def logout():
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(COOKIE, path="/")
        return response

    @app.get("/")
    async def home(request: Request):
        user, early = await authorize(request, None)
        return early or page(user, "home.html", path="/")

    @app.get("/intake")
    async def intake_form(request: Request):
        user, early = await authorize(request, PATH_PERMISSIONS["/intake"])
        return early or page(user, "intake.html", path="/intake", errors={}, blocked=None)

    @app.post("/intake")
    async def intake_submit(request: Request):
        user, early = await authorize(request, PATH_PERMISSIONS["/intake"])
        if early:
            return early
        if int(request.headers.get("content-length") or 0) > MAX_BODY_BYTES:
            return page(user, "intake.html", 413, "/intake", errors={"title": "submission too large"}, blocked=None)
        form = await request.form()
        data = {k: v for k, v in form.items() if isinstance(v, str)}
        result = await run_in_threadpool(repo.submit, user, data)
        if result.status == ACCEPTED:
            return page(user, "accepted.html", 201, "/intake", tracking_code=result.tracking_code)
        if result.status == BLOCKED:  # never echo any submitted value
            return page(user, "intake.html", 422, "/intake", errors={}, blocked=result)
        return page(user, "intake.html", 422, "/intake", errors=dict(result.errors), blocked=None)

    def _section(path: str):
        heading, note = SECTION_NOTES[path]

        async def view(request: Request):
            user, early = await authorize(request, PATH_PERMISSIONS[path])
            return early or page(user, "section.html", path=path, heading=heading, note=note)
        return view

    for section_path in SECTION_NOTES:
        app.add_api_route(section_path, _section(section_path), methods=["GET"])

    return app
