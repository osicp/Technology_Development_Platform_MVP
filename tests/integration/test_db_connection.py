"""Slice 1b: real MySQL connectivity. Run with `docker compose up -d` and a configured .env."""
import os

import pytest

pytest.importorskip("pymysql")
from otd.config import ConfigError, Settings  # noqa: E402
from otd.db import DbStatus, check_database, diagnose_database  # noqa: E402

pytestmark = pytest.mark.integration


def _settings():
    try:
        return Settings.from_env(os.environ)
    except ConfigError:
        pytest.skip("Environment not configured (copy .env.example to .env and export it)")


def test_app_role_can_connect_to_mysql():
    assert check_database(_settings(), role="app") is True


def test_sync_role_can_connect_to_mysql():
    assert check_database(_settings(), role="sync") is True


def test_vault_role_can_connect_to_mysql():
    assert check_database(_settings(), role="vault") is True


def test_wrong_password_is_reported_as_access_denied():
    _settings()  # skips when the environment is not configured
    bad = Settings.from_env({**os.environ, "DB_APP_PASSWORD": "definitely-wrong"})
    assert diagnose_database(bad, role="app") == DbStatus(ok=False, reason="access_denied")


def test_closed_port_is_reported_as_unreachable():
    _settings()
    down = Settings.from_env({**os.environ, "MYSQL_PORT": "1"})
    assert diagnose_database(down, role="app").reason == "unreachable"
