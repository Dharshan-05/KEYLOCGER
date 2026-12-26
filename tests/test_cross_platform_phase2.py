"""Phase 2 cross-platform tests: POSIX pynput backend, normalization, groups, shortcuts, and repeats."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

import gdfo.core.platform_caps as caps_mod
from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities as AdapterCapabilities
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector
from gdfo.monitoring.keyboard_layout import (
    key_group_for_id,
    normalize_posix_key,
    query_filtered_keyboard_analytics,
)


class _StubOSAdapter(BaseOSAdapter):
    def __init__(self, app_name: str = "Code", title: str = "main.py", pid: int = 42) -> None:
        self._app = app_name
        self._title = title
        self._pid = pid

    def get_capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities("Linux", "6.x", True, True, True, True, False)

    def get_active_window(self) -> ActiveWindowInfo | None:
        return ActiveWindowInfo(
            process_name=self._app,
            window_title_redacted=self._title,
            pid=self._pid,
            exe_path=f"/usr/bin/{self._app.lower()}",
        )

    def get_idle_seconds(self) -> float | None:
        return 0.0


class _FakeKey:
    def __init__(self, name: str) -> None:
        self.name = name


class _FakeKeyCode:
    def __init__(self, char: str | None = None, vk: int | None = None) -> None:
        self.char = char
        self.vk = vk


def _install_fake_pynput(monkeypatch, created: list[object], *, fail_times: int = 0) -> None:
    attempts = {"n": 0}

    class _FakeListener:
        def __init__(self, on_press=None, on_release=None) -> None:
            self.on_press = on_press
            self.on_release = on_release
            self.started = False
            self.stopped = False
            self.joined = False
            created.append(self)

        def start(self) -> None:
            attempts["n"] += 1
            if attempts["n"] <= fail_times:
                raise RuntimeError(f"listener failure #{attempts['n']}")
            self.started = True

        def stop(self) -> None:
            self.stopped = True

        def join(self, timeout=None) -> None:
            self.joined = True

    fake_kb = SimpleNamespace(Listener=_FakeListener, Key=_FakeKey, KeyCode=_FakeKeyCode)
    fake_pynput = SimpleNamespace(keyboard=fake_kb)
    monkeypatch.setitem(sys.modules, "pynput", fake_pynput)
    monkeypatch.setitem(sys.modules, "pynput.keyboard", fake_kb)


def _wait_queue_drained(kb: KeyboardAnalyticsCollector, expected_processed: int | None = None, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if kb._raw_queue.empty():
            if expected_processed is None:
                time.sleep(0.03)
                return
            metrics = kb.get_live_metrics()
            if int(metrics["total_keys"]) + int(metrics["repeat_events"]) >= expected_processed:
                return
        time.sleep(0.01)


def _make_collector(tmp_path: Path, name: str) -> tuple[ForensicsDatabase, KeyboardAnalyticsCollector]:
    db = ForensicsDatabase(tmp_path / f"{name}.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    kb = KeyboardAnalyticsCollector(db, sec, _StubOSAdapter(), enable_os_hook=True, listener_backend="auto")
    return db, kb


def test_posix_backend_starts_listener_on_linux(tmp_path: Path, monkeypatch) -> None:
    caps_mod.reset_platform_capabilities_cache()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    created: list[object] = []
    _install_fake_pynput(monkeypatch, created)

    db, kb = _make_collector(tmp_path, "linux_x11")
    ok, _msg = kb.start()
    try:
        assert ok is True
        assert len(created) == 1
        assert created[0].started is True  # type: ignore[attr-defined]
        assert kb.active_listener_backend == "PYNPUT"
        assert kb.get_health() == "OK"
    finally:
        kb.stop()
        db.close()


def test_posix_wayland_marks_degraded(tmp_path: Path, monkeypatch) -> None:
    caps_mod.reset_platform_capabilities_cache()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    created: list[object] = []
    _install_fake_pynput(monkeypatch, created)

    db, kb = _make_collector(tmp_path, "linux_wayland")
    ok, msg = kb.start()
    try:
        assert ok is False
        assert len(created) == 0
        assert kb.get_health() == "DEGRADED"
        assert "wayland" in msg.lower()
        assert kb.limitation_note is not None and "wayland" in kb.limitation_note.lower()
        assert kb.active_listener_backend == "NONE"
    finally:
        kb.stop()
        db.close()


def test_posix_aggregate_counts(tmp_path: Path, monkeypatch) -> None:
    caps_mod.reset_platform_capabilities_cache()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    created: list[object] = []
    _install_fake_pynput(monkeypatch, created)

    db, kb = _make_collector(tmp_path, "posix_agg")
    ok, _ = kb.start()
    assert ok is True
    listener = created[0]

    # 5 letter presses + 2 space + 1 backspace (with releases between presses)
    for _ in range(5):
        listener.on_press(_FakeKeyCode(char="a"))  # type: ignore[attr-defined]
        listener.on_release(_FakeKeyCode(char="a"))  # type: ignore[attr-defined]
    for _ in range(2):
        listener.on_press(_FakeKey("space"))  # type: ignore[attr-defined]
        listener.on_release(_FakeKey("space"))  # type: ignore[attr-defined]
    listener.on_press(_FakeKey("backspace"))  # type: ignore[attr-defined]
    listener.on_release(_FakeKey("backspace"))  # type: ignore[attr-defined]

    _wait_queue_drained(kb, expected_processed=8)
    kb.stop()

    analytics = query_filtered_keyboard_analytics(db)
    assert analytics.total_keys == 8
    assert analytics.distinct_keys == 3
    assert analytics.per_key_counts == {"a": 5, "Key.space": 2, "Key.backspace": 1}
    assert analytics.group_counts["MAIN_TYPING"] == 8
    assert key_group_for_id("Key.backspace") == "MAIN_TYPING"
    db.close()


def test_posix_repeat_detection(tmp_path: Path, monkeypatch) -> None:
    caps_mod.reset_platform_capabilities_cache()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    created: list[object] = []
    _install_fake_pynput(monkeypatch, created)

    db, kb = _make_collector(tmp_path, "posix_repeat")
    ok, _ = kb.start()
    assert ok is True
    listener = created[0]

    # Press 'a' twice without intervening release -> 1 press + 1 repeat
    listener.on_press(_FakeKeyCode(char="a"))  # type: ignore[attr-defined]
    listener.on_press(_FakeKeyCode(char="a"))  # type: ignore[attr-defined]
    listener.on_release(_FakeKeyCode(char="a"))  # type: ignore[attr-defined]

    _wait_queue_drained(kb, expected_processed=2)
    metrics = kb.get_live_metrics()
    assert metrics["total_keys"] == 1
    assert metrics["repeat_events"] == 1
    assert kb.get_live_heatmap_snapshot() == {"a": 1}
    kb.stop()
    db.close()


def test_posix_shortcuts_linux(tmp_path: Path, monkeypatch) -> None:
    caps_mod.reset_platform_capabilities_cache()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    created: list[object] = []
    _install_fake_pynput(monkeypatch, created)

    db, kb = _make_collector(tmp_path, "posix_sc_linux")
    ok, _ = kb.start()
    assert ok is True
    listener = created[0]

    listener.on_press(_FakeKey("ctrl_l"))  # type: ignore[attr-defined]
    listener.on_press(_FakeKeyCode(char="c"))  # type: ignore[attr-defined]
    listener.on_release(_FakeKeyCode(char="c"))  # type: ignore[attr-defined]
    listener.on_release(_FakeKey("ctrl_l"))  # type: ignore[attr-defined]

    _wait_queue_drained(kb, expected_processed=2)
    metrics = kb.get_live_metrics()
    assert metrics["shortcut_counts"].get("COPY") == 1
    kb.stop()
    db.close()


def test_posix_shortcuts_macos(tmp_path: Path, monkeypatch) -> None:
    caps_mod.reset_platform_capabilities_cache()
    monkeypatch.setattr(sys, "platform", "darwin")
    created: list[object] = []
    _install_fake_pynput(monkeypatch, created)

    db, kb = _make_collector(tmp_path, "posix_sc_macos")
    ok, _ = kb.start()
    assert ok is True
    listener = created[0]

    # Cmd+V -> PASTE on macOS
    listener.on_press(_FakeKey("cmd_l"))  # type: ignore[attr-defined]
    listener.on_press(_FakeKeyCode(char="v"))  # type: ignore[attr-defined]
    listener.on_release(_FakeKeyCode(char="v"))  # type: ignore[attr-defined]
    listener.on_release(_FakeKey("cmd_l"))  # type: ignore[attr-defined]

    # Ctrl+C on macOS should NOT trigger COPY because default modifier is CMD
    listener.on_press(_FakeKey("ctrl_l"))  # type: ignore[attr-defined]
    listener.on_press(_FakeKeyCode(char="c"))  # type: ignore[attr-defined]
    listener.on_release(_FakeKeyCode(char="c"))  # type: ignore[attr-defined]
    listener.on_release(_FakeKey("ctrl_l"))  # type: ignore[attr-defined]

    _wait_queue_drained(kb, expected_processed=4)
    metrics = kb.get_live_metrics()
    assert metrics["shortcut_counts"].get("PASTE") == 1
    assert metrics["shortcut_counts"].get("COPY", 0) == 0
    kb.stop()
    db.close()


def test_posix_function_key_group() -> None:
    assert normalize_posix_key(_FakeKey("f5")) == "Key.f5"
    assert key_group_for_id("Key.f5") == "FUNCTION"
    assert key_group_for_id("Key.esc") == "FUNCTION"
    assert key_group_for_id("Key.left") == "ARROWS"
    assert key_group_for_id("Key.right") == "ARROWS"
    assert key_group_for_id("Key.delete") == "NAVIGATION"
    assert key_group_for_id("Key.page_up") == "NAVIGATION"
    assert key_group_for_id("Key.ctrl_l") == "MODIFIER"
    assert key_group_for_id("Key.cmd_l") == "MODIFIER"
    assert key_group_for_id("Key.shift_r") == "MODIFIER"
    assert key_group_for_id("Key.num_lock") == "NUMPAD"
    assert key_group_for_id("a") == "MAIN_TYPING"
    assert key_group_for_id("Z") == "MAIN_TYPING"
    assert key_group_for_id("5") == "MAIN_TYPING"
    assert key_group_for_id("@") == "MAIN_TYPING"
    assert key_group_for_id("Key.space") == "MAIN_TYPING"
    assert key_group_for_id("space") == "MAIN_TYPING"
    assert key_group_for_id("Key.backspace") == "MAIN_TYPING"
    assert key_group_for_id("backspace") == "MAIN_TYPING"
    assert key_group_for_id("Key.tab") == "MAIN_TYPING"
    assert key_group_for_id("Key.enter") == "MAIN_TYPING"
    assert key_group_for_id("SOMETHING_UNRECOGNIZED") == "UNKNOWN"
    assert normalize_posix_key(_FakeKeyCode(char=None, vk=None)) == "UNKNOWN"


def test_key_group_for_id_windows_vks_unchanged() -> None:
    assert key_group_for_id("A") == "MAIN_TYPING"
    assert key_group_for_id("0") == "MAIN_TYPING"
    assert key_group_for_id("SPACE") == "MAIN_TYPING"
    assert key_group_for_id("BACKSPACE") == "MAIN_TYPING"
    assert key_group_for_id("NUMPAD_0") == "NUMPAD"
    assert key_group_for_id("NUMLOCK") == "NUMPAD"
    assert key_group_for_id("LCTRL") == "MODIFIER"
    assert key_group_for_id("RSHIFT") == "MODIFIER"
    assert key_group_for_id("F5") == "FUNCTION"
    assert key_group_for_id("ESC") == "FUNCTION"
    assert key_group_for_id("LEFT") == "ARROWS"
    assert key_group_for_id("DELETE") == "NAVIGATION"
    assert key_group_for_id("UNKNOWN") == "UNKNOWN"
    assert key_group_for_id("IME") == "UNKNOWN"


def test_windows_backend_unchanged_smoke(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    db, kb = _make_collector(tmp_path, "win_smoke")
    called = {"win": False, "posix": False}

    def _fake_win() -> bool:
        called["win"] = True
        return True

    def _fake_posix() -> bool:
        called["posix"] = True
        return True

    monkeypatch.setattr(kb, "_start_windows_hook", _fake_win)
    monkeypatch.setattr(kb, "_start_posix_listener", _fake_posix)

    ok, _ = kb.start()
    try:
        assert ok is True
        assert called["win"] is True
        assert called["posix"] is False
        assert kb.active_listener_backend == "WH_KEYBOARD_LL"
    finally:
        kb.stop()
        db.close()


def test_posix_listener_retries_once_then_fails(tmp_path: Path, monkeypatch) -> None:
    caps_mod.reset_platform_capabilities_cache()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")

    # Fail once, succeed on retry
    created_retry: list[object] = []
    _install_fake_pynput(monkeypatch, created_retry, fail_times=1)
    db1, kb1 = _make_collector(tmp_path, "posix_retry_ok")
    ok1, _ = kb1.start()
    try:
        assert ok1 is True
        assert len(created_retry) == 2
        assert kb1.get_health() == "OK"
    finally:
        kb1.stop()
        db1.close()

    # Fail twice -> FAILED
    created_fail: list[object] = []
    _install_fake_pynput(monkeypatch, created_fail, fail_times=2)
    db2, kb2 = _make_collector(tmp_path, "posix_retry_fail")
    ok2, _ = kb2.start()
    try:
        assert ok2 is False
        assert len(created_fail) == 2
        assert kb2.get_health() == "FAILED"
    finally:
        kb2.stop()
        db2.close()
