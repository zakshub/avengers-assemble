"""SQLite 3 WAL database connection manager, migration runner, and snapshot backup."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from avengers.models import utc_now_iso
from avengers.storage.migrations import MIGRATIONS


class Database:
    """Durable SQLite WAL database wrapper with strict integrity pragmas."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = self._open_connection()

    def _open_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 10000;")
        if str(self.path) != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = FULL;")
        return conn

    @property
    def connection(self) -> sqlite3.Connection:
        return self._conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Execute statements atomically; roll back on any failure."""
        if self._conn.in_transaction:
            yield self._conn
            return
        try:
            self._conn.execute("BEGIN IMMEDIATE;")
            yield self._conn
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    def migrate(self) -> list[int]:
        """Apply any unapplied SQL migrations in ascending version order."""
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()
        applied = {
            int(row["version"])
            for row in self._conn.execute("SELECT version FROM schema_migrations;").fetchall()
        }
        newly_applied: list[int] = []
        for version, name, sql in MIGRATIONS:
            if version in applied:
                continue
            self._conn.executescript(sql)
            self._conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?);",
                (version, name, utc_now_iso()),
            )
            self._conn.commit()
            newly_applied.append(version)
        return newly_applied

    def schema_version(self) -> int:
        row = self._conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations;"
        ).fetchone()
        return int(row["v"]) if row is not None else 0

    def backup_to(self, target_path: str | Path) -> Path:
        """Create a consistent SQLite hot backup snapshot."""
        dst = Path(target_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(dst)) as dst_conn:
            self._conn.backup(dst_conn)
        return dst

    def close(self) -> None:
        self._conn.close()
