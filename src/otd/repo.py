"""Repository the web layer talks to. The MySQL implementation uses the least-privilege app role."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from otd.db import connect
from otd.intake import ConceptUser, SubmissionResult, process_submission
from otd.tracking import OTHER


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
