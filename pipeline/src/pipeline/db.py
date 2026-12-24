"""Helpers de conexión SQLite en modo WAL y migraciones."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def open_db(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.execute("PRAGMA cache_size = -32000;")
    return conn


def ensure_migrated(conn: sqlite3.Connection, migrations_dir: str | Path) -> list[str]:
    mig_dir = Path(migrations_dir)
    if not mig_dir.exists():
        # Fallback for container layout
        alt = Path("/app/db/migrations")
        if alt.exists():
            mig_dir = alt
        else:
            raise FileNotFoundError(f"Migrations directory not found: {mig_dir}")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )
        """
    )
    applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    newly: list[str] = []
    for sql_file in sorted(mig_dir.glob("*.sql")):
        if sql_file.name in applied:
            continue
        conn.executescript(sql_file.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (sql_file.name,))
        newly.append(sql_file.name)
    return newly
