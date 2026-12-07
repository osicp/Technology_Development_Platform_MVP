"""Follow-up to slice 1: database failures must be explainable without leaking secrets.

Runs without a database or driver by injecting a fake `connect`.
"""
import logging

import pytest

from otd.config import Settings
from otd.db import DbStatus, check_database, classify_error, diagnose_database

ENV = {
    "DB_APP_USER": "otd_app", "DB_APP_PASSWORD": "s3cret-app",
    "DB_SYNC_USER": "otd_sync", "DB_SYNC_PASSWORD": "s3cret-sync",
    "DB_VAULT_USER": "otd_vault", "DB_VAULT_PASSWORD": "s3cret-vault",
    "APP_SECRET": "long-random-secret",
}


class FakeCursor:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query):
        self.query = query

    def fetchone(self):
        return (1,)


class FakeConn:
    def __init__(self):
        self.closed = False

    def cursor(self):
        return FakeCursor()

    def close(self):
        self.closed = True


class DbError(Exception):
    """Stands in for pymysql.err.OperationalError, whose args[0] is the MySQL errno."""


def settings():
    return Settings.from_env(ENV)


def raising(exc):
    def _connect(_settings, _role):
        raise exc
    return _connect


@pytest.mark.parametrize(
    "exc,reason",
    [
        (DbError(1045, "Access denied for user"), "access_denied"),
        (DbError(1044, "Access denied to database"), "no_database_privilege"),
        (DbError(1049, "Unknown database"), "unknown_database"),
        (DbError(2003, "Can't connect"), "unreachable"),
        (DbError(2013, "Lost connection"), "unreachable"),
        (ConnectionRefusedError(61, "refused"), "unreachable"),
        (TimeoutError("timed out"), "unreachable"),
        (ImportError("No module named pymysql"), "driver_missing"),
        (DbError(9999, "something odd"), "error"),
        (ValueError("no errno at all"), "error"),
    ],
)
def test_error_classification(exc, reason):
    assert classify_error(exc) == reason


def test_success_reports_ok_and_closes_the_connection():
    conn = FakeConn()
    status = diagnose_database(settings(), "app", connect=lambda s, r: conn)
    assert status == DbStatus(ok=True, reason="ok")
    assert conn.closed is True


def test_connect_failure_gives_a_reason_not_an_exception():
    status = diagnose_database(settings(), "app", connect=raising(DbError(1045, "denied")))
    assert status == DbStatus(ok=False, reason="access_denied")


def test_unreachable_server_is_distinguished_from_bad_credentials():
    status = diagnose_database(settings(), "app", connect=raising(DbError(2003, "refused")))
    assert status.reason == "unreachable"


def test_check_database_returns_a_plain_bool():
    assert check_database(settings(), "app", connect=lambda s, r: FakeConn()) is True
    assert check_database(settings(), "app", connect=raising(DbError(1045, "x"))) is False


def test_failure_is_logged_with_reason_but_never_secrets(caplog):
    leaky = DbError(1045, "Access denied for 'otd_app' using password 's3cret-app'")
    with caplog.at_level(logging.WARNING, logger="otd.db"):
        check_database(settings(), "app", connect=raising(leaky))
    text = caplog.text
    assert "access_denied" in text
    assert "s3cret-app" not in text
    assert "Access denied for" not in text  # raw driver message is never logged
