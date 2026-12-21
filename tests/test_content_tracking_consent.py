"""Tests for user-confirmed, app-scoped document content tracking."""

from __future__ import annotations

from pathlib import Path

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.config import AppConfig
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.file_monitor import _ProjectFileHandler
from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor
from gdfo.monitoring.text_recorder import AuthorizedTextRecorder


class _StubOSAdapter(BaseOSAdapter):
    def __init__(self, app_name: str = "notepad.exe") -> None:
        self.app_name = app_name

    def get_capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            os_name="Windows",
            os_version="11",
            foreground_window_tracking=True,
            idle_time_detection=True,
            consented_keyboard_hook=False,
            filesystem_watching=True,
            git_cli_available=False,
        )

    def get_active_window(self) -> ActiveWindowInfo | None:
        return ActiveWindowInfo(
            process_name=self.app_name,
            window_title_redacted="notes.txt - Notepad",
            pid=1234,
            exe_path=f"C:/Windows/{self.app_name}",
        )

    def get_idle_seconds(self) -> float | None:
        return 0.0

    def is_keyboard_hook_supported(self) -> bool:
        return False


def test_config_persists_content_tracking_settings(tmp_path: Path) -> None:
    cfg_path = tmp_path / "cfg.json"
    cfg = AppConfig(
        watched_roots=[str(tmp_path)],
        content_tracking_consent_granted=True,
        content_tracking_apps=["notepad.exe", "Code.exe"],
    )
    cfg.save(cfg_path)

    loaded = AppConfig.load(cfg_path)
    assert loaded.content_tracking_consent_granted is True
    assert loaded.content_tracking_apps == ["notepad.exe", "Code.exe"]


def test_live_monitor_content_tracking_permission_checks(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "test.db")
    cfg = AppConfig(
        watched_roots=[str(tmp_path)],
        content_tracking_consent_granted=False,
        content_tracking_apps=["notepad.exe", "Code.exe"],
    )
    sec = SecurityPrivacyManager(cfg.approved_dev_apps)
    mon = LiveDevelopmentMonitor(db, cfg, _StubOSAdapter("notepad.exe"), sec)

    # Consent not granted -> always False
    assert mon.is_content_tracking_allowed("notepad.exe") is False

    # Consent granted -> only selected, non-excluded apps return True
    cfg.content_tracking_consent_granted = True
    assert mon.is_content_tracking_allowed("notepad.exe") is True
    assert mon.is_content_tracking_allowed("NOTEPAD.EXE") is True
    assert mon.is_content_tracking_allowed("chrome.exe") is False
    assert mon.is_content_tracking_allowed("1password.exe") is False


def test_watched_folder_records_exact_diff_only_for_selected_app_with_consent(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "test.db")
    watch_dir = tmp_path / "workspace"
    watch_dir.mkdir()
    doc_file = watch_dir / "notes.txt"

    cfg = AppConfig(
        watched_roots=[str(watch_dir)],
        content_tracking_consent_granted=False,
        content_tracking_apps=["notepad.exe"],
    )
    sec = SecurityPrivacyManager(cfg.approved_dev_apps)
    adapter = _StubOSAdapter("chrome.exe")
    mon = LiveDevelopmentMonitor(db, cfg, adapter, sec)
    sess_id = mon.session_manager.start_session("GLOBAL")
    text_rec = AuthorizedTextRecorder(db, sec, authorized_roots=[watch_dir])

    handler = _ProjectFileHandler(
        db=db,
        project_id="GLOBAL",
        project_root=watch_dir,
        get_session_id=lambda: sess_id,
        get_active_app=mon.get_current_foreground_app,
        is_content_tracking_allowed=mon.is_content_tracking_allowed,
        text_recorder=text_rec,
    )

    # 1. Consent False -> file change recorded, but NO content snapshot or exact text diff
    doc_file.write_text("Secret draft without consent", encoding="utf-8")
    handler._record("CREATED", doc_file)
    assert db.fetch_all("SELECT * FROM document_text_events") == []
    assert db.fetch_all("SELECT * FROM document_snapshots") == []

    # 2. Consent True, but active app is chrome.exe (not selected) -> still NO content recorded
    cfg.content_tracking_consent_granted = True
    doc_file.write_text("Typed while chrome active", encoding="utf-8")
    handler._record("MODIFIED", doc_file)
    assert db.fetch_all("SELECT * FROM document_text_events") == []

    # 3. Consent True, active app is notepad.exe (selected) -> exact text diff recorded!
    handler._last_event_mono.clear()
    adapter.app_name = "notepad.exe"
    doc_file.write_text("Hello Dharshan!", encoding="utf-8")
    handler._record("MODIFIED", doc_file)

    events = text_rec.get_document_events(file_path=str(doc_file.resolve()))
    assert len(events) == 1
    assert events[0]["editor_name"] == "notepad.exe"
    assert events[0]["after_text"] == "Hello Dharshan!"
    assert events[0]["inserted_text"] == "Hello Dharshan!"

    # 4. Subsequent edit records incremental diff
    handler._last_event_mono.clear()
    doc_file.write_text("Hello Dharshan! Welcome.", encoding="utf-8")
    handler._record("MODIFIED", doc_file)
    events = text_rec.get_document_events(file_path=str(doc_file.resolve()))
    assert len(events) == 2
    assert events[1]["before_text"] == "Hello Dharshan!"
    assert events[1]["after_text"] == "Hello Dharshan! Welcome."
    assert events[1]["inserted_text"] == " Welcome."


def test_settings_discovers_all_running_and_observed_apps(tmp_path: Path) -> None:
    from PySide6.QtWidgets import QApplication
    from gdfo.ui.main_window import ForensicsMainWindow

    app = QApplication.instance() or QApplication([])
    db = ForensicsDatabase(tmp_path / "ui.db")
    db.execute(
        """
        INSERT INTO application_usage (
            usage_id, project_id, session_id, app_name, window_title_redacted,
            start_utc, end_utc, duration_seconds, confidence_status, is_demo
        ) VALUES ('APP-1', 'GLOBAL', NULL, 'brave.exe', 'Browser', '2026-12-21T10:00:00+00:00', NULL, 5.0, 'VERIFIED', 0)
        """
    )
    cfg = AppConfig(database_path=str(tmp_path / "ui.db"), watched_roots=[str(tmp_path)])
    win = ForensicsMainWindow(cfg, db)
    try:
        discovered = win._discover_available_apps()
        low = {a.lower() for a in discovered}
        assert "brave.exe" in low
        assert "notepad.exe" in low
        assert "1password.exe" not in low
        assert win.set_apps_list.count() >= len(discovered)
    finally:
        win.close()
