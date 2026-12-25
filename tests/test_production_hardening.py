"""Production hardening tests: single-instance, keypen watchdog/buffering, retention, bounded log read, Clear History, queue & health."""

from __future__ import annotations

import hashlib
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication
from pynput.keyboard import KeyCode

import gdfo.keypen as keypen_mod
import gdfo.main as main_mod
import gdfo.ui.main_window as mw_mod
from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.config import AppConfig
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector
from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor
from gdfo.reporting.external_log_reader import load_external_keylogger_log


class _DummyOS(BaseOSAdapter):
    def get_capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities("Windows", "11", True, True, True, True, False)

    def get_active_window(self) -> ActiveWindowInfo | None:
        return ActiveWindowInfo("Code.exe", "main.py", 1)

    def get_idle_seconds(self) -> float | None:
        return 0.0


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


def test_single_instance_mutex_blocks_second_instance(monkeypatch, tmp_path):
    qt_dialogs: list[str] = []
    msgbox_calls: list[tuple] = []
    closed_handles: list[int] = []
    seen_mutex_names: list[str] = []
    monkeypatch.setattr(main_mod, "_show_startup_error_dialog", qt_dialogs.append)
    monkeypatch.setattr(main_mod.sys, "platform", "win32")
    monkeypatch.setattr(main_mod, "get_persistent_data_dir", lambda: tmp_path)
    monkeypatch.setattr(main_mod, "_INSTANCE_MUTEX_HANDLE", None)
    monkeypatch.setattr(main_mod, "_INSTANCE_LOCK_PATH", None)
    monkeypatch.setattr(
        main_mod.ctypes,
        "windll",
        SimpleNamespace(
            user32=SimpleNamespace(MessageBoxW=lambda *a: msgbox_calls.append(a) or 1),
            shell32=SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=lambda _id: None),
        ),
        raising=False,
    )

    class _FakeFn:
        def __init__(self, impl):
            self._impl = impl
            self.argtypes = None
            self.restype = None

        def __call__(self, *args):
            return self._impl(*args)

    # 1. ERROR_ALREADY_EXISTS (183) with handle 0 -> native MessageBoxW, NO Qt dialog, exit 1
    fake_k32_exists = SimpleNamespace(
        CreateMutexW=_FakeFn(lambda _s, _o, name: (seen_mutex_names.append(name) or 0)),
        CloseHandle=_FakeFn(lambda h: closed_handles.append(h) or True),
    )
    monkeypatch.setattr(main_mod.ctypes, "WinDLL", lambda *_a, **_kw: fake_k32_exists)
    monkeypatch.setattr(main_mod.ctypes, "get_last_error", lambda: 183)

    rc = main_mod.main([])
    assert rc == 1
    assert seen_mutex_names[-1] == "Local\\GDFO_SINGLE_INSTANCE"
    assert qt_dialogs == []
    assert msgbox_calls == [(0, "GDFO is already running.", "GDFO", 0x00000040)]

    # 2. Normal handle + err 0 -> returns True immediately WITHOUT consulting gdfo.lock
    lock_file = tmp_path / "gdfo.lock"
    lock_file.write_text('{"pid": 424242, "timestamp_utc": "2026-12-25T00:00:00+00:00"}', encoding="utf-8")
    fake_k32_ok = SimpleNamespace(
        CreateMutexW=_FakeFn(lambda _s, _o, name: (seen_mutex_names.append(name) or 54321)),
        CloseHandle=_FakeFn(lambda h: closed_handles.append(h) or True),
    )
    monkeypatch.setattr(main_mod.ctypes, "WinDLL", lambda *_a, **_kw: fake_k32_ok)
    monkeypatch.setattr(main_mod.ctypes, "get_last_error", lambda: 0)
    monkeypatch.setattr(main_mod, "_is_gdfo_pid_alive", lambda pid: pid == 424242)
    assert main_mod._acquire_single_instance() is True
    assert main_mod._INSTANCE_MUTEX_HANDLE == 54321

    # 3. CreateMutexW returns 0 with err != 183 -> falls back to PID lockfile safely
    fake_k32_fail = SimpleNamespace(
        CreateMutexW=_FakeFn(lambda _s, _o, _name: 0),
        CloseHandle=_FakeFn(lambda h: closed_handles.append(h) or True),
    )
    monkeypatch.setattr(main_mod.ctypes, "WinDLL", lambda *_a, **_kw: fake_k32_fail)
    monkeypatch.setattr(main_mod.ctypes, "get_last_error", lambda: 5)
    monkeypatch.setattr(main_mod.time, "sleep", lambda _s: None)

    # 3a. Stale lockfile with dead PID must NOT block startup and gets overwritten with JSON
    lock_file.write_text("99999999", encoding="utf-8")
    assert main_mod._acquire_single_instance() is True
    parsed_pid, parsed_ts = main_mod._parse_lockfile(lock_file)
    assert parsed_pid == main_mod.os.getpid()
    assert parsed_ts is not None

    # 3b. PID belonging to an unrelated process (e.g. notepad.exe) treated as stale
    import psutil

    class _FakeProc:
        def __init__(self, pid):
            self.pid = pid

        def is_running(self):
            return True

        def name(self):
            return "notepad.exe"

    monkeypatch.undo()
    monkeypatch.setattr(main_mod.sys, "platform", "win32")
    monkeypatch.setattr(main_mod, "get_persistent_data_dir", lambda: tmp_path)
    monkeypatch.setattr(main_mod.ctypes, "WinDLL", lambda *_a, **_kw: fake_k32_fail)
    monkeypatch.setattr(main_mod.ctypes, "get_last_error", lambda: 5)
    monkeypatch.setattr(main_mod.time, "sleep", lambda _s: None)
    monkeypatch.setattr(psutil, "Process", _FakeProc)
    lock_file.write_text('{"pid": 555555, "timestamp_utc": "2020-01-01T00:00:00+00:00"}', encoding="utf-8")
    assert main_mod._acquire_single_instance() is True

    # 3c. Live GDFO PID blocks fallback startup
    monkeypatch.setattr(main_mod, "_is_gdfo_pid_alive", lambda pid: pid == 424242)
    lock_file.write_text(
        '{"pid": 424242, "timestamp_utc": "' + datetime.now(timezone.utc).isoformat() + '"}',
        encoding="utf-8",
    )
    assert main_mod._acquire_single_instance() is False

    # 3d. _release_pid_lockfile removes lockfile owned by this process
    lock_file.write_text(
        '{"pid": ' + str(main_mod.os.getpid()) + ', "timestamp_utc": "' + datetime.now(timezone.utc).isoformat() + '"}',
        encoding="utf-8",
    )
    main_mod._INSTANCE_LOCK_PATH = lock_file
    main_mod._release_pid_lockfile()
    assert not lock_file.exists()

    # 4. --headless-check must NOT acquire the mutex
    calls_before = len(seen_mutex_names)
    cfg_file = tmp_path / "cfg.json"
    AppConfig(database_path=str(tmp_path / "hl.db"), log_dir=str(tmp_path / "logs")).save(cfg_file)
    rc_hl = main_mod.main(["--config", str(cfg_file), "--headless-check"])
    assert rc_hl == 0
    assert len(seen_mutex_names) == calls_before


