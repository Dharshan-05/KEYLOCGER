"""Phase 1 cross-platform tests: OS paths, platform capabilities, and POSIX keypen callbacks."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from types import SimpleNamespace

from pynput.keyboard import Key, KeyCode

import gdfo.core.paths as paths_mod
import gdfo.core.platform_caps as caps_mod
import gdfo.keypen as keypen_mod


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


def test_persistent_data_dir_per_platform(monkeypatch, tmp_path):
    fake_home = tmp_path / "home"
    fake_local = tmp_path / "LocalAppData"
    fake_xdg_data = tmp_path / "xdg_data"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: fake_home))

    # Windows
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(fake_local))
    assert paths_mod.get_persistent_data_dir() == fake_local / "GDFO"
    assert not (fake_local / "GDFO").exists()

    # macOS
    monkeypatch.setattr(sys, "platform", "darwin")
    assert paths_mod.get_persistent_data_dir() == fake_home / "Library" / "Application Support" / "GDFO"
    assert not (fake_home / "Library" / "Application Support" / "GDFO").exists()

    # Linux with XDG_DATA_HOME set
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(fake_xdg_data))
    assert paths_mod.get_persistent_data_dir() == fake_xdg_data / "gdfo"
    assert not (fake_xdg_data / "gdfo").exists()

    # Linux fallback when XDG_DATA_HOME unset/empty
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert paths_mod.get_persistent_data_dir() == fake_home / ".local" / "share" / "gdfo"
    monkeypatch.setenv("XDG_DATA_HOME", "")
    assert paths_mod.get_persistent_data_dir() == fake_home / ".local" / "share" / "gdfo"


def test_config_and_log_dirs_per_platform(monkeypatch, tmp_path):
    fake_home = tmp_path / "home"
    fake_local = tmp_path / "LocalAppData"
    fake_xdg_data = tmp_path / "xdg_data"
    fake_xdg_cfg = tmp_path / "xdg_config"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: fake_home))

    # Windows
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(fake_local))
    assert paths_mod.get_config_dir() == fake_local / "GDFO" / "config"
    assert paths_mod.get_log_dir() == fake_local / "GDFO" / "logs"

    # macOS
    monkeypatch.setattr(sys, "platform", "darwin")
    assert paths_mod.get_config_dir() == fake_home / "Library" / "Application Support" / "GDFO" / "config"
    assert paths_mod.get_log_dir() == fake_home / "Library" / "Logs" / "GDFO"

    # Linux with XDG env vars set
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(fake_xdg_data))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(fake_xdg_cfg))
    assert paths_mod.get_config_dir() == fake_xdg_cfg / "gdfo"
    assert paths_mod.get_log_dir() == fake_xdg_data / "gdfo" / "logs"

    # Linux fallbacks
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert paths_mod.get_config_dir() == fake_home / ".config" / "gdfo"
    assert paths_mod.get_log_dir() == fake_home / ".local" / "share" / "gdfo" / "logs"


def test_platform_caps_windows(monkeypatch):
    caps_mod.reset_platform_capabilities_cache()
    monkeypatch.setattr(sys, "platform", "win32")
    caps = caps_mod.get_platform_capabilities()
    assert caps.platform_name == "windows"
    assert caps.is_wayland is False
    assert caps.can_capture_global_keyboard is True
    assert caps.can_track_foreground_app is True
    assert caps.can_measure_os_idle is True
    assert caps.supports_startup_registration is True
    assert caps.default_modifier_for_shortcuts == "CTRL"


def test_platform_caps_macos(monkeypatch):
    caps_mod.reset_platform_capabilities_cache()
    monkeypatch.setattr(sys, "platform", "darwin")
    caps = caps_mod.get_platform_capabilities()
    assert caps.platform_name == "macos"
    assert caps.is_wayland is False
    assert caps.can_capture_global_keyboard is True
    assert caps.can_track_foreground_app is True
    assert caps.can_measure_os_idle is True
    assert caps.supports_startup_registration is True
    assert caps.default_modifier_for_shortcuts == "CMD"


def test_platform_caps_linux_x11(monkeypatch):
    caps_mod.reset_platform_capabilities_cache()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.setattr(caps_mod.shutil, "which", lambda cmd: f"/usr/bin/{cmd}" if cmd in ("xdotool", "xprintidle") else None)
    caps = caps_mod.get_platform_capabilities()
    assert caps.platform_name == "linux"
    assert caps.is_wayland is False
    assert caps.can_capture_global_keyboard is True
    assert caps.can_track_foreground_app is True
    assert caps.can_measure_os_idle is True
    assert caps.supports_startup_registration is True
    assert caps.default_modifier_for_shortcuts == "CTRL"


def test_platform_caps_linux_wayland(monkeypatch, caplog):
    caps_mod.reset_platform_capabilities_cache()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setattr(caps_mod.shutil, "which", lambda _cmd: None)
    with caplog.at_level(logging.WARNING, logger="gdfo.core.platform_caps"):
        caps = caps_mod.get_platform_capabilities()
        # Second call uses cached singleton and must not emit a duplicate warning
        caps_again = caps_mod.get_platform_capabilities()
    assert caps is caps_again
    assert caps.platform_name == "linux"
    assert caps.is_wayland is True
    assert caps.can_capture_global_keyboard is False
    assert caps.can_track_foreground_app is False
    assert caps.default_modifier_for_shortcuts == "CTRL"
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "Wayland session detected" in warnings[0]


def test_keypen_posix_events(tmp_path, monkeypatch):
    created: list[_FakeListener] = []
    clock = [10.0]

    def _factory(on_press=None, on_release=None):
        inst = _FakeListener(on_press=on_press, on_release=on_release)
        created.append(inst)
        return inst

    # Ensure Windows-only helpers are NEVER called on POSIX
    def _fail_win(*_args, **_kwargs):
        raise AssertionError("Windows-only helper must not be called on POSIX")

    monkeypatch.setattr(keypen_mod, "Listener", _factory)
    monkeypatch.setattr(keypen_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(keypen_mod, "_active_listener", None)
    monkeypatch.setattr(keypen_mod, "_active_log_path", None)
    monkeypatch.setattr(keypen_mod, "_get_windows_lock_states", _fail_win)
    monkeypatch.setattr(keypen_mod, "_vk_to_char", _fail_win)

    # Linux branch
    monkeypatch.setattr(sys, "platform", "linux")
    linux_log = tmp_path / "posix_linux.txt"
    listener = keypen_mod.start_keypen_listener(linux_log)

    def _step(kind: str, key, dt: float = 0.05):
        clock[0] += dt
        if kind == "press":
            listener.on_press(key)
        else:
            listener.on_release(key)

    _step("press", KeyCode(char="a"))
    _step("press", KeyCode(char="a"), dt=0.010)  # rapid duplicate within 25 ms -> deduped
    _step("press", Key.space)
    _step("press", Key.enter)
    _step("press", Key.tab)
    _step("press", Key.backspace)
    _step("press", Key.f5)
    _step("press", Key.page_up)
    _step("press", Key.page_down)
    _step("press", Key.up)
    _step("press", Key.delete)
    # Alt must NOT trigger [cntrl+...]
    _step("press", Key.alt_l)
    _step("press", KeyCode(char="x"))
    _step("release", Key.alt_l)
    # Ctrl+C on Linux -> spaced [cntrl+C]
    _step("press", Key.ctrl_l)
    _step("press", KeyCode(char="c"))
    _step("release", Key.ctrl_l)
    listener.stop()

    linux_raw = linux_log.read_text(encoding="utf-8")
    assert linux_raw.startswith("a \n\t [BACKSPACE] ")
    assert "aa" not in linux_raw
    assert " [fn+F5] " in linux_raw
    assert " [PGUP] " in linux_raw
    assert " [PGDN] " in linux_raw
    assert " [UP] " in linux_raw
    assert " [DELETE] " in linux_raw
    assert "[cntrl+X]" not in linux_raw
    assert "x" in linux_raw
    assert " [cntrl+C] " in linux_raw

    # macOS branch: Cmd+V -> spaced [cntrl+V]
    monkeypatch.setattr(sys, "platform", "darwin")
    mac_log = tmp_path / "posix_macos.txt"
    mac_listener = keypen_mod.start_keypen_listener(mac_log)
    cmd_key = getattr(Key, "cmd", SimpleNamespace(name="cmd"))
    clock[0] += 0.05
    mac_listener.on_press(cmd_key)
    clock[0] += 0.05
    mac_listener.on_press(KeyCode(char="v"))
    clock[0] += 0.05
    mac_listener.on_release(cmd_key)
    mac_listener.stop()

    mac_raw = mac_log.read_text(encoding="utf-8")
    assert " [cntrl+V] " in mac_raw
