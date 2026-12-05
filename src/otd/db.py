"""Thin MySQL helper. PyMySQL is imported lazily so pure-domain tests need no driver."""
from __future__ import annotations

from otd.config import Settings


def connect(settings: Settings, role: str = "app"):
    import pymysql  # lazy import

    params = settings.db_params(role)
    return pymysql.connect(
        host=params["host"], port=params["port"], user=params["user"],
        password=params["password"], database=params["database"],
        connect_timeout=3, autocommit=False, charset="utf8mb4",
    )


def check_database(settings: Settings, role: str = "app") -> bool:
    """True if `SELECT 1` succeeds. Never raises, so /health can report 'down'."""
    try:
        conn = connect(settings, role)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                return cur.fetchone() == (1,)
        finally:
            conn.close()
    except Exception:
        return False
