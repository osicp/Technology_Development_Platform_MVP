"""Fixtures for integration tests. Require: docker compose up -d, a configured .env exported
(including MYSQL_ROOT_PASSWORD), and `pip install -r requirements-dev.txt`."""
import os
from pathlib import Path

import pytest

pymysql = pytest.importorskip("pymysql")

from otd.config import ConfigError, Settings  # noqa: E402
from otd.db import connect, diagnose_database  # noqa: E402
from otd.migrate import apply_pending, migration_values  # noqa: E402

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"


@pytest.fixture(scope="session")
def settings():
    try:
        s = Settings.from_env(os.environ)
        s.db_params("admin")
    except ConfigError as exc:
        pytest.skip(f"Environment not configured for integration tests: {exc}")
    if not diagnose_database(s, "admin").ok:
        pytest.skip("MySQL is not reachable with the admin role (docker compose up -d)")
    return s


@pytest.fixture(scope="session")
def migrated(settings):
    conn = connect(settings, "admin")
    try:
        apply_pending(conn, MIGRATIONS, migration_values(settings))
    finally:
        conn.close()
    return True


@pytest.fixture()
def conn_factory(settings, migrated):
    opened = []

    def make(role):
        c = connect(settings, role)
        c.autocommit(True)
        opened.append(c)
        return c

    yield make
    for c in opened:
        c.close()


def errno_of(exc):
    return exc.value.args[0] if exc.value.args and isinstance(exc.value.args[0], int) else None
