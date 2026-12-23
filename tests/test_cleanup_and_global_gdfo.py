"""Verification tests for GDFO feature removal, clean identity, and global monitoring."""

from __future__ import annotations

import importlib
import os
import subprocess
import sys

import pytest
from PySide6.QtWidgets import QApplication

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.config import AppConfig
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.main import main as cli_main
from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor
from gdfo.monitoring.text_recorder import AuthorizedTextRecorder
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator
from gdfo.ui.main_window import NAV_ITEMS, ForensicsMainWindow


class _MockWinAdapter(BaseOSAdapter):
    def get_capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities("Windows", "11", True, True, True, True, True)

    def get_active_window(self) -> ActiveWindowInfo | None:
        return ActiveWindowInfo("notepad.exe", "notes.txt", 4321, r"C:\Windows\notepad.exe")

    def get_idle_seconds(self) -> float | None:
        return 0.0


def test_01_gdfo_starts_without_project_registration(tmp_path):
    db_path = tmp_path / "headless.db"
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(f'{{"database_path": "{str(db_path).replace(chr(92), "/")}"}}', encoding="utf-8")
    rc = cli_main(["--config", str(cfg_path), "--headless-check"])
    assert rc == 0
    assert db_path.exists()


def test_02_03_04_05_global_keyboard_app_tracking_and_reports(tmp_path):
    db = ForensicsDatabase(tmp_path / "global.db")
    cfg = AppConfig()
    cfg.keyboard_consent_granted = True
    cfg.keyboard_enabled = True
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)

    monitor = LiveDevelopmentMonitor(db, cfg, _MockWinAdapter(), sec)
    monitor.keyboard._enable_os_hook = False
    sid = monitor.start_monitoring()
    assert sid.startswith("SES-")

    # App switch + keyboard activity
    monitor._track_app_switch("notepad.exe", "notes.txt", 4321, r"C:\Windows\notepad.exe", sid)
    monitor.keyboard.record_key_event(0x41, True, "notepad.exe", monotonic_now=1.0)
    monitor.keyboard.record_key_event(0x41, False, "notepad.exe", monotonic_now=1.05)
    monitor.keyboard.record_key_event(0x42, True, "notepad.exe", monotonic_now=1.10)
    monitor.keyboard.record_key_event(0x42, False, "notepad.exe", monotonic_now=1.15)
    monitor.stop_monitoring()

    apps = db.fetch_all("SELECT * FROM application_usage")
    assert len(apps) >= 1 and apps[0]["app_name"] == "notepad.exe"

    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    assert res.pdf_path.exists()
    assert res.markdown_path.exists()
    assert res.txt_path.exists()
    assert res.overall_health == "HEALTHY"
    md = res.markdown_path.read_text(encoding="utf-8")
    txt = res.txt_path.read_text(encoding="utf-8")
    assert "notepad.exe" in md and "notepad.exe" in txt
    assert "GDFO — Global Digital Forensics & Observation" in md
    db.close()


def test_06_07_08_09_removed_features_inaccessible_in_ui_and_backend():
    removed_modules = [
        "gdfo.discovery.git_manager",
        "gdfo.discovery.git_hook_manager",
        "gdfo.discovery.project_discovery",
        "gdfo.publishing.github_publisher",
        "gdfo.publishing.sync_manager",
        "gdfo.publishing.automation_orchestrator",
        "gdfo.monitoring.terminal_collector",
        "gdfo.monitoring.ai_integration",
        "gdfo.monitoring.build_detector",
        "gdfo.monitoring.engine_integration",
        "gdfo.monitoring.ide_collector",
        "gdfo.analysis.code_diff_analyzer",
        "gdfo.analysis.historical_investigator",
        "gdfo.reporting.report_scheduler",
        "gdfo.reporting.live_report_generator",
    ]
    for mod in removed_modules:
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module(mod)

    assert NAV_ITEMS == [
        "Overview",
        "Live Monitor",
        "Session History",
        "Keyboard Analytics",
        "Application Activity",
        "Application Access Manager",
        "Forensic Reports",
        "Settings",
    ]
    for forbidden in ("Game Projects", "Terminal History", "Code Analysis", "AI Activity", "GitHub Manager", "Historical Investigation"):
        assert forbidden not in NAV_ITEMS

    # Verify --hook-commit CLI flag is removed
    with pytest.raises(SystemExit):
        cli_main(["--hook-commit", "."])


def test_live_history_activity_pages_and_quit_cleanup(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    db = ForensicsDatabase(tmp_path / "live_pages.db")
    win = ForensicsMainWindow(AppConfig(), db)
    monkeypatch.setattr(win.monitor.os_adapter, "get_active_window", lambda: None)
    monkeypatch.setattr(win.monitor.os_adapter, "get_idle_seconds", lambda: 0.0)

    session_id = win.monitor.start_monitoring("GLOBAL")
    assert db.fetch_one("SELECT session_id FROM sessions WHERE session_id = ?", (session_id,))
    win.monitor._track_app_switch("demo.exe", "demo window", 123, "", session_id)

    win.stack.setCurrentIndex(2)
    win._refresh_live_views()
    assert win.sess_tbl.rowCount() == 1
    win.stack.setCurrentIndex(4)
    win._refresh_live_views()
    assert win.app_tbl.rowCount() == 1

    stop_calls = []
    stop_monitoring = win.monitor.stop_monitoring

    def count_stop_calls():
        stop_calls.append(True)
        return stop_monitoring()

    monkeypatch.setattr(win.monitor, "stop_monitoring", count_stop_calls)
    win._quit_application()

    assert len(stop_calls) == 1
    assert db.fetch_one("SELECT state FROM sessions WHERE session_id = ?", (session_id,))["state"] == "STOPPED"
    db.close()
    app.processEvents()


def test_ui_all_8_pages_open_and_clean_branding(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    db = ForensicsDatabase(tmp_path / "ui.db")
    cfg = AppConfig()
    cfg.database_path = str(tmp_path / "ui.db")
    win = ForensicsMainWindow(cfg, db)
    win._refresh_live_views()
    assert win.windowTitle() == "GDFO — Global Digital Forensics & Observation"
    assert win.nav_list.count() == 8
    for idx in range(8):
        win.nav_list.setCurrentRow(idx)
        assert win.stack.currentIndex() == idx
    win._quitting = True
    win.close()
    db.close()
    app.processEvents()