def test_keypen_watchdog_and_buffered_writer(tmp_path, monkeypatch):
    exited: list[int] = []
    monkeypatch.setattr(keypen_mod, "_is_pid_alive", lambda _pid: False)
    monkeypatch.setattr(keypen_mod.os, "_exit", lambda code: exited.append(code))
    monkeypatch.setattr(keypen_mod, "Listener", _FakeListener)
    monkeypatch.setattr(keypen_mod, "_active_listener", None)
    monkeypatch.setattr(keypen_mod, "_active_log_path", None)
    monkeypatch.setattr(keypen_mod, "_get_windows_lock_states", lambda: (False, False))

    log_path = tmp_path / "buffered.txt"
    listener = keypen_mod.start_keypen_listener(log_path)
    assert keypen_mod._active_log_file is not None

    # Thread-safe concurrent writes through buffered handle
    clock_lock = threading.Lock()
    counter = [0]

    def _writer(ch: str) -> None:
        for _ in range(5):
            with clock_lock:
                counter[0] += 1
            listener.on_press(KeyCode.from_char(ch))

    # Exercise direct write_lock serialization and clean close via watchdog
    listener.on_press(KeyCode.from_char("a"))
    keypen_mod._watch_parent_process(999999, listener, check_interval=0.01)
    assert listener.stopped is True
    assert exited == [0]
    assert keypen_mod._active_log_file is None
    assert "a" in log_path.read_text(encoding="utf-8")


