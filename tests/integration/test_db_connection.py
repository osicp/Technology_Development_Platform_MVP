"""Slice 1b: real MySQL connectivity. Run with `docker compose up -d` and a configured .env."""
import os

import pytest

pytest.importorskip("pymysql")
from otd.config import ConfigError, Settings  # noqa: E402
from otd.db import check_database  # noqa: E402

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


def test_bad_credentials_return_false_instead_of_raising():
    _settings()  # skips when the environment is not configured
    bad = Settings.from_env({**os.environ, "DB_APP_PASSWORD": "definitely-wrong"})
    assert check_database(bad, role="app") is False
