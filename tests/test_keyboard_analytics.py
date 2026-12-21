"""System-wide consent-based aggregate keyboard analytics and credential suspension tests."""

from __future__ import annotations

import json

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector


class _MockWinAdapter(BaseOSAdapter):
    def get_capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            os_name="Windows",
            os_version="11",
            foreground_window_tracking=True,
            idle_time_detection=True,
            consented_keyboard_hook=True,
            filesystem_watching=True,
            git_cli_available=True,
        )

    def get_active_window(self) -> ActiveWindowInfo | None:
        return ActiveWindowInfo("Code.exe", "player.py", 1234)

    def get_idle_seconds(self) -> float | None:
        return 0.0


def test_system_wide_tracking_and_credential_suspension(tmp_path):
    db = ForensicsDatabase(tmp_path / "kb.db")
    sec = SecurityPrivacyManager(approved_dev_apps=["Code.exe"])
    kb = KeyboardAnalyticsCollector(db=db, security=sec, os_adapter=_MockWinAdapter(), enable_os_hook=False)

    # Without consent, start must fail
    ok, _ = kb.start()
    assert ok is False

    # Grant consent and start
    sec.set_keyboard_consent(True)
    ok, msg = kb.start()
    assert ok is True
    assert msg == "SYSTEM-WIDE KEYBOARD TRACKING ACTIVE"

    # System-wide: ordinary desktop apps (chrome.exe, Cursor.exe, etc.) ARE tracked
    assert kb.record_key_event(0x42, True, "chrome.exe", window_title="Docs - Google Chrome", monotonic_now=1.0) is True
    assert kb.record_key_event(0x42, False, "chrome.exe", window_title="Docs - Google Chrome", monotonic_now=1.05) is True

    # Credential / sensitive contexts MUST be suspended automatically
    assert kb.record_key_event(0x50, True, "1Password.exe", window_title="Unlock Vault", monotonic_now=2.0) is False
    assert kb.get_live_metrics()["suspended_sensitive"] is True
    assert kb.record_key_event(0x50, True, "chrome.exe", window_title="Sign in - Password", monotonic_now=3.0) is False

    # Approved/ordinary dev app: press & release 'A', then Ctrl+C
    assert kb.record_key_event(0x41, True, "Code.exe", window_title="main.py", monotonic_now=10.0) is True
    assert kb.record_key_event(0x41, False, "Code.exe", window_title="main.py", monotonic_now=10.08) is True
    assert kb.record_key_event(0x11, True, "Code.exe", window_title="main.py", monotonic_now=11.0) is True  # CTRL down
    assert kb.record_key_event(0x43, True, "Code.exe", window_title="main.py", monotonic_now=11.02) is True  # C down
    assert kb.record_key_event(0x43, False, "Code.exe", window_title="main.py", monotonic_now=11.05) is True
    assert kb.record_key_event(0x11, False, "Code.exe", window_title="main.py", monotonic_now=11.10) is True

    live = kb.get_live_metrics()
    assert live["total_keys"] == 4
    assert live["modifier_counts"]["CTRL"] == 1
    assert live["shortcut_counts"]["COPY"] == 1

    stat_ids = kb.stop()
    assert len(stat_ids) == 2  # chrome.exe + Code.exe

    rows = db.fetch_all("SELECT * FROM keyboard_stats ORDER BY app_name ASC")
    assert len(rows) == 2
    assert kb.get_live_heatmap_snapshot().get("A") == 1
    assert kb.get_live_heatmap_snapshot().get("B") == 1
    db.close()
