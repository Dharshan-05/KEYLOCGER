"""Tests for pynput-compatible keyboard event integration in GDFO."""

from __future__ import annotations

import sys
import time
import tracemalloc
from types import SimpleNamespace
from pathlib import Path

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.config import AppConfig
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.app_access_manager import PERMISSION_KEYBOARD
from gdfo.monitoring.keyboard_analytics import (
    KeyboardAnalyticsCollector,
    classify_vk_code,
    resolve_pynput_key_to_vk,
)
from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor


class _StubAdapter(BaseOSAdapter):
    def __init__(self, app_name: str = "Code.exe", title: str = "main.py", pid: int = 1234) -> None:
        self._app = app_name
        self._title = title
        self._pid = pid

    def get_capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities("Windows", "11", True, True, True, True, False)

    def get_active_window(self) -> ActiveWindowInfo | None:
        return ActiveWindowInfo(
            process_name=self._app,
            window_title_redacted=self._title,
            pid=self._pid,
            exe_path=f"C:/Apps/{self._app}",
        )

    def get_idle_seconds(self) -> float | None:
        return 0.0


def _fake_pynput_key(name: str, vk: int | None = None):
    return SimpleNamespace(name=name, value=SimpleNamespace(vk=vk) if vk is not None else None)


def _fake_pynput_keycode(char: str | None = None, vk: int | None = None):
    return SimpleNamespace(char=char, vk=vk)


def test_resolve_pynput_keys_and_preserve_fn_limitation() -> None:
    assert resolve_pynput_key_to_vk("Key.space") == (0x20, False)
    assert resolve_pynput_key_to_vk("Key.shift_r") == (0xA1, False)
    assert resolve_pynput_key_to_vk("Key.ctrl_l") == (0xA2, False)
    assert resolve_pynput_key_to_vk("Key.enter") == (0x0D, False)
    assert resolve_pynput_key_to_vk(_fake_pynput_key("space", 0x20)) == (0x20, False)
    assert resolve_pynput_key_to_vk(_fake_pynput_key("home", 0x24)) == (0x24, True)
    assert resolve_pynput_key_to_vk(_fake_pynput_keycode(char="a")) == (ord("A"), False)
    assert resolve_pynput_key_to_vk(_fake_pynput_keycode(vk=0x61)) == (0x61, False)

    # F1 must remain FUNCTION/F1 and NEVER inferred as physical Fn
    f1_vk, f1_ext = resolve_pynput_key_to_vk(_fake_pynput_key("f1", 0x70)) or (0, False)
    assert classify_vk_code(f1_vk, f1_ext) == ("FUNCTION", "F1")

    # Explicit fn_vk_code only resolves FN when matching that hardware VK
    fn_vk, fn_ext = resolve_pynput_key_to_vk(_fake_pynput_keycode(vk=0xFF), fn_vk_code=0xFF) or (0, False)
    assert classify_vk_code(fn_vk, fn_ext, fn_vk_code=0xFF) == ("MODIFIER", "FN")


