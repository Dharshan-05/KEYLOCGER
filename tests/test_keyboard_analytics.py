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


def test_capslock_xor_shift_casing_in_keypen(tmp_path, monkeypatch):
    from pynput.keyboard import Key, KeyCode
    import gdfo.keypen as keypen_mod

    class _FakeListener:
        def __init__(self, on_press=None, on_release=None):
            self.on_press = on_press
            self.on_release = on_release
            self.running = False

        def start(self):
            self.running = True

        def stop(self):
            self.running = False

    clock = [10.0]
    monkeypatch.setattr(keypen_mod, "Listener", _FakeListener)
    monkeypatch.setattr(keypen_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(keypen_mod, "_active_listener", None)
    monkeypatch.setattr(keypen_mod, "_active_log_path", None)

    state = [False, False]
    monkeypatch.setattr(keypen_mod, "_get_windows_lock_states", lambda: (state[0], state[1]))

    log_path = tmp_path / "caps_shift.txt"
    listener = keypen_mod.start_keypen_listener(log_path)
    try:
        # 1. Caps OFF + Shift OFF + a -> "a"
        state[0], state[1] = False, False
        clock[0] += 0.1
        listener.on_press(KeyCode.from_char("a"))
        # 2. Caps OFF + Shift ON + a -> "A"
        state[0], state[1] = False, True
        clock[0] += 0.1
        listener.on_press(KeyCode.from_char("a"))
        # 3. Caps ON + Shift OFF + a -> "A"
        state[0], state[1] = True, False
        clock[0] += 0.1
        listener.on_press(KeyCode.from_char("a"))
        # 4. Caps ON + Shift ON (GetKeyState) + A -> "a"
        state[0], state[1] = True, True
        clock[0] += 0.1
        listener.on_press(KeyCode.from_char("A"))
        # 5. Caps ON + held Key.shift_l + A -> "a"
        state[0], state[1] = True, False
        clock[0] += 0.1
        listener.on_press(Key.shift_l)
        clock[0] += 0.1
        listener.on_press(KeyCode.from_char("A"))
        listener.on_release(Key.shift_l)
    finally:
        listener.stop()

    assert log_path.read_text(encoding="utf-8") == "aAAaa"


def test_global_keyboard_tracks_revoked_app_but_blocks_excluded(tmp_path):
    from gdfo.core.config import AppConfig
    from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor

    db = ForensicsDatabase(tmp_path / "global_gate.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    cfg = AppConfig(
        database_path=str(tmp_path / "global_gate.db"),
        keyboard_consent_granted=True,
        global_keyboard_monitoring_enabled=True,
    )
    mon = LiveDevelopmentMonitor(db, cfg, _MockWinAdapter(), sec)
    mon.keyboard.enable_os_hook = False

    # Register & explicitly revoke Notepad.exe
    fake_exe = tmp_path / "custom_notes.exe"
    fake_exe.write_bytes(b"MZ")
    rec = mon.app_access.register_manual_executable(fake_exe)
    mon.app_access.revoke_application(rec["application_id"])

    assert mon.is_keyboard_tracking_allowed("custom_notes.exe", str(fake_exe)) is True
    for excluded in ("1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe"):
        assert mon.is_keyboard_tracking_allowed(excluded) is False

    sid = mon.start_monitoring("GLOBAL")
    try:
        assert mon.keyboard.record_key_event(0x41, True, "custom_notes.exe", exe_path=str(fake_exe), monotonic_now=1.0) is True
        assert mon.keyboard.record_key_event(0x41, False, "custom_notes.exe", exe_path=str(fake_exe), monotonic_now=1.05) is True
        assert mon.keyboard.record_key_event(0x42, True, "1password.exe", monotonic_now=2.0) is False
        mon.keyboard.flush("GLOBAL", sid)
    finally:
        mon.stop_monitoring()

    rows = db.fetch_all("SELECT app_name, total_keys FROM keyboard_stats")
    assert any(r["app_name"] == "custom_notes.exe" and int(r["total_keys"]) == 1 for r in rows)
    assert all(r["app_name"].lower() != "1password.exe" for r in rows)
    db.close()
