"""End-to-end verification of instant global keyboard tracking on START MONITORING."""

from __future__ import annotations

import sqlite3

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.config import AppConfig
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator


class _DummyAdapter(BaseOSAdapter):
    def __init__(self) -> None:
        self.active_app = "Code.exe"

    def get_capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities("Windows", "11", True, True, True, True, True)

    def get_active_window(self) -> ActiveWindowInfo | None:
        return ActiveWindowInfo(self.active_app, "workspace", 1234)

    def get_idle_seconds(self) -> float | None:
        return 0.0


def test_poll_loop_keeps_running_after_database_error(tmp_path, monkeypatch, caplog):
    db = ForensicsDatabase(tmp_path / "poll_error.db")
    cfg = AppConfig()
    monitor = LiveDevelopmentMonitor(db, cfg, _DummyAdapter(), SecurityPrivacyManager())
    monitor.session_manager.start_session(project_id=None)
    calls = []

    def fail_app_switch(*_args):
        calls.append("failed")
        raise sqlite3.IntegrityError("simulated foreign key failure")

    class StopAfterOnePoll:
        stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, _seconds):
            self.stopped = True

    monkeypatch.setattr(monitor, "_track_app_switch", fail_app_switch)
    monitor._stop_event = StopAfterOnePoll()
    monitor._poll_loop()

    assert calls == ["failed"]
    assert "polling iteration failed" in caplog.text.lower()
    monitor.session_manager.stop_session()


def test_keyboard_consumer_continues_after_database_error(tmp_path, monkeypatch, caplog):
    db = ForensicsDatabase(tmp_path / "consumer_error.db")
    cfg = AppConfig()
    monitor = LiveDevelopmentMonitor(db, cfg, _DummyAdapter(), SecurityPrivacyManager())
    keyboard = monitor.keyboard
    keyboard._running = True
    monkeypatch.setattr(keyboard, "_resolve_foreground_context", lambda _ts: ("Code.exe", "", 1, ""))
    recorded = []
    attempts = []

    def record(vk, *_args, **_kwargs):
        if not attempts:
            attempts.append(vk)
            raise sqlite3.IntegrityError("simulated foreign key failure")
        recorded.append(vk)

    monkeypatch.setattr(keyboard, "record_key_event", record)
    keyboard._raw_queue.put((65, False, True, 1.0))
    keyboard._raw_queue.put((66, False, True, 2.0))
    keyboard._raw_queue.put(None)
    keyboard._consumer_loop()

    assert recorded == [66]
    assert "consumer event handling error" in caplog.text.lower()


def test_instant_keyboard_tracking_lifecycle(tmp_path):
    db_path = tmp_path / "instant_kb.db"
    db = ForensicsDatabase(db_path)
    cfg = AppConfig.load()
    cfg.keyboard_consent_granted = True
    cfg.keyboard_enabled = True
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    adapter = _DummyAdapter()

    monitor = LiveDevelopmentMonitor(db, cfg, adapter, sec)
    monitor.keyboard._enable_os_hook = False

    session_id = monitor.start_monitoring()
    assert monitor.keyboard.is_running is True

    # Simulate physical key metadata across two applications
    monitor.keyboard.record_key_event(0x41, True, "Code.exe", monotonic_now=1.0)
    monitor.keyboard.record_key_event(0x41, False, "Code.exe", monotonic_now=1.05)
    monitor.keyboard.record_key_event(0x11, True, "Code.exe", monotonic_now=1.2)
    monitor.keyboard.record_key_event(0x43, True, "Code.exe", monotonic_now=1.22)
    monitor.keyboard.record_key_event(0x43, False, "Code.exe", monotonic_now=1.24)
    monitor.keyboard.record_key_event(0x11, False, "Code.exe", monotonic_now=1.26)
    monitor.keyboard.record_key_event(0x0D, True, "chrome.exe", monotonic_now=2.0)
    monitor.keyboard.record_key_event(0x0D, False, "chrome.exe", monotonic_now=2.05)

    metrics = monitor.keyboard.get_live_metrics()
    assert metrics["total_keys"] == 4
    assert metrics["shortcut_counts"].get("COPY") == 1

    # Pause & Resume
    monitor.pause_monitoring()
    assert monitor.keyboard.is_paused is True
    monitor.keyboard.record_key_event(0x42, True, "Code.exe", monotonic_now=3.0)
    assert monitor.keyboard.get_live_metrics()["total_keys"] == 4

    monitor.resume_monitoring()
    assert monitor.keyboard.is_paused is False
    monitor.keyboard.record_key_event(0x42, True, "Code.exe", monotonic_now=4.0)
    monitor.keyboard.record_key_event(0x42, False, "Code.exe", monotonic_now=4.05)
    assert monitor.keyboard.get_live_metrics()["total_keys"] == 5

    # Stop & persist
    stopped = monitor.stop_monitoring()
    assert stopped == session_id
    assert monitor.stop_monitoring() is None
    assert db.fetch_one("SELECT COUNT(*) AS c FROM events WHERE event_type = 'SESSION_STOP'")["c"] == 1
    db.close()

    # Reopen DB & verify persistence + PDF report generation
    db2 = ForensicsDatabase(db_path)
    kb_rows = db2.fetch_all("SELECT * FROM keyboard_stats")
    assert sum(int(r["total_keys"]) for r in kb_rows) == 5

    res = ConsolidatedPDFGenerator(db2).generate_report(output_dir=tmp_path / "reports")
    assert res.pdf_path.exists()
    assert res.section_count == 11
    assert "COPY" in res.markdown_path.read_text(encoding="utf-8")
    db2.close()
