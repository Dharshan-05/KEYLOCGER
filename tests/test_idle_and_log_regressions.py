"""Regression tests for idle interval tracking, TAB+BACKSPACE reconstruction, and unknown VK tokens."""

from __future__ import annotations

from pynput.keyboard import Key, KeyCode

import gdfo.keypen as keypen_mod
from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.config import AppConfig
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor
from gdfo.monitoring.session_manager import SessionManager
from gdfo.reporting.external_log_reader import _reconstruct_typed_text


class _FakeOSAdapter(BaseOSAdapter):
    def __init__(self, idle_sequence: list[float | None]) -> None:
        self._idle_sequence = list(idle_sequence)
        self._idx = 0

    def get_capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities("Windows", "11", True, True, False, True, False)

    def get_active_window(self) -> ActiveWindowInfo | None:
        return ActiveWindowInfo("Code.exe", "editor.py", 1234)

    def get_idle_seconds(self) -> float | None:
        if self._idx >= len(self._idle_sequence):
            return 0.0
        val = self._idle_sequence[self._idx]
        self._idx += 1
        return val


class _FakeListener:
    def __init__(self, on_press=None, on_release=None):
        self.on_press = on_press
        self.on_release = on_release
        self.running = False
        self.stopped = False

    def start(self):
        self.running = True

    def stop(self):
        self.running = False
        self.stopped = True

    def join(self):
        return None


def test_session_manager_idle_ticks_emit_single_event_and_delta_duration(tmp_path, monkeypatch):
    """10 poll ticks with OS idle 305..315s must emit 1 IDLE_INTERVAL event and ~10s idle, not ~3100s."""
    clock = [1000.0]
    monkeypatch.setattr("gdfo.monitoring.session_manager.time.monotonic", lambda: clock[0])

    db = ForensicsDatabase(tmp_path / "idle_ticks.db")
    mgr = SessionManager(db)
    sid = mgr.start_session(project_id=None)

    # 11 ticks (305s .. 315s), 1 second apart
    for os_idle in range(305, 316):
        mgr.update_idle_state(float(os_idle), threshold_seconds=300.0)
        clock[0] += 1.0

    idle_events = db.fetch_all(
        "SELECT * FROM events WHERE session_id = ? AND event_type = 'IDLE_INTERVAL'",
        (sid,),
    )
    row = db.fetch_one("SELECT idle_duration_seconds FROM sessions WHERE session_id = ?", (sid,))
    assert len(idle_events) == 1
    assert mgr._idle_active is True
    assert row["idle_duration_seconds"] <= 10.0
    assert row["idle_duration_seconds"] == 10.0

    # Idle ends (OS idle resets to 0) at clock=1011.0 (11.0s elapsed since idle started at 1000.0)
    mgr.update_idle_state(0.0, threshold_seconds=300.0)
    # Subsequent active ticks must not record anything else
    for _ in range(3):
        clock[0] += 1.0
        mgr.update_idle_state(0.0, threshold_seconds=300.0)

    idle_events_after = db.fetch_all(
        "SELECT * FROM events WHERE session_id = ? AND event_type = 'IDLE_INTERVAL'",
        (sid,),
    )
    row_after = db.fetch_one("SELECT idle_duration_seconds FROM sessions WHERE session_id = ?", (sid,))
    assert len(idle_events_after) == 1
    assert mgr._idle_active is False
    assert mgr._idle_started_mono is None
    assert mgr._idle_recorded_seconds == 0.0
    assert row_after["idle_duration_seconds"] == 11.0

    mgr.stop_session()
    db.close()


def test_session_manager_multiple_idle_periods_and_stop_during_idle(tmp_path, monkeypatch):
    """Distinct idle periods each emit exactly 1 event; stopping mid-idle finalizes once."""
    clock = [500.0]
    monkeypatch.setattr("gdfo.monitoring.session_manager.time.monotonic", lambda: clock[0])

    db = ForensicsDatabase(tmp_path / "idle_multi.db")
    mgr = SessionManager(db)
    sid = mgr.start_session(project_id=None)

    # First idle period: 5 seconds (500 -> 505)
    mgr.update_idle_state(300.0, 300.0)
    clock[0] = 505.0
    mgr.update_idle_state(0.0, 300.0)

    # Second idle period: starts at 520, stop_session at 528 (8s)
    clock[0] = 520.0
    mgr.update_idle_state(301.0, 300.0)
    clock[0] = 528.0
    mgr.stop_session()

    events = db.fetch_all(
        "SELECT * FROM events WHERE session_id = ? AND event_type = 'IDLE_INTERVAL'",
        (sid,),
    )
    row = db.fetch_one("SELECT idle_duration_seconds FROM sessions WHERE session_id = ?", (sid,))
    assert len(events) == 2
    assert row["idle_duration_seconds"] == 13.0
    assert mgr._idle_active is False
    db.close()


def test_session_manager_pause_during_idle_finalizes_cleanly(tmp_path, monkeypatch):
    """Pausing during active idle finalizes idle delta without emitting a second event."""
    clock = [100.0]
    monkeypatch.setattr("gdfo.monitoring.session_manager.time.monotonic", lambda: clock[0])

    db = ForensicsDatabase(tmp_path / "idle_pause.db")
    mgr = SessionManager(db)
    sid = mgr.start_session(project_id=None)

    mgr.update_idle_state(305.0, 300.0)
    clock[0] = 107.0
    assert mgr.pause_session() is True

    # Polling while paused must not accumulate idle or emit events
    clock[0] = 120.0
    mgr.update_idle_state(325.0, 300.0)

    events = db.fetch_all(
        "SELECT * FROM events WHERE session_id = ? AND event_type = 'IDLE_INTERVAL'",
        (sid,),
    )
    row = db.fetch_one("SELECT idle_duration_seconds FROM sessions WHERE session_id = ?", (sid,))
    assert len(events) == 1
    assert row["idle_duration_seconds"] == 7.0
    assert mgr._idle_active is False
    mgr.stop_session()
    db.close()


