"""Slice 3: guarantees enforced by MySQL itself (FR-Registration-02/03, FR-CORRECTION-03,
NFR-GOV-01, NFR-SEC-02). Each test names the MySQL error it expects."""
import threading
import uuid

import pytest

pymysql = pytest.importorskip("pymysql")
from otd.migrate import apply_pending, migration_values  # noqa: E402
from otd.tracking import allocate_tracking_code  # noqa: E402

from .conftest import MIGRATIONS, errno_of  # noqa: E402

pytestmark = pytest.mark.integration

PI_ID = "00000000-0000-4000-8000-000000000001"  # seeded synthetic PI
YEAR = 2099  # isolated from demo data

CHECK_VIOLATED, DUPLICATE, NO_TABLE_PRIV, NO_COLUMN_PRIV, TRIGGER_SIGNAL, FK_FAILS = 3819, 1062, 1142, 1143, 1644, 1452


def new_matter(conn, code=None, **extra):
    code = code or allocate_tracking_code(conn, YEAR, "ENGR")
    cols = {"matter_uuid": str(uuid.uuid4()), "tracking_code": code, "title": "Synthetic water sensor",
            "college_code": "ENGR", "pi_user_id": PI_ID}
    cols.update(extra)
    names = ", ".join(cols)
    marks = ", ".join(["%s"] * len(cols))
    with conn.cursor() as cur:
        cur.execute(f"INSERT INTO matter ({names}) VALUES ({marks})", tuple(cols.values()))
    return cols["matter_uuid"], code


def test_migrations_are_idempotent(settings, migrated):
    conn = pymysql.connect(**{k: v for k, v in settings.db_params("admin").items()})
    try:
        assert apply_pending(conn, MIGRATIONS, migration_values(settings)) == []
    finally:
        conn.close()


def test_expected_tables_exist(conn_factory):
    with conn_factory("admin").cursor() as cur:
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE()")
        tables = {r[0] for r in cur.fetchall()}
    assert {"college_lookup", "app_user", "tracking_sequence", "matter", "concept_submission",
            "audit_log", "blind_triage_ticket", "schema_migration"} <= tables


