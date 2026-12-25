"""SQLite database manager with transactions and retention controls."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from gdfo.db.migrations import apply_migrations


class ForensicsDatabase:
    """Normalized SQLite database wrapper for GDFO — Global Digital Forensics & Observation."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        existed_before = str(self.db_path) != ":memory:" and self.db_path.exists()
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA journal_mode = WAL;")
        if existed_before:
            self._backup_before_v9_cleanup()
        apply_migrations(self._conn)

    def _backup_before_v9_cleanup(self) -> None:
        """Create a pre-cleanup backup before Migration v9 drops obsolete tables."""
        try:
            has_mig = self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
            ).fetchone()
            if not has_mig:
                return
            v9_done = self._conn.execute(
                "SELECT 1 FROM schema_migrations WHERE version = 9"
            ).fetchone()
            if v9_done:
                return
            bak_path = self.db_path.with_suffix(".pre_v9_cleanup.bak")
            if not bak_path.exists():
                self.backup_to(bak_path)
        except Exception:
            pass

    @property
    def connection(self) -> sqlite3.Connection:
        return self._conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Context manager for explicit ACID transactions."""
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        with self.transaction():
            return self._conn.execute(sql, params)

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    def insert_event(
        self,
        event_id: str,
        project_id: str | None,
        session_id: str | None,
        utc_timestamp: str,
        local_timestamp: str,
        ist_timestamp: str,
        event_source: str,
        event_type: str,
        confidence_status: str,
        summary: str,
        payload: dict[str, Any] | None = None,
        evidence_id: str | None = None,
        is_demo: bool = False,
    ) -> None:
        with self.transaction():
            self._conn.execute(
                """
                INSERT INTO events (
                    event_id, project_id, session_id, utc_timestamp, local_timestamp,
                    ist_timestamp, event_source, event_type, confidence_status,
                    summary, payload_json, evidence_id, is_demo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    project_id,
                    session_id,
                    utc_timestamp,
                    local_timestamp,
                    ist_timestamp,
                    event_source,
                    event_type,
                    confidence_status,
                    summary,
                    json.dumps(payload or {}, ensure_ascii=False),
                    evidence_id,
                    int(is_demo),
                ),
            )

    def cleanup_older_than(self, retention_days: int) -> int:
        """Delete rows older than retention_days, children before parents (respects FKs)."""
        if retention_days <= 0:
            return 0
        cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()
        deleted = 0
        with self.transaction():
            for table, col in [
                ("keyboard_events", "utc_timestamp"),
                ("keyboard_stats", "window_start_utc"),
                ("application_usage", "start_utc"),
                ("events", "utc_timestamp"),
                ("file_changes", "utc_timestamp"),
            ]:
                cur = self._conn.execute(f"DELETE FROM {table} WHERE {col} < ?", (cutoff,))
                deleted += cur.rowcount
            cur = self._conn.execute(
                "DELETE FROM sessions WHERE state != 'ACTIVE' AND COALESCE(stop_utc, start_utc) < ?",
                (cutoff,),
            )
            deleted += cur.rowcount
        return deleted

    def apply_retention_policy(self, retention_days: int) -> int:
        """Delete transient telemetry older than retention_days. Returns deleted row count."""
        return self.cleanup_older_than(retention_days)

    def clear_history(self) -> int:
        """Clear all recorded sessions, events, keyboard stats, and activity history."""
        deleted = 0
        tables = (
            "reports",
            "document_text_events",
            "document_snapshots",
            "file_changes",
            "keyboard_events",
            "keyboard_stats",
            "application_usage",
            "events",
            "evidence_sources",
            "sessions",
        )
        with self.transaction():
            for table in tables:
                cur = self._conn.execute(f"DELETE FROM {table}")
                deleted += cur.rowcount
        return deleted

    def backup_to(self, dest_path: Path | str) -> Path:
        """Create a consistent SQLite online backup at dest_path."""
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            dst_conn = sqlite3.connect(str(dest))
            try:
                self._conn.backup(dst_conn)
            finally:
                dst_conn.close()
        return dest

    def restore_from(self, src_path: Path | str) -> None:
        """Restore database contents from a SQLite backup file."""
        src = Path(src_path)
        if not src.exists():
            raise FileNotFoundError(f"Backup file not found: {src}")
        with self._lock:
            src_conn = sqlite3.connect(str(src))
            try:
                src_conn.backup(self._conn)
            finally:
                src_conn.close()
