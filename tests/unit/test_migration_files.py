"""Static guards for the SQL migration files (no database needed)."""
import re
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"

# MySQL 8 reserved words that are easy to use by accident as column names.
RESERVED = {"last_value", "rank", "row_number", "groups", "system", "function", "lead", "lag",
            "first_value", "nth_value", "ntile", "over", "window", "cume_dist", "dense_rank",
            "percent_rank", "empty", "except", "of", "array", "json_table", "lateral", "member"}


def _column_names(sql):
    names = []
    for line in sql.splitlines():
        m = re.match(r"^\s{2}`?([a-z_][a-z0-9_]*)`?\s+(?:[A-Z]+\b)", line)
        if m and m.group(1) not in {"primary", "unique", "key", "constraint", "index", "foreign", "check"}:
            names.append(m.group(1))
    return names


def test_no_reserved_words_used_as_unquoted_column_names():
    offenders = []
    for path in sorted(MIGRATIONS.glob("*.sql")):
        for name in _column_names(path.read_text(encoding="utf-8")):
            if name in RESERVED:
                offenders.append(f"{path.name}: {name}")
    assert not offenders, offenders


def test_guard_actually_detects_a_reserved_column():
    assert "last_value" in _column_names("CREATE TABLE t (\n  last_value INT NOT NULL,\n  ok INT\n)")


def _enum_values(sql, pattern):
    match = re.search(pattern, sql, re.S)
    assert match, pattern
    return tuple(re.findall(r"'([a-z_]+)'", match.group(1)))


def test_review_migration_enums_match_the_python_rules():
    from otd.rbac import ROLES
    from otd.review import STATUSES
    sql = (MIGRATIONS / "0005_review_chain.sql").read_text(encoding="utf-8")
    assert set(_enum_values(sql, r"MODIFY role ENUM\((.*?)\)")) == set(ROLES)
    assert _enum_values(sql, r"review_status\s+ENUM\((.*?)\)") == STATUSES
    assert _enum_values(sql, r"from_status\s+ENUM\((.*?)\)") == STATUSES
    assert _enum_values(sql, r"to_status\s+ENUM\((.*?)\)") == STATUSES
