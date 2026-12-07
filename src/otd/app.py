"""FastAPI application factory: demo sign-in, role-based pages, concept intake."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Optional

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.concurrency import run_in_threadpool

from otd.ai import KINDS as AI_KINDS
from otd.config import Settings
from otd.dashboard import sample_dashboard
from otd.pipelines import PIPELINES, STATUSES
from otd.db import check_database
from otd.intake import ACCEPTED, BLOCKED
from otd.rbac import PATH_PERMISSIONS, can, nav_for
from otd.review import WorkflowError, available_actions, progress, waiting_on
from otd.repo import MySqlRepo
from otd.session import sign, verify
from otd.sync import reason_text
from otd.status import checklist, matter_progress, summarize

COOKIE = "otd_session"
SESSION_SECONDS = 8 * 3600
MAX_BODY_BYTES = 1_000_000
SECTION_NOTES = {
    "/holds": ("Export holds", "Export-control holds are built in a later slice."),
    "/triage": ("Blind triage", "The triage ticket list is built in a later slice."),
}
MAX_NEEDS = 5
REASON_CODES = ("budget_exhausted", "already_running", "not_configured", "unauthorized", "http_error", "unreachable",
                "bad_reply", "too_many_pages", "db_error")
UUID_RE = re.compile(r"[0-9a-fA-F-]{36}")
ACTIONS = ("approve", "return", "resubmit")
ERROR_STATUS = {"forbidden": 403, "not_owner": 403, "not_found": 404, "note_required": 422, "note_too_long": 422,
                "invalid": 422, "sensitive_content": 422, "terminal": 409, "invalid_action": 409,
                "invalid_status": 409, "ai_manual": 409}
ERROR_TEXT = {
    "forbidden": "Your role may not take this action here.",
    "not_owner": "Only the PI who owns this matter may sign this step.",
    "not_found": "That item was not found.",
    "note_required": "A note is required when returning a deliverable for revision.",
    "note_too_long": "That note is too long.",
    "invalid": "Some fields are missing or invalid.",
    "sensitive_content": "Sensitive data was detected, so nothing was saved. Remove it and try again.",
    "terminal": "This deliverable is already fully approved.",
    "invalid_action": "That action is not available at this step.",
    "invalid_status": "That action is not available at this step.",
    "ai_manual": "AI drafting is not available for this request, so write the draft by hand below.",
}
REASON_TEXT = {
    "not_approved": "Not fully approved by all review tiers",
    "export_unverified": "Export-control status is not verified clear",
    "disclosure_conflict": "Disclosure status conflict: no verified filing or Wellspring ID",
}
DOC_SLOTS = ("Invention disclosure form", "IRB approval letter", "MTA/DUA agreement", "Export-control form",
             "Supporting data or Excel workbook")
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
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")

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
        if early:
            return early
        cards, visible = [], []
        if can(user.role, "queue.view"):
            waiting = await run_in_threadpool(repo.get_queue, user)
            cards.append(f"Waiting for your review: {len(waiting)}")
        if can(user.role, "matters.view_own") or can(user.role, "matters.view_all"):
            visible = await run_in_threadpool(repo.list_matters, user)
            label = "Your matters" if can(user.role, "matters.view_own") else "Matters you can see"
            cards.append(f"{label}: {len(visible)}")
        needs, needs_more = [], 0
        if user.role == "pi":
            lines = [(m["tracking_code"], m["matter_uuid"], need)
                     for m in visible for need in (m.get("card") or {}).get("needs", [])]
            needs, needs_more = lines[:MAX_NEEDS], max(0, len(lines) - MAX_NEEDS)
        return page(user, "home.html", path="/", cards=cards, show_needs=user.role == "pi", needs=needs,
                    needs_more=needs_more)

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

    def error_page(user, code, path="", detail=""):
        status = ERROR_STATUS.get(code, 400)
        message = ERROR_TEXT.get(code, "The request could not be completed.")
        if code == "ai_manual" and detail:  # a short safe phrase from the adapter, never text or keys
            message = f"AI drafting is not available ({detail}), so write the draft by hand below."
        return page(user, "error.html", status, path, message=message)

    @app.get("/matters")
    async def matters(request: Request):
        user, early = await authorize(request, PATH_PERMISSIONS["/matters"])
        if early:
            return early
        rows = await run_in_threadpool(repo.list_matters, user)
        return page(user, "matters.html", path="/matters", rows=rows)

    @app.get("/matters/{matter_uuid}")
    async def matter(request: Request, matter_uuid: str):
        user, early = await authorize(request, "matters.view")
        if early:
            return early
        detail = await run_in_threadpool(repo.get_matter_detail, user, matter_uuid) \
            if UUID_RE.fullmatch(matter_uuid) else None
        if detail is None:
            return error_page(user, "not_found", "/matters")
        info = detail["matter"]
        for item in detail["deliverables"]:
            item["actions"] = available_actions(
                item["review_status"], role=user.role, user_id=user.user_id, matter_pi_id=info["pi_user_id"],
                matter_export_status=info["export_status"], team=item["team"])
            item["progress"] = progress(item["review_status"])
            item["reasons"] = [REASON_TEXT.get(r, r) for r in item["blocked_reasons"]]
            item["waiting_on"] = waiting_on(item["review_status"], item["team"])
        deliverables = detail["deliverables"]
        return page(user, "matter.html", path="/matters", detail=detail, info=info,
                    summary=summarize(deliverables, detail.get("created_idle_days", 0)),
                    matter_steps=matter_progress(deliverables),
                    required_items=checklist(info, detail.get("submission"), deliverables),
                    doc_slots=DOC_SLOTS,
                    can_draft=can(user.role, "deliverable.create"),
                    can_set_export=can(user.role, "export.set"))

    @app.post("/matters/{matter_uuid}/export-status")
    async def export_status(request: Request, matter_uuid: str):
        user, early = await authorize(request, "export.set")
        if early:
            return early
        if not UUID_RE.fullmatch(matter_uuid):
            return error_page(user, "not_found", "/matters")
        form = await request.form()
        status = form.get("export_status")
        if status not in ("clear", "restricted"):
            return error_page(user, "invalid", "/matters")
        try:
            await run_in_threadpool(repo.set_export_status, user, matter_uuid, status)
        except WorkflowError as exc:
            return error_page(user, exc.code, "/matters")
        return RedirectResponse(f"/matters/{matter_uuid}", status_code=303)

    @app.post("/matters/{matter_uuid}/deliverables")
    async def add_deliverable(request: Request, matter_uuid: str):
        user, early = await authorize(request, "deliverable.create")
        if early:
            return early
        if not UUID_RE.fullmatch(matter_uuid):
            return error_page(user, "not_found", "/matters")
        form = await request.form()
        values = {k: v for k, v in form.items() if isinstance(v, str)}
        try:
            await run_in_threadpool(repo.create_deliverable, user, matter_uuid, values.get("kind", ""),
                                    values.get("title", ""), values.get("body", ""))
        except WorkflowError as exc:  # never echo the submitted text
            return error_page(user, exc.code, "/matters")
        return RedirectResponse(f"/matters/{matter_uuid}", status_code=303)

    @app.post("/matters/{matter_uuid}/ai-draft")
    async def ai_draft(request: Request, matter_uuid: str):
        user, early = await authorize(request, "deliverable.create")
        if early:
            return early
        if not UUID_RE.fullmatch(matter_uuid):
            return error_page(user, "not_found", "/matters")
        form = await request.form()
        kind = form.get("kind")
        if kind not in AI_KINDS:
            return error_page(user, "invalid", f"/matters/{matter_uuid}")
        try:
            await run_in_threadpool(repo.generate_ai_draft, user, matter_uuid, kind)
        except WorkflowError as exc:
            return error_page(user, exc.code, f"/matters/{matter_uuid}", exc.detail)
        return RedirectResponse(f"/matters/{matter_uuid}", status_code=303)

    @app.post("/deliverables/{deliverable_id}/decision")
    async def decision(request: Request, deliverable_id: str):
        user, early = await authorize(request, "matters.view")
        if early:
            return early
        form = await request.form()
        values = {k: v for k, v in form.items() if isinstance(v, str)}
        action = values.get("action", "")
        if action not in ACTIONS:
            return error_page(user, "invalid")
        try:
            await run_in_threadpool(repo.apply_decision, user, deliverable_id, action, values.get("note", ""))
        except WorkflowError as exc:
            return error_page(user, exc.code, "/matters")
        target = values.get("matter_uuid", "")
        return RedirectResponse(f"/matters/{target}" if UUID_RE.fullmatch(target) else "/matters", status_code=303)

    @app.get("/queue")
    async def queue(request: Request):
        user, early = await authorize(request, PATH_PERMISSIONS["/queue"])
        if early:
            return early
        rows = await run_in_threadpool(repo.get_queue, user)
        return page(user, "queue.html", path="/queue", rows=rows)

    @app.get("/dashboard")
    async def dashboard(request: Request):
        user, early = await authorize(request, PATH_PERMISSIONS["/dashboard"])
        if early:
            return early
        live = await run_in_threadpool(repo.get_dashboard, user)
        return page(user, "dashboard.html", path="/dashboard", live=live, **sample_dashboard())

    @app.get("/pipelines")
    async def pipelines(request: Request):
        user, early = await authorize(request, PATH_PERMISSIONS["/pipelines"])
        return early or page(user, "pipelines.html", path="/pipelines", pipelines=PIPELINES, statuses=STATUSES)

    SYNC_RESULTS = {"ok": "Sync finished. The numbers below are up to date."}

    @app.get("/sync")
    async def sync_page(request: Request):
        user, early = await authorize(request, PATH_PERMISSIONS["/sync"])
        if early:
            return early
        status = await run_in_threadpool(repo.get_sync_status, user)
        code = request.query_params.get("r", "")
        wait = request.query_params.get("wait", "")
        message = ""
        if code == "cooldown" and wait.isdigit():
            message = f"Wait {int(wait)} seconds before refreshing again."
        elif code in SYNC_RESULTS:
            message = SYNC_RESULTS[code]
        elif code and code in REASON_CODES:
            message = reason_text(code)
        flags = [dict(f, reason_text=reason_text(f["reason"])) for f in status["flags"]]
        return page(user, "sync.html", path="/sync", sync=status, flags=flags, message=message,
                    last_reason=reason_text((status["last_run"] or {}).get("reason")),
                    can_refresh=can(user.role, "sync.refresh") and status["enabled"])

    @app.post("/sync/refresh")
    async def sync_refresh(request: Request):
        user, early = await authorize(request, "sync.refresh")
        if early:
            return early
        result = await run_in_threadpool(repo.refresh_sync, user)
        if result.status == "ok":
            return RedirectResponse("/sync?r=ok", status_code=303)
        url = f"/sync?r={result.reason}"
        if result.reason == "cooldown":
            url += f"&wait={int(result.retry_after)}"
        return RedirectResponse(url, status_code=303)

    def _section(path: str):
        heading, note = SECTION_NOTES[path]

        async def view(request: Request):
            user, early = await authorize(request, PATH_PERMISSIONS[path])
            return early or page(user, "section.html", path=path, heading=heading, note=note)
        return view

    for section_path in SECTION_NOTES:
        app.add_api_route(section_path, _section(section_path), methods=["GET"])

    return app
