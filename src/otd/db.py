"""Thin MySQL helper. PyMySQL is imported lazily so pure-domain tests need no driver.

Failures are reduced to a short reason code. Raw driver messages are never logged
or returned, because they can echo usernames, hosts or passwords.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

from otd.config import Settings

log = logging.getLogger("otd.db")

_ERRNO_REASONS = {
    1045: "access_denied",         # unknown user or wrong password
    1044: "no_database_privilege",  # user exists but may not use this database
    1049: "unknown_database",
    2002: "unreachable",
    2003: "unreachable",
    2006: "unreachable",
    2013: "unreachable",
}


@dataclass(frozen=True)
class DbStatus:
    ok: bool
    reason: str  # "ok" or a short code; never a raw driver message


def connect(settings: Settings, role: str = "app"):
    import pymysql  # lazy import

    params = settings.db_params(role)
    return pymysql.connect(
        host=params["host"], port=params["port"], user=params["user"],
        password=params["password"], database=params["database"],
        connect_timeout=3, autocommit=False, charset="utf8mb4",
    )


def classify_error(exc: BaseException) -> str:
    """Map an exception to a safe reason code."""
    if isinstance(exc, ImportError):
        return "driver_missing"
    if isinstance(exc, OSError):  # includes TimeoutError and ConnectionError
        return "unreachable"
    code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
    return _ERRNO_REASONS.get(code, "error")


def diagnose_database(
    settings: Settings, role: str = "app", connect: Callable = connect
) -> DbStatus:
    """Run `SELECT 1` as the given role. Never raises; returns a status with a reason code."""
    try:
        conn = connect(settings, role)
    except Exception as exc:
        return DbStatus(ok=False, reason=classify_error(exc))
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            ok = cur.fetchone() == (1,)
        return DbStatus(ok=ok, reason="ok" if ok else "error")
    except Exception as exc:
        return DbStatus(ok=False, reason=classify_error(exc))
    finally:
        conn.close()


def check_database(
    settings: Settings, role: str = "app", connect: Callable = connect
) -> bool:
    """True if the database is usable. Logs the reason code on failure."""
    status = diagnose_database(settings, role, connect)
    if not status.ok:
        log.warning("database check failed role=%s reason=%s", role, status.reason)
    return status.ok
