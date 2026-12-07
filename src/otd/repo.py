"""Repository the web layer talks to. The MySQL implementation uses the least-privilege app role."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from otd.dashboard import live_counts
from otd.db import connect
from otd.intake import ConceptUser, SubmissionResult, process_submission
from otd.tracking import OTHER
from otd.sync import refresh, sync_status
from otd.workflow import (apply_decision, create_deliverable, generate_ai_deliverable, matter_detail, matters_for,
                          queue_for, set_export_status)


@dataclass(frozen=True)
class User:
    user_id: str
    display_name: str
    role: str
    college_code: Optional[str]
    email: str


def _row_to_user(row) -> User:
    user_id, display_name, role, college_code = row
    return User(user_id=user_id, display_name=display_name, role=role, college_code=college_code,
                email=f"{role}@demo.invalid")  # synthetic address; real SSO supplies the real one


class MySqlRepo:
    def __init__(self, settings):
        self._settings = settings

    def _open(self):
        return connect(self._settings, "app")

    def list_users(self) -> list:
        conn = self._open()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT user_id, display_name, role, college_code FROM app_user "
                            "WHERE active = 1 ORDER BY role, display_name")
                return [_row_to_user(r) for r in cur.fetchall()]
        finally:
            conn.close()

    def get_user(self, user_id: str) -> Optional[User]:
        conn = self._open()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT user_id, display_name, role, college_code FROM app_user "
                            "WHERE user_id = %s AND active = 1", (user_id,))
                row = cur.fetchone()
                return _row_to_user(row) if row else None
        finally:
            conn.close()

    def submit(self, user: User, data) -> SubmissionResult:
        conn = self._open()
        try:
            return process_submission(conn, ConceptUser(user.user_id, user.college_code or OTHER, user.email), data)
        finally:
            conn.close()

    # ---- review workflow (one short-lived connection per call) ----
    def _run(self, fn, *args):
        conn = self._open()
        try:
            return fn(conn, *args)
        finally:
            conn.close()

    def list_matters(self, user):
        return self._run(matters_for, user)

    def get_matter_detail(self, user, matter_uuid):
        return self._run(matter_detail, user, matter_uuid)

    def get_queue(self, user):
        return self._run(queue_for, user)

    def apply_decision(self, user, deliverable_id, action, note=""):
        return self._run(apply_decision, user, deliverable_id, action, note)

    def create_deliverable(self, user, matter_uuid, kind, title, body):
        return self._run(create_deliverable, user, matter_uuid, kind, title, body)

    def get_dashboard(self, user):
        return self._run(live_counts)

    def get_sync_status(self, user):
        return self._run(sync_status, self._settings)

    def refresh_sync(self, user):
        return refresh(self._settings, "manual", actor_user_id=user.user_id)

    def generate_ai_draft(self, user, matter_uuid, kind):
        return self._run(generate_ai_deliverable, user, matter_uuid, kind, self._settings)

    def set_export_status(self, user, matter_uuid, status):
        return self._run(set_export_status, user, matter_uuid, status)
