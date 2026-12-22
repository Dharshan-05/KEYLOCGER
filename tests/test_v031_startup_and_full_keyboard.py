"""Regression tests for GDFO v0.3.1 startup error handling and Track Full Keyboard."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.config import AppConfig
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.main import main as cli_main
from gdfo.monitoring.app_access_manager import PERMISSION_KEYBOARD
from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor
from gdfo.ui.app_access_page import ApplicationAuthorizationDialog


class _StubAdapter(BaseOSAdapter):
    def get_capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities("Windows", "11", True, True, True, True, False)

    def get_active_window(self) -> ActiveWindowInfo | None:
        return None

    def get_idle_seconds(self) -> float | None:
        return 0.0


def test_startup_handles_broken_config_gracefully(tmp_path: Path) -> None:
    bad_cfg = tmp_path / "broken.json"
    bad_cfg.write_text("{invalid json", encoding="utf-8")
    rc = cli_main(["--config", str(bad_cfg), "--headless-check"])
    assert rc == 1


def test_track_full_keyboard_per_app_filtering_and_all_categories(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "full_kb.db")
    cfg = AppConfig(
        keyboard_consent_granted=True,
        global_keyboard_monitoring_enabled=False,
    )
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    mon = LiveDevelopmentMonitor(db, cfg, _StubAdapter(), sec)
    mon.keyboard.enable_os_hook = False

    exe_auth = tmp_path / "Code.exe"
    exe_unauth = tmp_path / "custom_unauth_tool.exe"
    exe_auth.write_bytes(b"MZ-code")
    exe_unauth.write_bytes(b"MZ-unauth")

    app_auth = mon.app_access.register_manual_executable(exe_auth)
    mon.app_access.register_manual_executable(exe_unauth)
    mon.app_access.set_permissions(app_auth["application_id"], {PERMISSION_KEYBOARD: True})

    sid = mon.start_monitoring("GLOBAL")
    assert mon.keyboard.is_running is True

    # Keystrokes in unauthorized app are NOT recorded when global mode is False
    assert mon.keyboard.record_key_event(0x41, True, "custom_unauth_tool.exe", exe_path=str(exe_unauth)) is False

    # Keystrokes across all physical categories in authorized app ARE recorded
    vks = [
        (0x41, False),  # A
        (0x31, False),  # 1
        (0x70, False),  # F1
        (0x2C, False),  # Print Screen
        (0x91, False),  # Scroll Lock
        (0x13, False),  # Pause
        (0x24, True),   # Home (Navigation)
        (0x26, True),   # Up (Arrow)
        (0x61, False),  # Numpad 1
        (0xA0, False),  # LShift
    ]
    for vk, ext in vks:
        assert mon.keyboard.record_key_event(vk, True, "Code.exe", exe_path=str(exe_auth), is_extended=ext) is True
        assert mon.keyboard.record_key_event(vk, False, "Code.exe", exe_path=str(exe_auth), is_extended=ext) is True

    # Revoking permission stops tracking for Code.exe immediately
    mon.app_access.revoke_application(app_auth["application_id"])
    assert mon.keyboard.record_key_event(0x42, True, "Code.exe", exe_path=str(exe_auth)) is False

    mon.stop_monitoring()
    rows = db.fetch_all("SELECT total_keys FROM keyboard_stats WHERE app_name = 'Code.exe'")
    assert sum(int(r["total_keys"]) for r in rows) == len(vks)


def test_ui_exposes_track_full_keyboard_option(tmp_path: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _ = QApplication.instance() or QApplication(sys.argv)
    db = ForensicsDatabase(tmp_path / "ui_kb.db")
    cfg = AppConfig()
    sec = SecurityPrivacyManager()
    mon = LiveDevelopmentMonitor(db, cfg, _StubAdapter(), sec)
    exe = tmp_path / "Code.exe"
    exe.write_bytes(b"MZ-code")
    app = mon.app_access.register_manual_executable(exe)

    dlg = ApplicationAuthorizationDialog(app, mon.app_access)
    assert "Track Full Keyboard" in dlg.chk_keyboard.text()
    assert "Application Activity Tracking" in dlg.chk_activity.text()


def test_auto_start_monitoring_on_launch_config_persistence(tmp_path: Path) -> None:
    cfg_path = tmp_path / "auto_cfg.json"
    cfg = AppConfig(
        keyboard_consent_granted=True,
        auto_start_monitoring_on_launch=True,
    )
    cfg.save(cfg_path)
    loaded = AppConfig.load(cfg_path)
    assert loaded.keyboard_consent_granted is True
    assert loaded.auto_start_monitoring_on_launch is True
