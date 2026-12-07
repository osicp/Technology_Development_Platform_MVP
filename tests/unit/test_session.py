"""Slice 5: signed session cookie (stand-in for FAU SSO sessions; tamper-evident, expiring)."""
from otd.session import sign, verify

SECRET = "unit-test-secret-value"
UID = "00000000-0000-4000-8000-000000000001"


def test_round_trip_returns_the_user_id():
    assert verify(SECRET, sign(SECRET, UID, now=1000), max_age=60, now=1030) == UID


def test_expired_token_is_rejected():
    assert verify(SECRET, sign(SECRET, UID, now=1000), max_age=60, now=1061) is None


def test_token_from_the_future_is_rejected():
    assert verify(SECRET, sign(SECRET, UID, now=5000), max_age=60, now=1000) is None


def test_wrong_secret_is_rejected():
    assert verify("other-secret", sign(SECRET, UID, now=1000), max_age=60, now=1001) is None


def test_tampered_user_id_or_timestamp_is_rejected():
    token = sign(SECRET, UID, now=1000)
    uid, ts, mac = token.split(".")
    other = "00000000-0000-4000-8000-000000000008"
    assert verify(SECRET, ".".join([other, ts, mac]), max_age=60, now=1001) is None
    assert verify(SECRET, ".".join([uid, "9999", mac]), max_age=60, now=1001) is None




def test_malformed_tokens_never_raise():
    for bad in ("", "x", "a.b", "a.b.c.d", None, 123, b"bytes", UID + ".notanumber.deadbeef"):
        assert verify(SECRET, bad, max_age=60, now=1000) is None


def test_empty_secret_is_refused():
    import pytest
    with pytest.raises(ValueError):
        sign("", UID, now=1)
    assert verify("", "a.1.b", max_age=60, now=1) is None
