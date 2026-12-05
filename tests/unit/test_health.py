"""Slice 1b: /health reports app and database status. Runs only where FastAPI + httpx are installed."""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from otd.app import create_app  # noqa: E402
from otd.config import Settings  # noqa: E402

ENV = {
    "DB_APP_USER": "a", "DB_APP_PASSWORD": "pa",
    "DB_SYNC_USER": "s", "DB_SYNC_PASSWORD": "ps",
    "DB_VAULT_USER": "v", "DB_VAULT_PASSWORD": "pv",
    "APP_SECRET": "x-secret",
}


def client(db_up: bool) -> TestClient:
    return TestClient(create_app(Settings.from_env(ENV), db_check=lambda: db_up))


def test_health_ok_when_database_is_up():
    r = client(True).get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": "up"}


def test_health_degraded_when_database_is_down():
    r = client(False).get("/health")
    assert r.status_code == 503
    assert r.json() == {"status": "degraded", "database": "down"}


def test_health_exposes_no_secrets():
    body = client(True).get("/health").text
    for secret in ("x-secret", "pa", "ps", "pv"):
        assert f'"{secret}"' not in body
