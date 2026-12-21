"""Database schema migration v9 and evidence preservation tests."""

from __future__ import annotations

import json
import sqlite3

from gdfo.core.time_utils import now_bundle
from gdfo.db.database import ForensicsDatabase
from gdfo.db.migrations import MIGRATIONS


def test_all_preserved_tables_exist_and_obsolete_dropped(tmp_path):
    db_path = tmp_path / "test.db"
    db = ForensicsDatabase(db_path)
    rows = db.fetch_all("SELECT name FROM sqlite_master WHERE type = 'table'")
    table_names = {r["name"] for r in rows}

    preserved = {
        "schema_migrations",
        "sessions",
        "events",
        "keyboard_stats",
        "keyboard_events",
        "application_usage",
        "file_changes",
        "document_snapshots",
        "document_text_events",
        "evidence_sources",
        "reports",
    }
    obsolete = {
        "projects",
        "repositories",
        "code_diffs",
        "terminal_events",
        "ai_events",
        "build_events",
        "publish_jobs",
        "project_sync_configs",
        "report_generation_logs",
        "git_sync_logs",
        "processed_commits",
    }
    assert preserved.issubset(table_names)
    assert obsolete.isdisjoint(table_names)
    db.close()


def test_v8_to_v9_upgrade_backs_up_and_preserves_keyboard_and_sessions(tmp_path):
    db_path = tmp_path / "legacy_v8.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute(
        "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at_utc TEXT NOT NULL)"
    )
    for mig in MIGRATIONS:
        if mig.version <= 8:
            conn.executescript(mig.sql)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at_utc) VALUES (?, ?, datetime('now'))",
                (mig.version, mig.name),
            )
    ts = now_bundle(include_monotonic=False)
    conn.execute(
        "INSERT INTO projects (project_id, name, root_path, engine, repo_id, report_dir, classification, created_at_utc, updated_at_utc) VALUES (?, ?, ?, ?, NULL, ?, 'CONFIRMED', ?, ?)",
        ("P1", "OldGame", str(tmp_path), "Godot", str(tmp_path / "rep"), ts.utc_timestamp, ts.utc_timestamp),
    )
    conn.execute(
        "INSERT INTO sessions (session_id, project_id, state, start_utc, start_local, start_ist) VALUES (?, ?, 'STOPPED', ?, ?, ?)",
        ("SES-OLD-1", "P1", ts.utc_timestamp, ts.local_timestamp, ts.ist_timestamp),
    )
    conn.execute(
        "INSERT INTO keyboard_stats (stat_id, project_id, session_id, app_name, window_start_utc, window_end_utc, window_ist, total_keys, keys_per_minute, avg_hold_ms, category_counts_json, shortcut_counts_json, heatmap_json, confidence_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("KBS-OLD-1", "P1", "SES-OLD-1", "Code.exe", ts.utc_timestamp, ts.utc_timestamp, ts.ist_timestamp, 42, 60.0, 40.0, json.dumps({"ALPHA": 42}), "{}", json.dumps({"A": 42}), "VERIFIED"),
    )
    conn.commit()
    conn.close()

    # Open with ForensicsDatabase -> triggers backup + v9 cleanup
    db = ForensicsDatabase(db_path)
    bak_path = db_path.with_suffix(".pre_v9_cleanup.bak")
    assert bak_path.exists()

    sess = db.fetch_one("SELECT * FROM sessions WHERE session_id = 'SES-OLD-1'")
    kb = db.fetch_one("SELECT * FROM keyboard_stats WHERE stat_id = 'KBS-OLD-1'")
    assert sess is not None
    assert kb is not None and kb["total_keys"] == 42
    assert db.fetch_one("SELECT name FROM sqlite_master WHERE type='table' AND name='projects'") is None
    db.close()
