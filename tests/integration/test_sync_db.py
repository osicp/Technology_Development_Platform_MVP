"""Slice 11b against real MySQL: read-only Salesforce sync (FR-Extraction-03, FR-FLAG-04, FR-Compliance-02 inputs)."""
import itertools
import time
import uuid
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

pymysql = pytest.importorskip("pymysql")
from otd.sync import SyncError, run_sync  # noqa: E402

from .conftest import errno_of  # noqa: E402
from .test_ai_db import make_matter  # noqa: E402
from .test_review_db import scalar  # noqa: E402
from .test_schema import NO_COLUMN_PRIV, NO_TABLE_PRIV  # noqa: E402

pytestmark = pytest.mark.integration
_days = itertools.count(1)
_RUN = uuid.uuid4().hex[:8].upper()  # wellspring_id is unique table-wide, so each test run needs its own IDs


def ws(n):
    return f"WS-{_RUN}-{n:04d}"


_BASE = datetime(2200, 1, 1, 12, 0, 0) + timedelta(days=(int(time.time()) // 60 % 4000) * 40)
USER = "00000000-0000-4000-8000-000000000005"  # synthetic Salesforce Specialist


def day():
    """A fresh far-future day per call (distinct across test runs too), so cooldown and budget history never leak."""
    return _BASE + timedelta(days=next(_days))


class FakeClient:
    def __init__(self, contacts=(), disclosures=(), error=None):
        self.contacts, self.disclosures, self.error, self.calls = list(contacts), list(disclosures), error, 0

    def fetch_all(self, path):
        self.calls += 1
        if self.error:
            raise SyncError(self.error)
        return list(self.contacts if path.endswith("contacts") else self.disclosures)


def matter_with_code(app):
    mid = make_matter(app)
    return mid, scalar(app, "SELECT tracking_code FROM matter WHERE matter_uuid = %s", (mid,))


def disclosure(code, ws, sf_id="a01T"):
    return {"salesforce_id": sf_id, "tracking_code": code, "wellspring_id": ws}


def contact(sf_id, name="Alex Synthetic", account="Synthetic Utilities"):
    return {"salesforce_id": sf_id, "name": name, "email": "Alex@Example.invalid", "account_name": account}


def wellspring_of(conn, mid):
    return scalar(conn, "SELECT wellspring_id FROM matter WHERE matter_uuid = %s", (mid,))


def open_flags(conn, sf_id):
    return scalar(conn, "SELECT COUNT(*) FROM sync_flag WHERE sf_id = %s AND resolved_at IS NULL", (sf_id,))


def reasons(conn, sf_id):
    with conn.cursor() as cur:
        cur.execute("SELECT reason FROM sync_flag WHERE sf_id = %s AND resolved_at IS NULL ORDER BY reason", (sf_id,))
        return [r[0] for r in cur.fetchall()]


def test_sync_populates_wellspring_id_and_timestamp(conn_factory, settings):
    app, sync = conn_factory("app"), conn_factory("sync")
    mid, code = matter_with_code(app)
    result = run_sync(sync, FakeClient(disclosures=[disclosure(code, ws(1))]), settings, "manual",
                      now=day(), actor_user_id=USER)
    assert result.status == "ok" and result.matters_updated == 1 and result.calls == 2
    assert wellspring_of(app, mid) == ws(1)
    assert scalar(app, "SELECT wellspring_synced_at IS NOT NULL FROM matter WHERE matter_uuid = %s", (mid,)) == 1


def test_resync_of_the_same_value_changes_nothing_and_raises_no_flag(conn_factory, settings):
    app, sync = conn_factory("app"), conn_factory("sync")
    mid, code = matter_with_code(app)
    client = FakeClient(disclosures=[disclosure(code, ws(2), "a01R")])
    run_sync(sync, client, settings, "scheduled", now=day())
    again = run_sync(sync, client, settings, "scheduled", now=day())
    assert again.status == "ok" and again.matters_updated == 0 and wellspring_of(app, mid) == ws(2)
    assert open_flags(app, "a01R") == 0


def test_a_different_id_never_overwrites_an_existing_one(conn_factory, settings):
    app, sync = conn_factory("app"), conn_factory("sync")
    mid, code = matter_with_code(app)
    run_sync(sync, FakeClient(disclosures=[disclosure(code, ws(3), "a01C")]), settings, "scheduled",
             now=day())
    result = run_sync(sync, FakeClient(disclosures=[disclosure(code, ws(9999), "a01C")]), settings,
                      "scheduled", now=day())
    assert result.matters_updated == 0 and wellspring_of(app, mid) == ws(3)
    assert reasons(app, "a01C") == ["wellspring_conflict"]


def test_an_id_already_used_by_another_matter_is_flagged_not_applied(conn_factory, settings):
    app, sync = conn_factory("app"), conn_factory("sync")
    mid1, code1 = matter_with_code(app)
    mid2, code2 = matter_with_code(app)
    run_sync(sync, FakeClient(disclosures=[disclosure(code1, ws(4), "a01D1")]), settings, "scheduled",
             now=day())
    result = run_sync(sync, FakeClient(disclosures=[disclosure(code2, ws(4), "a01D2")]), settings,
                      "scheduled", now=day())
    assert result.status == "ok" and wellspring_of(app, mid2) is None and wellspring_of(app, mid1) == ws(4)
    assert reasons(app, "a01D2") == ["duplicate_wellspring_id"]


def test_a_tracking_code_with_no_matter_is_flagged(conn_factory, settings):
    app, sync = conn_factory("app"), conn_factory("sync")
    run_sync(sync, FakeClient(disclosures=[disclosure("2100-ENGR-9999", ws(5), "a01N")]), settings,
             "scheduled", now=day())
    assert reasons(app, "a01N") == ["no_matching_matter"]


def test_contacts_are_cached_and_level1_contacts_are_discarded_and_flagged(conn_factory, settings):
    app, sync = conn_factory("app"), conn_factory("sync")
    bad = contact("003T-BAD", account="SSN 123-45-6789")
    result = run_sync(sync, FakeClient(contacts=[contact("003T-OK"), bad]), settings, "scheduled", now=day())
    assert result.contacts_cached == 1 and result.flags >= 1
    assert scalar(app, "SELECT email FROM crm_contact WHERE sf_id = '003T-OK'") == "alex@example.invalid"
    assert scalar(app, "SELECT COUNT(*) FROM crm_contact WHERE sf_id = '003T-BAD'") == 0
    assert reasons(app, "003T-BAD") == ["level1_data"]
    stored = scalar(app, "SELECT COUNT(*) FROM sync_flag WHERE sf_id = '003T-BAD' AND LOCATE('123', reason) > 0")
    assert stored == 0  # flags carry the Salesforce ID and a reason, never the content


def test_a_cached_contact_that_later_contains_level1_data_is_removed(conn_factory, settings):
    app, sync = conn_factory("app"), conn_factory("sync")
    run_sync(sync, FakeClient(contacts=[contact("003T-LATER")]), settings, "scheduled", now=day())
    assert scalar(app, "SELECT COUNT(*) FROM crm_contact WHERE sf_id = '003T-LATER'") == 1
    run_sync(sync, FakeClient(contacts=[contact("003T-LATER", account="SSN 123-45-6789")]), settings,
             "scheduled", now=day())
    assert scalar(app, "SELECT COUNT(*) FROM crm_contact WHERE sf_id = '003T-LATER'") == 0


def test_flags_resolve_themselves_when_the_source_is_fixed(conn_factory, settings):
    app, sync = conn_factory("app"), conn_factory("sync")
    run_sync(sync, FakeClient(contacts=[contact("003T-FIX", account="SSN 123-45-6789")]), settings, "scheduled",
             now=day())
    assert open_flags(app, "003T-FIX") == 1
    run_sync(sync, FakeClient(contacts=[contact("003T-FIX")]), settings, "scheduled", now=day())
    assert open_flags(app, "003T-FIX") == 0


def test_manual_refresh_inside_the_cooldown_is_refused_and_makes_no_calls(conn_factory, settings):
    sync = conn_factory("sync")
    start = day()
    first = run_sync(sync, FakeClient(), settings, "manual", now=start)
    client = FakeClient()
    second = run_sync(sync, client, settings, "manual", now=start + timedelta(seconds=60))
    assert first.status == "ok" and second.status == "refused" and second.reason == "cooldown"
    assert second.retry_after == settings.sync_manual_cooldown_seconds - 60 and client.calls == 0
    third = run_sync(sync, FakeClient(), settings, "manual",
                     now=start + timedelta(seconds=settings.sync_manual_cooldown_seconds))
    assert third.status == "ok"


def test_the_daily_call_budget_stops_further_runs(conn_factory, settings):
    sync = conn_factory("sync")
    tight = replace(settings, sync_daily_call_budget=3)
    start = day()
    assert run_sync(sync, FakeClient(), tight, "scheduled", now=start).status == "ok"      # 2 calls used
    client = FakeClient()
    blocked = run_sync(sync, client, tight, "scheduled", now=start + timedelta(hours=1))   # 2 more would exceed 3
    assert blocked.status == "refused" and blocked.reason == "budget_exhausted" and client.calls == 0


def test_a_failing_provider_records_a_failed_run_and_changes_nothing(conn_factory, settings):
    app, sync = conn_factory("app"), conn_factory("sync")
    mid, code = matter_with_code(app)
    client = FakeClient(disclosures=[disclosure(code, ws(6))], error="unreachable")
    result = run_sync(sync, client, settings, "scheduled", now=day())
    assert result.status == "failed" and result.reason == "unreachable" and result.calls == 1
    assert wellspring_of(app, mid) is None


def test_only_one_sync_runs_at_a_time(conn_factory, settings):
    sync, other = conn_factory("sync"), conn_factory("sync")
    assert scalar(other, "SELECT GET_LOCK('otd_sfdc_sync', 0)") == 1
    client = FakeClient()
    result = run_sync(sync, client, settings, "scheduled", now=day())
    assert result.status == "refused" and result.reason == "already_running" and client.calls == 0
    scalar(other, "SELECT RELEASE_LOCK('otd_sfdc_sync')")
    assert run_sync(sync, FakeClient(), settings, "scheduled", now=day()).status == "ok"


def test_manual_refresh_is_audited_with_the_actor(conn_factory, settings):
    app, sync = conn_factory("app"), conn_factory("sync")
    before = scalar(app, "SELECT COUNT(*) FROM audit_log WHERE action_type = 'sync_manual_refresh' "
                         "AND actor_user_id = %s", (USER,))
    result = run_sync(sync, FakeClient(), settings, "manual", now=day(), actor_user_id=USER)
    assert result.status == "ok"
    assert scalar(app, "SELECT COUNT(*) FROM audit_log WHERE action_type = 'sync_manual_refresh' "
                       "AND actor_user_id = %s", (USER,)) == before + 1


def test_the_app_role_cannot_write_sync_tables_or_wellspring_ids(conn_factory):
    app = conn_factory("app")
    for sql, expected in (("INSERT INTO sync_run (trigger_type, started_at, status) VALUES ('manual', NOW(), 'ok')",
                           NO_TABLE_PRIV),
                          ("INSERT INTO crm_contact (sf_id, name, synced_at) VALUES ('x', 'x', NOW())", NO_TABLE_PRIV),
                          ("UPDATE matter SET wellspring_id = 'WS-HACK-0001'", NO_COLUMN_PRIV)):
        with pytest.raises(pymysql.err.Error) as exc:
            with app.cursor() as cur:
                cur.execute(sql)
        assert errno_of(exc) == expected, sql


def test_the_sync_role_cannot_touch_anything_else_on_a_matter(conn_factory, settings):
    sync, app = conn_factory("sync"), conn_factory("app")
    mid, _ = matter_with_code(app)
    for sql in ("UPDATE matter SET title = 'hijacked' WHERE matter_uuid = %s",
                "UPDATE matter SET export_status = 'clear' WHERE matter_uuid = %s",
                "DELETE FROM matter WHERE matter_uuid = %s"):
        with pytest.raises(pymysql.err.Error) as exc:
            with sync.cursor() as cur:
                cur.execute(sql, (mid,))
        assert errno_of(exc) in (NO_COLUMN_PRIV, NO_TABLE_PRIV), sql


def test_sync_status_summarizes_the_last_run_budget_flags_and_cache(conn_factory, settings):
    from otd.sync import sync_status
    app, sync = conn_factory("app"), conn_factory("sync")
    start = day()
    run_sync(sync, FakeClient(contacts=[contact("003T-S1"), contact("003T-S2", account="SSN 123-45-6789")],
                              disclosures=[disclosure("2100-ENGR-9998", ws(7), "a01S")]),
             settings, "manual", now=start, actor_user_id=USER)
    status = sync_status(app, settings, now=start + timedelta(minutes=5))
    assert status["enabled"] == settings.sync_enabled and status["budget"] == settings.sync_daily_call_budget
    assert status["calls_today"] == 2 and status["contacts_cached"] >= 1
    assert status["last_run"]["status"] == "ok" and status["last_run"]["trigger_type"] == "manual"
    assert {"003T-S2", "a01S"} <= {f["sf_id"] for f in status["flags"]}
    assert all(set(f) == {"sf_id", "object_type", "reason", "first_seen_at"} for f in status["flags"])


def test_sync_status_with_no_runs_is_empty_not_an_error(conn_factory, settings):
    from otd.sync import sync_status
    status = sync_status(conn_factory("app"), settings, now=day())
    assert status["calls_today"] == 0


# ---- slice 12: live dashboard counts ----------------------------------------------------------
def test_dashboard_live_counts_match_the_tables(conn_factory):
    from otd.dashboard import live_counts
    app = conn_factory("app")
    before = live_counts(app)
    make_matter(app)
    after = live_counts(app)
    engr = lambda d: next((c["matters"] for c in d["by_college"] if c["college_code"] == "ENGR"), 0)  # noqa: E731
    assert engr(after) == engr(before) + 1 and after["matters_total"] == before["matters_total"] + 1
    assert after["matters_total"] == sum(c["matters"] for c in after["by_college"])
    assert after["contacts_cached"] == scalar(app, "SELECT COUNT(*) FROM crm_contact")
    assert after["open_flags"] == scalar(app, "SELECT COUNT(*) FROM sync_flag WHERE resolved_at IS NULL")
    assert after["deliverables_total"] == scalar(
        app, "SELECT COUNT(*) FROM deliverable d JOIN matter m ON m.matter_uuid = d.matter_uuid "
             "WHERE m.export_status <> 'restricted'")  # restricted matters stay out of leadership aggregates
    assert all({"college_code", "name", "matters"} == set(c) for c in after["by_college"])
