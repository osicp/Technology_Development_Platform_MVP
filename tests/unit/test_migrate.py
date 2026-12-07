"""Slice 3: migration runner, pure parts (ordering, checksums, splitting, placeholders)."""
import pytest

from otd.migrate import (
    Migration,
    MigrationError,
    checksum,
    discover_migrations,
    plan,
    render,
    split_statements,
)


def test_split_on_separator_lines_keeps_semicolons_inside_trigger_bodies():
    sql = """-- first
CREATE TABLE a (id INT);
-- @@
CREATE TRIGGER t BEFORE UPDATE ON a FOR EACH ROW
BEGIN
  SET @x = 1;
  SET @y = 2;
END
-- @@
"""
    parts = split_statements(sql)
    assert len(parts) == 2
    assert parts[0].startswith("-- first") and parts[0].endswith("CREATE TABLE a (id INT);")
    assert "SET @x = 1;" in parts[1] and parts[1].endswith("END")


def test_split_drops_empty_statements():
    assert split_statements("-- @@\n\n-- @@\nSELECT 1\n-- @@\n") == ["SELECT 1"]


def test_checksum_ignores_line_ending_style():
    assert checksum("a\r\nb\r\n") == checksum("a\nb\n")
    assert checksum("a") != checksum("b")
    assert len(checksum("a")) == 64


def test_render_substitutes_known_placeholders():
    assert render("GRANT x TO '{{APP_USER}}'@'%' ON {{CORE_DB}}.t", {"APP_USER": "otd_app", "CORE_DB": "otd_core"}) == (
        "GRANT x TO 'otd_app'@'%' ON otd_core.t"
    )


def test_render_rejects_unknown_placeholders():
    with pytest.raises(MigrationError):
        render("{{NOPE}}", {"APP_USER": "otd_app"})


@pytest.mark.parametrize("bad", ["x'; DROP TABLE a;--", "with space", "", "a-b", "a`b"])
def test_render_rejects_unsafe_values(bad):
    with pytest.raises(MigrationError):
        render("{{APP_USER}}", {"APP_USER": bad})


def test_discover_orders_by_version_and_ignores_other_files(tmp_path):
    (tmp_path / "0002_second.sql").write_text("SELECT 2")
    (tmp_path / "0001_first.sql").write_text("SELECT 1")
    (tmp_path / "notes.txt").write_text("ignore me")
    (tmp_path / "README.md").write_text("ignore me too")
    found = discover_migrations(tmp_path)
    assert [(m.version, m.name) for m in found] == [("0001", "first"), ("0002", "second")]
    assert found[0].checksum == checksum("SELECT 1")


def test_discover_rejects_duplicate_versions(tmp_path):
    (tmp_path / "0001_a.sql").write_text("SELECT 1")
    (tmp_path / "0001_b.sql").write_text("SELECT 2")
    with pytest.raises(MigrationError):
        discover_migrations(tmp_path)


def m(version, sql="x"):
    return Migration(version=version, name="n", sql=sql, checksum=checksum(sql))


def test_plan_returns_only_pending_in_order():
    avail = [m("0001"), m("0002"), m("0003")]
    pending = plan({"0001": checksum("x")}, avail)
    assert [p.version for p in pending] == ["0002", "0003"]


def test_plan_is_empty_when_everything_is_applied():
    assert plan({"0001": checksum("x")}, [m("0001")]) == []


def test_plan_detects_edited_migration_files():
    with pytest.raises(MigrationError, match="checksum"):
        plan({"0001": checksum("old")}, [m("0001", "new")])


def test_plan_detects_missing_files_for_applied_versions():
    with pytest.raises(MigrationError, match="missing"):
        plan({"0001": checksum("x"), "0002": checksum("x")}, [m("0001")])


def test_plan_rejects_out_of_order_migrations():
    with pytest.raises(MigrationError, match="order"):
        plan({"0002": checksum("x")}, [m("0001"), m("0002")])