def test_matter_defaults_are_fail_closed(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    with app.cursor() as cur:
        cur.execute("SELECT export_status, disclosure_declared, pathway, wellspring_id, lifecycle_state "
                    "FROM matter WHERE matter_uuid = %s", (mid,))
        assert cur.fetchone() == ("unknown", "pre_disclosure", "unassigned", None, "concept_submitted")


def test_bad_tracking_code_format_is_rejected(conn_factory):
    for bad in ("2099-eng-0001", "2099-ENGR-1", "99-ENGR-0001", "2099-TOOLONG-0001"):
        with pytest.raises(pymysql.MySQLError) as exc:
            new_matter(conn_factory("app"), code=bad)
        assert errno_of(exc) == CHECK_VIOLATED, bad


def test_duplicate_tracking_code_is_rejected(conn_factory):
    app = conn_factory("app")
    _, code = new_matter(app)
    with pytest.raises(pymysql.MySQLError) as exc:
        new_matter(app, code=code)
    assert errno_of(exc) == DUPLICATE


def test_tracking_code_and_uuid_are_immutable_even_for_root(conn_factory):
    mid, _ = new_matter(conn_factory("app"))
    for role in ("app", "admin"):
        for col, val in (("tracking_code", "2099-ENGR-9998"), ("matter_uuid", str(uuid.uuid4()))):
            with pytest.raises(pymysql.MySQLError) as exc:
                with conn_factory(role).cursor() as cur:
                    cur.execute(f"UPDATE matter SET {col} = %s WHERE matter_uuid = %s", (val, mid))
            assert errno_of(exc) in (TRIGGER_SIGNAL, NO_COLUMN_PRIV), (role, col)
    # root is not blocked by privileges, so the trigger is what must stop it
    with pytest.raises(pymysql.MySQLError) as exc:
        with conn_factory("admin").cursor() as cur:
            cur.execute("UPDATE matter SET tracking_code = '2099-ENGR-9998' WHERE matter_uuid = %s", (mid,))
    assert errno_of(exc) == TRIGGER_SIGNAL


def test_app_user_cannot_write_the_wellspring_id(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    with pytest.raises(pymysql.MySQLError) as exc:
        with app.cursor() as cur:
            cur.execute("UPDATE matter SET wellspring_id = 'WS-1' WHERE matter_uuid = %s", (mid,))
    assert errno_of(exc) == NO_COLUMN_PRIV
    with pytest.raises(pymysql.MySQLError) as exc:
        new_matter(app, wellspring_id="WS-2")
    assert errno_of(exc) == NO_COLUMN_PRIV


def test_sync_user_can_write_only_the_wellspring_columns(conn_factory):
    mid, _ = new_matter(conn_factory("app"))
    sync = conn_factory("sync")
    ws = f"WS-{uuid.uuid4().hex[:10]}"
    with sync.cursor() as cur:
        cur.execute("UPDATE matter SET wellspring_id = %s, wellspring_synced_at = NOW(3) WHERE matter_uuid = %s",
                    (ws, mid))
        cur.execute("SELECT wellspring_id FROM matter WHERE matter_uuid = %s", (mid,))
        assert cur.fetchone() == (ws,)
    with pytest.raises(pymysql.MySQLError) as exc:
        with sync.cursor() as cur:
            cur.execute("UPDATE matter SET title = 'tampered' WHERE matter_uuid = %s", (mid,))
    assert errno_of(exc) == NO_COLUMN_PRIV


def test_app_user_cannot_delete_matters(conn_factory):
    mid, _ = new_matter(conn_factory("app"))
    with pytest.raises(pymysql.MySQLError) as exc:
        with conn_factory("app").cursor() as cur:
            cur.execute("DELETE FROM matter WHERE matter_uuid = %s", (mid,))
    assert errno_of(exc) == NO_TABLE_PRIV


def test_audit_log_is_append_only(conn_factory):
    app = conn_factory("app")
    with app.cursor() as cur:
        cur.execute("INSERT INTO audit_log (actor_user_id, action_type, entity_type, entity_id) "
                    "VALUES (%s, 'test', 'matter', 'x')", (PI_ID,))
        audit_id = cur.lastrowid
    for role in ("app", "admin"):
        for sql in ("UPDATE audit_log SET action_type = 'x' WHERE audit_id = %s",
                    "DELETE FROM audit_log WHERE audit_id = %s"):
            with pytest.raises(pymysql.MySQLError) as exc:
                with conn_factory(role).cursor() as cur:
                    cur.execute(sql, (audit_id,))
            assert errno_of(exc) in (TRIGGER_SIGNAL, NO_TABLE_PRIV), (role, sql)
    with pytest.raises(pymysql.MySQLError) as exc:  # root is not blocked by privileges: the trigger must stop it
        with conn_factory("admin").cursor() as cur:
            cur.execute("DELETE FROM audit_log WHERE audit_id = %s", (audit_id,))
    assert errno_of(exc) == TRIGGER_SIGNAL


def test_one_submission_per_matter_and_foreign_key_enforced(conn_factory):
    app = conn_factory("app")
    mid, _ = new_matter(app)
    insert = ("INSERT INTO concept_submission (submission_id, matter_uuid, intake_channel, inventor_bio, "
              "problem_statement, solution_brief, technical_description, rd_steps, competitive_advantage, "
              "target_markets) VALUES (%s, %s, 'fau_sso', 'b', 'p', 's', 't', 'r', 'c', 'm')")
    with app.cursor() as cur:
        cur.execute(insert, (str(uuid.uuid4()), mid))
    with pytest.raises(pymysql.MySQLError) as exc:
        with app.cursor() as cur:
            cur.execute(insert, (str(uuid.uuid4()), mid))
    assert errno_of(exc) == DUPLICATE
    with pytest.raises(pymysql.MySQLError) as exc:
        with app.cursor() as cur:
            cur.execute(insert, (str(uuid.uuid4()), str(uuid.uuid4())))
    assert errno_of(exc) == FK_FAILS


def test_triage_ticket_must_prove_zero_bytes_persisted(conn_factory):
    app = conn_factory("app")
    ok = ("INSERT INTO blind_triage_ticket (incident_id, sender_email, ingress_channel, rule_category, "
          "zero_bytes_persisted) VALUES (%s, 'sender@example.org', 'email_alias', 'ssn', %s)")
    with app.cursor() as cur:
        cur.execute(ok, (str(uuid.uuid4()), 1))
    with pytest.raises(pymysql.MySQLError) as exc:
        with app.cursor() as cur:
            cur.execute(ok, (str(uuid.uuid4()), 0))
    assert errno_of(exc) == CHECK_VIOLATED


def test_vault_role_cannot_read_the_core_schema(conn_factory):
    with pytest.raises(pymysql.MySQLError) as exc:
        with conn_factory("vault").cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM otd_core.matter")
    assert errno_of(exc) == NO_TABLE_PRIV


def test_sequence_restarts_per_college_and_counts_up(conn_factory):
    c = conn_factory("app")
    a1 = allocate_tracking_code(c, YEAR, "SCIE")
    a2 = allocate_tracking_code(c, YEAR, "SCIE")
    b1 = allocate_tracking_code(c, YEAR, "BUSI")
    assert int(a2[-4:]) == int(a1[-4:]) + 1
    assert b1.startswith(f"{YEAR}-BUSI-")


def test_concurrent_allocations_never_collide(conn_factory):
    results, errors = [], []
    conns = [conn_factory("app") for _ in range(8)]

    def worker(c):
        try:
            for _ in range(5):
                results.append(allocate_tracking_code(c, YEAR, "EDUC"))
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(c,)) for c in conns]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    assert len(results) == 40 and len(set(results)) == 40
    nums = sorted(int(r[-4:]) for r in results)
    assert nums[-1] - nums[0] == 39
