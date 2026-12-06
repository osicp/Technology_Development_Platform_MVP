"""Slice 11a: read-only Salesforce sync rules (FR-Extraction-03, FR-Compliance-02 inputs, FR-FLAG-04)."""
import threading
from datetime import datetime, timedelta

import pytest

from otd.sfdc_mock import make_server
from otd.sync import (SfdcClient, SyncError, classify_contacts, classify_disclosures, decide_start,
                      is_valid_wellspring_id)

TOKEN = "mock-token"
NOW = datetime(2026, 12, 6, 12, 0, 0)


@pytest.fixture
def server(tmp_path):
    srv = make_server(0, TOKEN, data_path=str(tmp_path / "sfdc.json"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def client_for(server, token=TOKEN):
    return SfdcClient(f"http://127.0.0.1:{server.server_address[1]}", token)


# ---- client -----------------------------------------------------------------------------------
def test_client_fetches_records_with_get_only_and_counts_calls(server):
    client = client_for(server)
    contacts = client.fetch_all("/api/v1/contacts")
    assert contacts and client.calls == 1
    assert set(server.methods) == {"GET"}


def test_client_follows_pagination_one_call_per_page(server):
    server.page_size = 1
    client = client_for(server)
    contacts = client.fetch_all("/api/v1/contacts")
    assert len(contacts) >= 3 and client.calls == len(contacts)


def test_client_stops_after_too_many_pages(server):
    server.page_size = 1
    client = SfdcClient(f"http://127.0.0.1:{server.server_address[1]}", TOKEN, max_pages=2)
    with pytest.raises(SyncError) as exc:
        client.fetch_all("/api/v1/contacts")
    assert exc.value.code == "too_many_pages" and client.calls == 2


def test_client_maps_failures_to_short_codes(server):
    with pytest.raises(SyncError) as exc:
        client_for(server, token="wrong").fetch_all("/api/v1/contacts")
    assert exc.value.code == "unauthorized"
    with pytest.raises(SyncError) as exc:
        client_for(server).fetch_all("/api/v1/nothing")
    assert exc.value.code == "http_error"
    with pytest.raises(SyncError) as exc:
        SfdcClient("http://127.0.0.1:9", TOKEN, timeout=1).fetch_all("/api/v1/contacts")
    assert exc.value.code == "unreachable"


def test_client_refuses_an_off_site_or_odd_next_link():
    class Evil(SfdcClient):
        def _get_json(self, path):
            self.calls += 1
            return {"records": [{"a": 1}], "next": "http://evil.example/steal"}
    with pytest.raises(SyncError) as exc:
        Evil("http://localhost:1", TOKEN).fetch_all("/api/v1/contacts")
    assert exc.value.code == "bad_reply"


def test_client_rejects_a_reply_without_a_records_list():
    class Odd(SfdcClient):
        def _get_json(self, path):
            self.calls += 1
            return {"records": "nope", "next": None}
    with pytest.raises(SyncError) as exc:
        Odd("http://localhost:1", TOKEN).fetch_all("/api/v1/contacts")
    assert exc.value.code == "bad_reply"


def test_error_codes_never_carry_the_token_or_url(server):
    with pytest.raises(SyncError) as exc:
        client_for(server, token="wrong-secret").fetch_all("/api/v1/contacts")
    assert "wrong-secret" not in repr(exc.value) and "127.0.0.1" not in repr(exc.value)


# ---- classification ---------------------------------------------------------------------------
GOOD_CONTACT = {"salesforce_id": "003A1", "name": "Alex Synthetic", "email": "Alex@Example.invalid",
                "account_name": "Synthetic Utilities"}


def test_clean_contacts_are_normalized():
    clean, flags = classify_contacts([GOOD_CONTACT])
    assert flags == [] and clean == [{"sf_id": "003A1", "name": "Alex Synthetic", "email": "alex@example.invalid",
                                      "account_name": "Synthetic Utilities"}]


def test_a_contact_with_level1_data_is_discarded_and_flagged_by_salesforce_id():
    bad = dict(GOOD_CONTACT, salesforce_id="003BAD", account_name="Notes: SSN 123-45-6789")
    clean, flags = classify_contacts([GOOD_CONTACT, bad])
    assert [c["sf_id"] for c in clean] == ["003A1"]
    assert flags == [{"sf_id": "003BAD", "object_type": "contact", "reason": "level1_data"}]
    assert "123-45" not in repr(flags) and "123-45" not in repr(clean)


def test_malformed_contacts_are_flagged_not_crashed_on():
    clean, flags = classify_contacts([GOOD_CONTACT, "oops", {"name": "No id"}, {"salesforce_id": "003X", "name": ""}])
    assert [c["sf_id"] for c in clean] == ["003A1"]
    assert [f["reason"] for f in flags] == ["malformed", "malformed", "malformed"]


def test_wellspring_id_format():
    for good in ("WS-2026-0042", "WS2026A1", "A1B2C"):
        assert is_valid_wellspring_id(good), good
    for bad in ("", "ws 1", "WS_2026", "<b>x</b>", "A", "WS-" + "9" * 40, None, 123, "WS-2026-004\n"):
        assert not is_valid_wellspring_id(bad), bad


def test_valid_disclosures_are_kept_and_blank_ids_are_just_pending():
    records = [{"salesforce_id": "a01", "tracking_code": "2026-ENGR-0001", "wellspring_id": "WS-2026-0001"},
               {"salesforce_id": "a02", "tracking_code": "2026-ENGR-0002", "wellspring_id": ""},
               {"salesforce_id": "a03", "tracking_code": "2026-ENGR-0003", "wellspring_id": None}]
    clean, flags = classify_disclosures(records)
    assert clean == [{"sf_id": "a01", "tracking_code": "2026-ENGR-0001", "wellspring_id": "WS-2026-0001"}]
    assert flags == []


def test_bad_disclosures_are_flagged_with_a_reason():
    records = [{"salesforce_id": "a01", "tracking_code": "2026-ENGR-0001", "wellspring_id": "bad id!"},
               {"salesforce_id": "a02", "tracking_code": "nope", "wellspring_id": "WS-2026-0002"},
               {"salesforce_id": "a03", "tracking_code": "2026-ENGR-0003", "wellspring_id": "SSN 123-45-6789"},
               {"salesforce_id": "a04"}, "junk"]
    clean, flags = classify_disclosures(records)
    assert clean == []
    assert [(f["sf_id"], f["reason"]) for f in flags] == [
        ("a01", "invalid_wellspring_id"), ("a02", "invalid_tracking_code"), ("a03", "level1_data"),
        ("a04", "malformed"), (None, "malformed")]
    assert all(f["object_type"] == "disclosure" for f in flags) and "123-45" not in repr(flags)


def test_a_wellspring_id_claimed_by_two_matters_flags_both_and_keeps_neither():
    records = [{"salesforce_id": "a01", "tracking_code": "2026-ENGR-0001", "wellspring_id": "WS-2026-0001"},
               {"salesforce_id": "a02", "tracking_code": "2026-ENGR-0002", "wellspring_id": "WS-2026-0001"},
               {"salesforce_id": "a03", "tracking_code": "2026-ENGR-0003", "wellspring_id": "WS-2026-0003"}]
    clean, flags = classify_disclosures(records)
    assert [c["sf_id"] for c in clean] == ["a03"]
    assert sorted((f["sf_id"], f["reason"]) for f in flags) == [("a01", "duplicate_wellspring_id"),
                                                               ("a02", "duplicate_wellspring_id")]


# ---- start rules ------------------------------------------------------------------------------
def start(**kw):
    args = dict(trigger="manual", now=NOW, last_started_at=None, calls_today=0, cooldown_seconds=120,
                daily_budget=25000, expected_calls=2)
    args.update(kw)
    return decide_start(**args)


def test_a_first_manual_refresh_is_allowed():
    assert start().allowed and start().reason == ""


def test_manual_refresh_inside_the_cooldown_is_refused_with_a_wait_time():
    d = start(last_started_at=NOW - timedelta(seconds=90))
    assert not d.allowed and d.reason == "cooldown" and d.retry_after == 30
    assert start(last_started_at=NOW - timedelta(seconds=120)).allowed


def test_scheduled_runs_ignore_the_manual_cooldown():
    assert start(trigger="scheduled", last_started_at=NOW - timedelta(seconds=5)).allowed


def test_the_daily_call_budget_blocks_every_trigger():
    for trigger in ("manual", "scheduled"):
        d = start(trigger=trigger, calls_today=24_999, expected_calls=2)
        assert not d.allowed and d.reason == "budget_exhausted"
    assert start(calls_today=24_998, expected_calls=2).allowed


def test_unknown_triggers_fail_closed():
    assert not start(trigger="whenever").allowed


# ---- slice 11c: wording, refresh entry point and command line ---------------------------------
from otd.config import Settings  # noqa: E402
from otd.sync import SyncResult, cli, reason_text, refresh  # noqa: E402

from .test_config import GOOD  # noqa: E402

ALL_REASONS = ["level1_data", "malformed", "invalid_tracking_code", "invalid_wellspring_id",
               "duplicate_wellspring_id", "no_matching_matter", "wellspring_conflict", "cooldown",
               "budget_exhausted", "already_running", "not_configured", "invalid_trigger", "unauthorized",
               "http_error", "unreachable", "bad_reply", "too_many_pages", "db_error"]


def test_every_reason_code_has_readable_text_and_unknown_codes_fall_back():
    for code in ALL_REASONS:
        text = reason_text(code)
        assert text and text != code and "_" not in text, code
    assert reason_text("level1_data").lower().count("discard") == 1
    assert reason_text("something_new") == "Unknown reason" and reason_text(None) == ""


def test_refresh_without_a_credential_is_refused_before_any_database_or_network_use():
    result = refresh(Settings.from_env(GOOD), "manual")
    assert result == SyncResult("refused", "not_configured")


def test_cli_prints_a_short_summary_and_exits_zero_on_success():
    lines = []
    code = cli(["run"], settings=Settings.from_env(GOOD),
               refresh_fn=lambda settings, trigger, **kw: SyncResult("ok", calls=2, matters_updated=1,
                                                                  contacts_cached=3, flags=1),
               out=lines.append)
    assert code == 0 and "ok" in lines[0] and "1 matter" in lines[0] and "3 contacts" in lines[0]


def test_cli_exits_nonzero_with_the_reason_when_refused_or_failed():
    for result in (SyncResult("refused", "budget_exhausted"), SyncResult("failed", "unreachable")):
        lines = []
        code = cli(["run"], settings=Settings.from_env(GOOD), refresh_fn=lambda s, t, **kw: result, out=lines.append)
        assert code == 1 and reason_text(result.reason) in lines[0]


def test_cli_runs_as_scheduled_and_rejects_unknown_commands():
    seen = []
    cli(["run"], settings=Settings.from_env(GOOD),
        refresh_fn=lambda s, trigger, **kw: seen.append(trigger) or SyncResult("ok"), out=lambda m: None)
    assert seen == ["scheduled"]
    with pytest.raises(SystemExit):
        cli(["format-disk"], settings=Settings.from_env(GOOD), refresh_fn=None, out=lambda m: None)
