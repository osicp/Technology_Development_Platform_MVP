"""Minimal SQL migration runner.

Files live in db/migrations/ as NNNN_name.sql. Statements are separated by a line
containing only `-- @@` (so trigger bodies keep their semicolons). Each applied file
is recorded with a checksum; edited or missing files are detected. Placeholders like
{{APP_USER}} are filled from validated values. Run with the MySQL root credentials:
    python -m otd.migrate
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

SEPARATOR = "-- @@"
_FILE_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
_PLACEHOLDER_RE = re.compile(r"\{\{([A-Z_]+)\}\}")
_SAFE_VALUE_RE = re.compile(r"[A-Za-z0-9_]+")


class MigrationError(Exception):
    pass


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    sql: str
    checksum: str


def checksum(sql: str) -> str:
    return hashlib.sha256(sql.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def split_statements(sql: str) -> list:
    statements, current = [], []
    for line in sql.replace("\r\n", "\n").split("\n"):
        if line.strip() == SEPARATOR:
            statements.append("\n".join(current).strip())
            current = []
        else:
            current.append(line)
    statements.append("\n".join(current).strip())
    return [s for s in statements if s]


def render(sql: str, values: Mapping[str, str]) -> str:
    for key, value in values.items():
        if not isinstance(value, str) or not _SAFE_VALUE_RE.fullmatch(value):
            raise MigrationError(f"unsafe value for placeholder {key}")

    def _sub(match):
        name = match.group(1)
        if name not in values:
            raise MigrationError(f"unknown placeholder {{{{{name}}}}}")
        return values[name]

    return _PLACEHOLDER_RE.sub(_sub, sql)


def discover_migrations(directory) -> list:
    path = Path(directory)
    if not path.is_dir():
        raise MigrationError(f"migrations directory not found: {path}")
    found = {}
    for file in sorted(path.iterdir()):
        match = _FILE_RE.match(file.name)
        if not match:
            continue
        version, name = match.groups()
        if version in found:
            raise MigrationError(f"duplicate migration version {version}")
        sql = file.read_text(encoding="utf-8")
        found[version] = Migration(version, name, sql, checksum(sql))
    return [found[v] for v in sorted(found)]


def plan(applied: Mapping[str, str], available: Sequence[Migration]) -> list:
    by_version = {m.version: m for m in available}
    for version, applied_checksum in applied.items():
        if version not in by_version:
            raise MigrationError(f"applied migration {version} is missing from the migration files")
        if by_version[version].checksum != applied_checksum:
            raise MigrationError(f"checksum mismatch for applied migration {version} (file was edited)")
    pending = [m for m in sorted(available, key=lambda m: m.version) if m.version not in applied]
    if applied and pending and pending[0].version < max(applied):
        raise MigrationError("migration is out of order: a new file sorts before an applied one")
    return pending


def migration_values(settings) -> dict:
    return {
        "APP_USER": settings.db_params("app")["user"],
        "SYNC_USER": settings.db_params("sync")["user"],
        "VAULT_USER": settings.db_params("vault")["user"],
        "CORE_DB": settings.mysql_database,
    }


_ENSURE_TABLE = (
    "CREATE TABLE IF NOT EXISTS schema_migration ("
    "version CHAR(4) NOT NULL PRIMARY KEY, name VARCHAR(100) NOT NULL, checksum CHAR(64) NOT NULL, "
    "applied_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)) ENGINE=InnoDB"
)


def apply_pending(conn, directory, values: Mapping[str, str]) -> list:
    """Apply pending migrations in order; returns the versions applied."""
    available = discover_migrations(directory)
    with conn.cursor() as cur:
        cur.execute(_ENSURE_TABLE)
        cur.execute("SELECT version, checksum FROM schema_migration")
        applied = {row[0]: row[1] for row in cur.fetchall()}
    done = []
    for migration in plan(applied, available):
        statements = split_statements(render(migration.sql, values))
        with conn.cursor() as cur:
            for statement in statements:
                cur.execute(statement)
            cur.execute(
                "INSERT INTO schema_migration (version, name, checksum) VALUES (%s, %s, %s)",
                (migration.version, migration.name, migration.checksum),
            )
        conn.commit()
        done.append(migration.version)
    return done


def main() -> None:  # pragma: no cover - exercised by hand and by integration tests
    import os

    from otd.config import Settings
    from otd.db import connect

    settings = Settings.from_env(os.environ)
    directory = Path(__file__).resolve().parents[2] / "db" / "migrations"
    conn = connect(settings, "admin")
    try:
        applied = apply_pending(conn, directory, migration_values(settings))
    finally:
        conn.close()
    print("applied:", ", ".join(applied) if applied else "nothing to do")


if __name__ == "__main__":  # pragma: no cover
    main()
