"""Phase 3 cross-platform tests: Linux (X11/Wayland) and macOS OS adapters."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import gdfo.adapters as adapters_mod
import gdfo.adapters.linux as linux_mod
import gdfo.adapters.macos as macos_mod
from gdfo.adapters.windows import WindowsAdapter


def _fake_completed(stdout: str = "", returncode: int = 0) -> SimpleNamespace:
    return SimpleNamespace(stdout=stdout, stderr="", returncode=returncode)


# === Linux tests ===


def test_linux_x11_xdotool_foreground(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.setattr(linux_mod.shutil, "which", lambda cmd: f"/usr/bin/{cmd}" if cmd == "xdotool" else None)

    def _fake_run(args, **_kwargs):
        if "getwindowname" in args:
            return _fake_completed("Notepad\n")
        if "getwindowpid" in args:
            return _fake_completed("1234\n")
        return _fake_completed(returncode=1)

    monkeypatch.setattr(linux_mod.subprocess, "run", _fake_run)

    # Fake /proc/1234/comm via monkeypatched Path
    fake_comm = tmp_path / "comm"
    fake_comm.write_text("notepad\n", encoding="utf-8")
    real_path = Path

    def _fake_path(p):
        if str(p) == "/proc/1234/comm":
            return fake_comm
        return real_path(p)

    monkeypatch.setattr(linux_mod, "Path", _fake_path)

    adapter = linux_mod.LinuxAdapter()
    info = adapter.get_active_window_info()
    assert info is not None
    assert info.process_name == "Notepad"
    assert info.window_title_redacted == "Notepad"
    assert info.pid == 1234


def test_linux_x11_xprintidle(monkeypatch) -> None:
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.setattr(linux_mod.shutil, "which", lambda cmd: f"/usr/bin/{cmd}" if cmd == "xprintidle" else None)
    monkeypatch.setattr(linux_mod.subprocess, "run", lambda args, **_kw: _fake_completed("5000\n"))

    adapter = linux_mod.LinuxAdapter()
    assert adapter.get_idle_seconds() == 5.0


def test_linux_x11_missing_tools(monkeypatch) -> None:
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setattr(linux_mod.shutil, "which", lambda _cmd: None)
    monkeypatch.setitem(sys.modules, "Xlib", None)
    monkeypatch.setitem(sys.modules, "dbus", None)

    adapter = linux_mod.LinuxAdapter()
    assert adapter.get_active_window_info() is None
    assert adapter.get_idle_seconds() is None
    caps = adapter.get_capabilities()
    assert caps.foreground_window_tracking is False
    assert caps.idle_time_detection is False


def test_linux_wayland_degraded(monkeypatch, caplog) -> None:
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setattr(linux_mod.shutil, "which", lambda cmd: f"/usr/bin/{cmd}")

    adapter = linux_mod.LinuxAdapter()
    with caplog.at_level(logging.WARNING, logger="gdfo.adapters.linux"):
        assert adapter.get_active_window_info() is None
        assert adapter.get_active_window_info() is None  # warning emitted only once
        assert adapter.get_idle_seconds() is None

    caps = adapter.get_capabilities()
    assert adapter.is_wayland is True
    assert caps.foreground_window_tracking is False
    assert caps.idle_time_detection is False
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "wayland" in warnings[0].lower()


def test_linux_platform_name() -> None:
    assert linux_mod.LinuxAdapter().platform_name == "linux"


def test_capabilities_linux_x11_full(monkeypatch) -> None:
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.setattr(
        linux_mod.shutil,
        "which",
        lambda cmd: f"/usr/bin/{cmd}" if cmd in ("xdotool", "xprintidle", "git") else None,
    )
    caps = linux_mod.LinuxAdapter().get_capabilities()
    assert caps.foreground_window_tracking is True
    assert caps.idle_time_detection is True


# === macOS tests ===


def test_macos_nsworkspace_foreground(monkeypatch) -> None:
    monkeypatch.setattr(macos_mod, "_backend_logged", False)
    fake_url = SimpleNamespace(path=lambda: "/Applications/Safari.app/Contents/MacOS/Safari")
    fake_app = SimpleNamespace(
        localizedName=lambda: "Safari",
        processIdentifier=lambda: 789,
        bundleIdentifier=lambda: "com.apple.Safari",
        executableURL=lambda: fake_url,
    )
    fake_workspace = SimpleNamespace(frontmostApplication=lambda: fake_app)
    fake_nsworkspace = SimpleNamespace(sharedWorkspace=lambda: fake_workspace)
    monkeypatch.setitem(sys.modules, "AppKit", SimpleNamespace(NSWorkspace=fake_nsworkspace))

    adapter = macos_mod.MacOSAdapter()
    info = adapter.get_active_window_info()
    assert info is not None
    assert info.process_name == "Safari"
    assert info.pid == 789
    assert info.window_title_redacted == "com.apple.Safari"
    assert info.exe_path == "/Applications/Safari.app/Contents/MacOS/Safari"


def test_macos_lsappinfo_fallback(monkeypatch) -> None:
    monkeypatch.setattr(macos_mod, "_backend_logged", False)
    monkeypatch.setitem(sys.modules, "AppKit", None)  # forces ImportError
    monkeypatch.setattr(
        macos_mod.shutil,
        "which",
        lambda cmd: "/usr/bin/lsappinfo" if cmd == "lsappinfo" else None,
    )

    def _fake_run(args, **_kw):
        if "front" in args:
            return _fake_completed("ASN:0x0-0x1234:\n")
        if "info" in args:
            return _fake_completed('"LSDisplayName"="Terminal"\n"pid"=4321\n')
        return _fake_completed(returncode=1)

    monkeypatch.setattr(macos_mod.subprocess, "run", _fake_run)

    adapter = macos_mod.MacOSAdapter()
    info = adapter.get_active_window_info()
    assert info is not None
    assert info.process_name == "Terminal"
    assert info.pid == 4321


def test_macos_quartz_idle(monkeypatch) -> None:
    fake_quartz = SimpleNamespace(
        CGEventSourceSecondsSinceLastEventType=lambda _state, _ev: 12.5,
        kCGEventSourceStateHIDSystemState=1,
    )
    monkeypatch.setitem(sys.modules, "Quartz", fake_quartz)

    adapter = macos_mod.MacOSAdapter()
    assert adapter.get_idle_seconds() == 12.5


def test_macos_ioreg_fallback(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "Quartz", None)  # forces ImportError
    monkeypatch.setattr(
        macos_mod.shutil,
        "which",
        lambda cmd: "/usr/sbin/ioreg" if cmd == "ioreg" else None,
    )
    monkeypatch.setattr(
        macos_mod.subprocess,
        "run",
        lambda args, **_kw: _fake_completed('  "HIDIdleTime" = 7500000000\n'),
    )

    adapter = macos_mod.MacOSAdapter()
    assert adapter.get_idle_seconds() == 7.0


def test_macos_platform_name() -> None:
    assert macos_mod.MacOSAdapter().platform_name == "macos"


def test_capabilities_macos_full(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "AppKit", SimpleNamespace(NSWorkspace=object()))
    monkeypatch.setitem(sys.modules, "Quartz", SimpleNamespace())

    caps = macos_mod.MacOSAdapter().get_capabilities()
    assert caps.foreground_window_tracking is True
    assert caps.idle_time_detection is True


# === Regression tests ===


def test_windows_adapter_unchanged(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    adapter = adapters_mod.get_os_adapter()
    assert isinstance(adapter, WindowsAdapter)
    for mod_name in ("AppKit", "Quartz", "Xlib"):
        assert mod_name not in sys.modules or sys.modules[mod_name] is None

    monkeypatch.setattr(sys, "platform", "darwin")
    assert isinstance(adapters_mod.get_os_adapter(), macos_mod.MacOSAdapter)

    monkeypatch.setattr(sys, "platform", "linux")
    assert isinstance(adapters_mod.get_os_adapter(), linux_mod.LinuxAdapter)
