#!/usr/bin/env python3
"""Aplicador idempotente de migraciones SQL versionadas para SQLite (WAL)."""

from __future__ import annotations

import argparse
import os
import sqlite3
from pathlib import Path


DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "db" / "migrations"


def apply_pragmas(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA foreign_keys = ON;")


def migrate(db_path: str | Path, migrations_dir: str | Path = DEFAULT_MIGRATIONS_DIR) -> list[str]:
    db_file = Path(db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    mig_dir = Path(migrations_dir)

    conn = sqlite3.connect(str(db_file), timeout=10.0)
    try:
        apply_pragmas(conn)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """
        )
        applied = {
            row[0] for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
        newly_applied: list[str] = []
        for sql_file in sorted(mig_dir.glob("*.sql")):
            version = sql_file.name
            if version in applied:
                continue
            sql = sql_file.read_text(encoding="utf-8")
            conn.executescript(sql)
            conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (version,))
            conn.commit()
            newly_applied.append(version)
        return newly_applied
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply SQLite migrations")
    parser.add_argument(
        "--db",
        default=os.environ.get("DB_PATH", "/data/db/repeaters.db"),
        help="Path to SQLite database file",
    )
    parser.add_argument(
        "--migrations",
        default=str(DEFAULT_MIGRATIONS_DIR),
        help="Path to migrations directory",
    )
    args = parser.parse_args()
    applied = migrate(args.db, args.migrations)
    if applied:
        print(f"Applied migrations: {', '.join(applied)}")
    else:
        print("Database already up to date.")


if __name__ == "__main__":
    main()
