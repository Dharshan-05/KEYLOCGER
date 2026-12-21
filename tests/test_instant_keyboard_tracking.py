"""End-to-end verification of instant global keyboard tracking on START MONITORING."""

from __future__ import annotations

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
    db.close()

    # Reopen DB & verify persistence + PDF report generation
    db2 = ForensicsDatabase(db_path)
    kb_rows = db2.fetch_all("SELECT * FROM keyboard_stats")
    assert sum(int(r["total_keys"]) for r in kb_rows) == 5

    res = ConsolidatedPDFGenerator(db2).generate_report(output_dir=tmp_path / "reports")
    assert res.pdf_path.exists()
    assert res.section_count == 14
    assert "COPY" in res.markdown_path.read_text(encoding="utf-8")
    db2.close()