def test_live_monitor_poll_loop_does_not_spam_idle_events(tmp_path, monkeypatch):
    """LiveDevelopmentMonitor poll loop emits at most 1 IDLE_INTERVAL event across 11 idle ticks."""
    clock = [200.0]
    monkeypatch.setattr("gdfo.monitoring.session_manager.time.monotonic", lambda: clock[0])
    monkeypatch.setattr("gdfo.monitoring.live_monitor.time.monotonic", lambda: clock[0])

    idle_seq: list[float | None] = [float(x) for x in range(305, 316)] + [0.0, 0.0]
    adapter = _FakeOSAdapter(idle_seq)
    db = ForensicsDatabase(tmp_path / "live_idle.db")
    cfg = AppConfig(idle_threshold_seconds=300, watched_roots=[])
    sec = SecurityPrivacyManager()
    monitor = LiveDevelopmentMonitor(db, cfg, adapter, sec)

    sid = monitor.session_manager.start_session(project_id="GLOBAL")
    monitor._shutting_down = False

    # Drive _stop_event.wait to advance fake clock 1s per tick and stop after sequence finishes
    wait_calls = {"n": 0}

    def _fake_wait(_timeout):
        wait_calls["n"] += 1
        clock[0] += 1.0
        if wait_calls["n"] >= len(idle_seq):
            monitor._stop_event.set()
        return monitor._stop_event.is_set()

    monkeypatch.setattr(monitor._stop_event, "wait", _fake_wait)
    monitor._poll_loop()

    events = db.fetch_all(
        "SELECT * FROM events WHERE session_id = ? AND event_type = 'IDLE_INTERVAL'",
        (sid,),
    )
    row = db.fetch_one("SELECT idle_duration_seconds FROM sessions WHERE session_id = ?", (sid,))
    assert len(events) == 1
    assert row["idle_duration_seconds"] <= float(len(idle_seq))
    assert row["idle_duration_seconds"] == 11.0
    monitor.session_manager.stop_session()
    db.close()


def test_reconstruct_tab_and_backspace_removes_one_space_per_backspace():
    """Each BACKSPACE after [TAB] or Key.tab removes exactly one space, not all 4."""
    assert _reconstruct_typed_text("a [TAB]  [BACKSPACE] b") == "a   b"
    assert _reconstruct_typed_text("a [TAB]  [BACKSPACE]  [BACKSPACE] b") == "a  b"
    assert _reconstruct_typed_text("a [TAB]  [BACKSPACE]  [BACKSPACE]  [BACKSPACE] b") == "a b"
    assert _reconstruct_typed_text("a [TAB]  [BACKSPACE]  [BACKSPACE]  [BACKSPACE]  [BACKSPACE] b") == "ab"
    assert _reconstruct_typed_text("aKey.tabKey.backspaceb") == "a   b"
    assert _reconstruct_typed_text("aKey.tabKey.backspaceKey.backspaceb") == "a  b"
    # Backspace still never deletes across newline
    assert _reconstruct_typed_text("line1 [ENTER]  [BACKSPACE] line2") == "line1\nline2"
    assert _reconstruct_typed_text("a [TAB]  [ENTER]  [BACKSPACE] b") == "a    \nb"
    # Backspace after a multi-char token never deletes the entire token
    res = _reconstruct_typed_text("[LEFT]  [BACKSPACE]")
    assert res == "[LEFT"


def test_keypen_and_reconstructor_handle_unknown_vk_tokens(tmp_path, monkeypatch):
    """Unknown VK codes (e.g. vk=255) emit [VK_255], never bare <255>."""
    created: list[_FakeListener] = []
    clock = [50.0]

    def _factory(on_press=None, on_release=None):
        inst = _FakeListener(on_press=on_press, on_release=on_release)
        created.append(inst)
        return inst

    monkeypatch.setattr(keypen_mod, "Listener", _factory)
    monkeypatch.setattr(keypen_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(keypen_mod, "_active_listener", None)
    monkeypatch.setattr(keypen_mod, "_active_log_path", None)
    monkeypatch.setattr(keypen_mod, "_get_windows_lock_states", lambda: (False, False))

    log_path = tmp_path / "vk_unknown.txt"
    listener = keypen_mod.start_keypen_listener(log_path)

    for key in (
        KeyCode.from_char("a"),
        KeyCode(vk=255, char=None),
        "<255>",
        KeyCode(vk=None, char=None),
        KeyCode.from_char("b"),
    ):
        clock[0] += 0.05
        listener.on_press(key)

    listener.stop()
    raw = log_path.read_text(encoding="utf-8")
    assert "<255>" not in raw
    assert "[VK_255]" in raw
    assert raw.count("[VK_255]") == 2
    assert "None" not in raw

    # External log reconstructor also converts legacy bare <255> (and keeps numpad 96..111)
    assert _reconstruct_typed_text("x<255>y") == "x[VK_255]y"
    assert _reconstruct_typed_text("<105><107><96><255><199>") == "9+0[VK_255][VK_199]"
    assert "<255>" not in _reconstruct_typed_text(raw)