def test_pynput_events_preserve_metrics_no_log_txt_and_respect_permissions(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    db = ForensicsDatabase(tmp_path / "pynput_events.db")
    cfg = AppConfig(
        keyboard_consent_granted=True,
        global_keyboard_monitoring_enabled=False,
        auto_authorize_selected_apps=False,
        keyboard_listener_backend="auto",
    )
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    mon = LiveDevelopmentMonitor(db, cfg, _StubAdapter("Code.exe"), sec)
    mon.keyboard.enable_os_hook = False

    auth_exe = tmp_path / "Code.exe"
    unauth_exe = tmp_path / "custom_unauth_app.exe"
    auth_exe.write_bytes(b"MZ-code")
    unauth_exe.write_bytes(b"MZ-unauth")
    app_auth = mon.app_access.register_manual_executable(auth_exe)
    mon.app_access.register_manual_executable(unauth_exe)
    mon.app_access.set_permissions(app_auth["application_id"], {PERMISSION_KEYBOARD: True})

    mon.start_monitoring("GLOBAL")

    # Unauthorized app is blocked
    assert mon.keyboard.handle_pynput_key_event("'a'", True, app_name="custom_unauth_app.exe", exe_path=str(unauth_exe)) is False

    # Sensitive credential context suspends collection
    assert mon.keyboard.handle_pynput_key_event(
        "'p'", True, app_name="1password.exe", window_title="Unlock Vault"
    ) is False
    assert mon.keyboard.collector_health == "SUSPENDED (CREDENTIAL_CONTEXT)"

    # Authorized app events (letters, special keys, Ctrl+C shortcut)
    seq = [
        ("Key.ctrl_l", True, 1.00),
        (_fake_pynput_keycode(char="c"), True, 1.05),
        (_fake_pynput_keycode(char="c"), False, 1.10),
        ("Key.ctrl_l", False, 1.15),
        (_fake_pynput_key("space", 0x20), True, 1.30),
        (_fake_pynput_key("space", 0x20), False, 1.35),
        ("Key.shift_r", True, 1.50),
        ("Key.shift_r", False, 1.55),
        ("Key.enter", True, 1.70),
        ("Key.enter", False, 1.75),
    ]
    for k, down, mono in seq:
        assert mon.keyboard.handle_pynput_key_event(
            k, down, app_name="Code.exe", exe_path=str(auth_exe), monotonic_now=mono
        ) is True

    # Pause blocks events; resume restores collection
    mon.pause_monitoring()
    assert mon.keyboard.handle_pynput_key_event("'z'", True, app_name="Code.exe", exe_path=str(auth_exe), monotonic_now=2.0) is False
    mon.resume_monitoring()
    assert mon.keyboard.handle_pynput_key_event("'z'", True, app_name="Code.exe", exe_path=str(auth_exe), monotonic_now=2.5) is True

    mon.stop_monitoring()

    # Must NEVER create or write global log.txt
    assert not (tmp_path / "log.txt").exists()

    snap = mon.keyboard.get_live_heatmap_snapshot()
    assert snap["LCTRL"] == 1
    assert snap["C"] == 1
    assert snap["SPACE"] == 1
    assert snap["RSHIFT"] == 1
    assert snap["ENTER"] == 1
    assert snap["Z"] == 1

    metrics = mon.keyboard.get_live_metrics()
    assert metrics["total_keys"] == 6
    assert metrics["shortcut_counts"]["COPY"] == 1

    # Persisted to SQLite with UTC/IST timestamps and without raw text columns
    ev_rows = db.fetch_all("SELECT * FROM keyboard_events WHERE event_type = 'KEY_DOWN'")
    assert len(ev_rows) == 6
    assert all(r["utc_timestamp"] and r["ist_timestamp"].endswith("IST") for r in ev_rows)


def test_singleton_listener_prevents_duplicates_and_handles_pynput_lifecycle(tmp_path: Path, monkeypatch) -> None:
    db = ForensicsDatabase(tmp_path / "lifecycle.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)

    # 1) Default "auto" reuses existing Windows WH_KEYBOARD_LL and prevents duplicate pynput recording
    kb_auto = KeyboardAnalyticsCollector(db, sec, _StubAdapter("Code.exe"), enable_os_hook=True, listener_backend="auto")
    ok, _ = kb_auto.start()
    if ok:
        assert kb_auto.active_listener_backend == "WH_KEYBOARD_LL"
        assert kb_auto._pynput_listener is None
        # Calling start() again reuses existing listener without duplicating
        ok2, _ = kb_auto.start()
        assert ok2 is True
        # External pynput callback is ignored while native WH_KEYBOARD_LL hook is active
        assert kb_auto.on_pynput_press("Key.space") is False
        kb_auto.stop()
        assert kb_auto.active_listener_backend == "NONE"

    # 2) Explicit pynput backend lifecycle using a stub pynput.keyboard module (no duplicate listener, clean error & shutdown)
    created_listeners: list[object] = []

    class _StubPynputListener:
        def __init__(self, on_press=None, on_release=None) -> None:
            self.on_press = on_press
            self.on_release = on_release
            self.started = False
            self.stopped = False
            self.joined = False
            created_listeners.append(self)

        def start(self) -> None:
            self.started = True

        def stop(self) -> None:
            self.stopped = True

        def join(self, timeout=None) -> None:
            self.joined = True

    stub_kb_mod = SimpleNamespace(Listener=_StubPynputListener)
    stub_pynput = SimpleNamespace(keyboard=stub_kb_mod)
    monkeypatch.setitem(sys.modules, "pynput", stub_pynput)
    monkeypatch.setitem(sys.modules, "pynput.keyboard", stub_kb_mod)

    kb_py = KeyboardAnalyticsCollector(db, sec, _StubAdapter("Code.exe"), enable_os_hook=True, listener_backend="pynput")
    ok, _ = kb_py.start()
    assert ok is True
    assert kb_py.active_listener_backend == "PYNPUT"
    assert len(created_listeners) == 1

    # Duplicate start() does not spawn a second listener
    assert kb_py.start()[0] is True
    assert len(created_listeners) == 1

    # Fire stub on_press / on_release callbacks
    listener_inst = created_listeners[0]
    listener_inst.on_press(_fake_pynput_keycode(char="h"))  # type: ignore[attr-defined]
    listener_inst.on_release(_fake_pynput_keycode(char="h"))  # type: ignore[attr-defined]
    assert kb_py.get_live_metrics()["total_keys"] == 1

    kb_py.stop()
    assert listener_inst.stopped is True  # type: ignore[attr-defined]
    assert listener_inst.joined is True  # type: ignore[attr-defined]
    assert kb_py.active_listener_backend == "NONE"

    # 3) Listener startup failure handled cleanly without crash
    class _FailingListener:
        def __init__(self, on_press=None, on_release=None) -> None:
            pass

        def start(self) -> None:
            raise RuntimeError("hook denied")

    monkeypatch.setitem(sys.modules, "pynput.keyboard", SimpleNamespace(Listener=_FailingListener))
    kb_err = KeyboardAnalyticsCollector(db, sec, _StubAdapter("Code.exe"), enable_os_hook=True, listener_backend="pynput")
    ok_err, msg_err = kb_err.start()
    assert ok_err is False
    assert "Failed to start pynput keyboard listener" in msg_err
    assert kb_err.collector_health == "ERROR"


def test_pynput_integration_cpu_memory_and_exact_text_preservation(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "perf_pynput.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    watched = tmp_path / "workspace"
    watched.mkdir()
    doc = watched / "notes.txt"

    cfg = AppConfig(
        watched_roots=[str(watched)],
        keyboard_consent_granted=True,
        global_keyboard_monitoring_enabled=True,
        content_tracking_consent_granted=True,
    )
    mon = LiveDevelopmentMonitor(db, cfg, _StubAdapter("Code.exe"), sec)
    mon.keyboard.enable_os_hook = False
    sid = mon.start_monitoring("GLOBAL")

    # Exact document text stays confined to authorized workspace text_recorder
    ev_obj = mon.text_recorder.record_text_change(
        project_id="GLOBAL",
        file_path=doc,
        action="TEXT_INSERTED",
        inserted_text="Exact workspace text",
        before_text="",
        after_text="Exact workspace text",
        editor_name="Code.exe",
        session_id=sid,
        is_unsaved=False,
    )
    assert ev_obj is not None

    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(2000):
        ch = chr(ord("a") + (i % 26))
        mon.keyboard.handle_pynput_key_event(
            ch, True, app_name="Code.exe", monotonic_now=float(i) * 0.02
        )
        mon.keyboard.handle_pynput_key_event(
            ch, False, app_name="Code.exe", monotonic_now=float(i) * 0.02 + 0.01
        )
    mon.keyboard.flush(project_id="GLOBAL", session_id=sid)
    elapsed = time.perf_counter() - t0
    _cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    mon.stop_monitoring()

    assert elapsed < 3.5
    assert peak < 25 * 1024 * 1024
    rows = db.fetch_all("SELECT total_keys FROM keyboard_stats")
    assert sum(int(r["total_keys"]) for r in rows) == 2000
    assert not (tmp_path / "log.txt").exists()
