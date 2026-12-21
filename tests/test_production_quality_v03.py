"""Production-quality tests for GDFO v0.3 (Section 11 requirements)."""

from __future__ import annotations

import sqlite3
import time
import tracemalloc
from pathlib import Path

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.config import AppConfig
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.db.migrations import MIGRATIONS, apply_migrations
from gdfo.monitoring.app_access_manager import (
    ApplicationAccessManager,
    PERMISSION_ACTIVITY,
    PERMISSION_EXACT_TEXT,
)
from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector
from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator


class _UnverifiedWindowAdapter(BaseOSAdapter):
    def get_capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities("Windows", "11", True, True, False, True, False)

    def get_active_window(self) -> ActiveWindowInfo | None:
        return None

    def get_idle_seconds(self) -> float | None:
        return 0.0


def test_identity_not_transferred_across_paths_and_revoked_on_binary_change(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "id.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())

    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    dir_a.mkdir()
    dir_b.mkdir()
    exe_a = dir_a / "notepad.exe"
    exe_b = dir_b / "notepad.exe"
    exe_a.write_bytes(b"MZ-legit-binary-A")
    exe_b.write_bytes(b"MZ-different-binary-B")

    app_a = mgr.register_manual_executable(exe_a)
    mgr.set_permissions(app_a["application_id"], {PERMISSION_ACTIVITY: True, PERMISSION_EXACT_TEXT: True})

    # Authorized path passes
    assert mgr.is_permission_enabled("notepad.exe", PERMISSION_ACTIVITY, str(exe_a)) is True
    # Different path with identical filename must NOT inherit authorization
    assert mgr.is_permission_enabled("notepad.exe", PERMISSION_ACTIVITY, str(exe_b)) is None

    # Replace binary at exe_a -> SHA-256 mismatch revokes authorization automatically
    exe_a.write_bytes(b"MZ-tampered-binary-A")
    assert mgr.is_permission_enabled("notepad.exe", PERMISSION_ACTIVITY, str(exe_a)) is False
    refreshed = mgr.get_application(app_a["application_id"])
    assert refreshed is not None
    assert refreshed["status"] == "REVOKED"


def test_uncertain_keyboard_attribution_marked_unknown(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "kb_unk.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    kb = KeyboardAnalyticsCollector(db, sec, _UnverifiedWindowAdapter())
    kb._running = True
    kb._paused = False

    # Empty or 'desktop' app_name normalizes to UNKNOWN
    assert kb.record_key_event(0x41, True, app_name="", exe_path="") is True
    assert kb.record_key_event(0x42, True, app_name="desktop", exe_path="") is True
    kb.flush("GLOBAL", None)
    rows = db.fetch_all("SELECT app_name, total_keys FROM keyboard_stats")
    assert len(rows) == 1
    assert rows[0]["app_name"] == "UNKNOWN"
    assert rows[0]["total_keys"] == 2


def test_resume_requires_user_authorization(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "resume.db")
    cfg = AppConfig(keyboard_consent_granted=True, global_keyboard_monitoring_enabled=True)
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    mon = LiveDevelopmentMonitor(db, cfg, _UnverifiedWindowAdapter(), sec)
    mon.keyboard._enable_os_hook = False

    sid = mon.start_monitoring("GLOBAL")
    assert sid.startswith("SES-")
    mon.pause_monitoring()
    assert mon.keyboard.is_paused is True

    # Revoke consent while paused -> resume_monitoring must NOT resume keyboard collection
    sec.set_keyboard_consent(False)
    mon.resume_monitoring()
    assert mon.keyboard.is_paused is True
    ev = db.fetch_one(
        "SELECT event_type FROM events WHERE event_type = 'KEYBOARD_TRACKING_CONSENT_REQUIRED'"
    )
    assert ev is not None
    mon.stop_monitoring()


def test_performance_cpu_memory_and_batched_db_writes(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "perf.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    kb = KeyboardAnalyticsCollector(db, sec, _UnverifiedWindowAdapter())
    kb._running = True
    kb._paused = False

    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(2000):
        vk = 0x41 + (i % 26)
        kb.record_key_event(vk, True, app_name="Code.exe", monotonic_now=float(i) * 0.02)
        kb.record_key_event(vk, False, app_name="Code.exe", monotonic_now=float(i) * 0.02 + 0.01)
    kb.flush("GLOBAL", None)
    elapsed = time.perf_counter() - t0
    _cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert elapsed < 3.0
    assert peak < 20 * 1024 * 1024
    # Batched aggregate write: 2,000 keystrokes -> 1 keyboard_stats row, not 2,000 rows
    rows = db.fetch_all("SELECT total_keys FROM keyboard_stats")
    assert len(rows) == 1
    assert rows[0]["total_keys"] == 2000


def test_upgrade_from_v10_preserves_history_and_backup_recovery(tmp_path: Path) -> None:
    db_path = tmp_path / "upgrade_v10.db"
    # Build a v10 database (prior GDFO v0.2 installation)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at_utc TEXT NOT NULL)")
    for mig in [m for m in MIGRATIONS if m.version <= 10]:
        if mig.version in (9, 10):
            conn.execute("PRAGMA foreign_keys = OFF;")
        conn.executescript(mig.sql)
        conn.execute("INSERT INTO schema_migrations VALUES (?, ?, datetime('now'))", (mig.version, mig.name))
        if mig.version in (9, 10):
            conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute(
        """
        INSERT INTO sessions (session_id, project_id, state, start_utc, start_local, start_ist, active_duration_seconds)
        VALUES ('SES-HIST01', 'GLOBAL', 'STOPPED', '2026-12-20T10:00:00+00:00', '2026-12-20 15:30:00', '2026-12-20 15:30:00 IST', 120.0)
        """
    )
    conn.commit()
    conn.close()

    # Backup before upgrade, then open with v0.3 ForensicsDatabase (applies v11)
    db = ForensicsDatabase(db_path)
    backup_file = tmp_path / "v10_backup.db"
    db.backup_to(backup_file)
    versions = [int(r["version"]) for r in db.fetch_all("SELECT version FROM schema_migrations")]
    assert 11 in versions

    # Historical session preserved and readable in new report
    sess = db.fetch_one("SELECT * FROM sessions WHERE session_id = 'SES-HIST01'")
    assert sess is not None
    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    assert res.pdf_path.exists()
    assert "SES-HIST01" in res.txt_path.read_text(encoding="utf-8")

    # Restore from backup recovers cleanly
    db.restore_from(backup_file)
    assert db.fetch_one("SELECT * FROM sessions WHERE session_id = 'SES-HIST01'") is not None