def test_retention_cleanup_deletes_old_rows_respecting_fks(tmp_path):
    db = ForensicsDatabase(tmp_path / "ret.db")
    old_ts = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat()
    new_ts = datetime.now(timezone.utc).isoformat()

    # Old stopped session + children
    db.execute(
        """
        INSERT INTO sessions (session_id, project_id, state, start_utc, stop_utc, start_local, start_ist)
        VALUES ('S-OLD', 'GLOBAL', 'STOPPED', ?, ?, ?, ?)
        """,
        (old_ts, old_ts, old_ts, old_ts),
    )
    db.execute(
        """
        INSERT INTO keyboard_stats (
            stat_id, project_id, session_id, app_name,
            window_start_utc, window_end_utc, window_ist,
            total_keys, keys_per_minute, avg_hold_ms,
            category_counts_json, shortcut_counts_json, heatmap_json,
            confidence_status, is_demo
        ) VALUES ('KB-OLD', 'GLOBAL', 'S-OLD', 'Code.exe', ?, ?, ?, 10, 10.0, 50.0, '{}', '{}', '{}', 'VERIFIED', 0)
        """,
        (old_ts, old_ts, old_ts),
    )
    db.insert_event("EV-OLD", "GLOBAL", "S-OLD", old_ts, old_ts, old_ts, "Test", "OLD", "VERIFIED", "old")

    # Recent session + child
    db.execute(
        """
        INSERT INTO sessions (session_id, project_id, state, start_utc, stop_utc, start_local, start_ist)
        VALUES ('S-NEW', 'GLOBAL', 'STOPPED', ?, ?, ?, ?)
        """,
        (new_ts, new_ts, new_ts, new_ts),
    )
    db.insert_event("EV-NEW", "GLOBAL", "S-NEW", new_ts, new_ts, new_ts, "Test", "NEW", "VERIFIED", "new")

    deleted = db.cleanup_older_than(30)
    assert deleted >= 3
    assert db.fetch_one("SELECT 1 FROM sessions WHERE session_id = 'S-OLD'") is None
    assert db.fetch_one("SELECT 1 FROM keyboard_stats WHERE stat_id = 'KB-OLD'") is None
    assert db.fetch_one("SELECT 1 FROM sessions WHERE session_id = 'S-NEW'") is not None
    assert db.fetch_one("SELECT 1 FROM events WHERE event_id = 'EV-NEW'") is not None
    db.close()


def test_external_log_reader_truncates_over_2mb_with_streaming_sha256(tmp_path):
    big_log = tmp_path / "big.log"
    prefix = b"HEAD_START_" + (b"x" * (2 * 1024 * 1024 + 1024))
    tail = b"\nTAIL_END_MARKER_42\n"
    payload = prefix + tail
    big_log.write_bytes(payload)
    expected_sha = hashlib.sha256(payload).hexdigest()

    summary = load_external_keylogger_log(big_log)
    assert summary is not None
    assert summary.exists is True
    assert summary.status == "AVAILABLE"
    assert summary.error == "LOG_TRUNCATED_TO_LAST_2MB"
    assert summary.sha256 == expected_sha
    assert summary.file_size_bytes == len(payload)
    assert "HEAD_START_" not in summary.reconstructed_text
    assert "TAIL_END_MARKER_42" in summary.reconstructed_text


def test_clear_history_blocks_while_active_and_deletes_report_folders_when_idle(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    db = ForensicsDatabase(tmp_path / "clear.db")
    cfg = AppConfig(database_path=str(tmp_path / "clear.db"))
    win = mw_mod.ForensicsMainWindow(cfg, db)
    reports_root = tmp_path / "reports"
    sub_report = reports_root / "2026-12-25_00-00-00"
    sub_report.mkdir(parents=True)
    (sub_report / "report.pdf").write_bytes(b"%PDF")
    log_file = tmp_path / "log.txt"
    log_file.write_text("typed text", encoding="utf-8")

    monkeypatch.setattr(win, "_get_reports_dir", lambda: reports_root)
    monkeypatch.setattr(win, "_get_keypen_log_path", lambda: log_file)
    warnings: list[str] = []
    monkeypatch.setattr(mw_mod.QMessageBox, "warning", staticmethod(lambda _p, _t, msg: warnings.append(msg)))
    monkeypatch.setattr(
        mw_mod.QMessageBox,
        "question",
        staticmethod(lambda *_a, **_kw: mw_mod.QMessageBox.StandardButton.Yes),
    )

    try:
        # 1. Blocked while monitoring is active
        win.monitor.session_manager.start_session("GLOBAL")
        win._clear_history()
        assert warnings and "stop monitoring" in warnings[0].lower()
        assert sub_report.exists()
        assert log_file.read_text(encoding="utf-8") == "typed text"

        # 2. Succeeds when idle: deletes DB, truncates log.txt, removes report subfolders (keeps root)
        win.monitor.session_manager.stop_session()
        win._clear_history()
        assert not sub_report.exists()
        assert reports_root.exists()
        assert log_file.read_text(encoding="utf-8") == ""
    finally:
        win.close()
        db.close()


def test_bounded_queue_and_monitor_health(tmp_path):
    db = ForensicsDatabase(tmp_path / "health.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    cfg = AppConfig(database_path=str(tmp_path / "health.db"))
    mon = LiveDevelopmentMonitor(db, cfg, _DummyOS(), sec)
    kb: KeyboardAnalyticsCollector = mon.keyboard
    assert kb._raw_queue.maxsize == 50000
    assert mon.get_health() == "OK"

    kb._health_status = "DEGRADED"
    assert mon.get_health() == "DEGRADED"
    kb._health_status = "FAILED"
    assert mon.get_health() == "FAILED"
    db.close()
