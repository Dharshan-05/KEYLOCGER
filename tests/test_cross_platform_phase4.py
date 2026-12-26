"""Phase 4 cross-platform tests: Windows Registry, macOS LaunchAgents, and Linux XDG autostart."""

from __future__ import annotations

import importlib
import plistlib
import sys
from pathlib import Path
from types import SimpleNamespace

import gdfo.adapters.windows_startup as startup_mod


class _FakeRegKey:
    def __init__(self, store: dict[str, str]) -> None:
        self._store = store

    def __enter__(self) -> _FakeRegKey:
        return self

    def __exit__(self, *_exc) -> None:
        return None


def _make_fake_winreg(store: dict[str, str]):
    def _open_key(_root, _path, _reserved, _access):
        return _FakeRegKey(store)

    def _create_key_ex(_root, _path, _reserved, _access):
        return _FakeRegKey(store)

    def _query_value_ex(_key, name):
        if name not in store:
            raise FileNotFoundError(name)
        return store[name], 1

    def _set_value_ex(_key, name, _reserved, _reg_type, value):
        store[name] = value

    def _delete_value(_key, name):
        if name not in store:
            raise FileNotFoundError(name)
        del store[name]

    return SimpleNamespace(
        HKEY_CURRENT_USER=0x80000001,
        KEY_READ=0x20019,
        KEY_WRITE=0x20006,
        REG_SZ=1,
        OpenKey=_open_key,
        CreateKeyEx=_create_key_ex,
        QueryValueEx=_query_value_ex,
        SetValueEx=_set_value_ex,
        DeleteValue=_delete_value,
    )


def _patch_home(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))


def test_linux_autostart_creates_desktop_file(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    _patch_home(monkeypatch, tmp_path)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)

    mgr = startup_mod.WindowsStartupManager()
    desktop = tmp_path / ".config" / "autostart" / "gdfo.desktop"

    assert mgr.is_startup_enabled() is False
    assert mgr.set_startup_enabled(True) is True
    assert desktop.exists()
    content = desktop.read_text(encoding="utf-8")
    assert "[Desktop Entry]" in content
    assert "Exec=" in content
    assert "X-GNOME-Autostart-enabled=true" in content
    assert mgr.is_startup_enabled() is True

    # Hidden=true marks autostart disabled
    desktop.write_text(content + "Hidden=true\n", encoding="utf-8")
    assert mgr.is_startup_enabled() is False

    assert mgr.set_startup_enabled(False) is True
    assert not desktop.exists()
    assert mgr.is_startup_enabled() is False


def test_linux_autostart_honors_xdg_config_home(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    _patch_home(monkeypatch, tmp_path / "home")
    xdg_dir = tmp_path / "custom_xdg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg_dir))

    mgr = startup_mod.WindowsStartupManager()
    assert mgr.set_startup_enabled(True) is True
    desktop = xdg_dir / "autostart" / "gdfo.desktop"
    assert desktop.exists()
    assert not (tmp_path / "home" / ".config" / "autostart" / "gdfo.desktop").exists()
    assert mgr.is_startup_enabled() is True


def test_macos_autostart_creates_plist(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    _patch_home(monkeypatch, tmp_path)
    monkeypatch.setattr(startup_mod.shutil, "which", lambda _cmd: None)

    mgr = startup_mod.WindowsStartupManager()
    plist_path = tmp_path / "Library" / "LaunchAgents" / "com.blackverse.gdfo.plist"

    assert mgr.is_startup_enabled() is False
    assert mgr.set_startup_enabled(True) is True
    assert plist_path.exists()
    assert mgr.is_startup_enabled() is True

    with plist_path.open("rb") as fh:
        data = plistlib.load(fh)
    assert data["Label"] == "com.blackverse.gdfo"
    assert data["RunAtLoad"] is True
    assert isinstance(data["ProgramArguments"], list) and len(data["ProgramArguments"]) >= 1

    assert mgr.set_startup_enabled(False) is True
    assert not plist_path.exists()
    assert mgr.is_startup_enabled() is False


def test_macos_launchctl_called_when_available(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    _patch_home(monkeypatch, tmp_path)
    monkeypatch.setattr(
        startup_mod.shutil,
        "which",
        lambda cmd: "/bin/launchctl" if cmd == "launchctl" else None,
    )
    calls: list[list[str]] = []

    def _fake_run(args, **_kw):
        calls.append(list(args))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(startup_mod.subprocess, "run", _fake_run)

    mgr = startup_mod.WindowsStartupManager()
    assert mgr.set_startup_enabled(True) is True
    assert mgr.set_startup_enabled(False) is True
    assert len(calls) == 2
    assert calls[0][:3] == ["/bin/launchctl", "load", "-w"]
    assert calls[1][:3] == ["/bin/launchctl", "unload", "-w"]


def test_windows_registry_behavior_unchanged(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    _patch_home(monkeypatch, tmp_path)
    store: dict[str, str] = {}
    monkeypatch.setitem(sys.modules, "winreg", _make_fake_winreg(store))

    mgr = startup_mod.WindowsStartupManager()
    assert mgr.is_startup_enabled() is False
    ok, msg = mgr.set_startup_enabled(True)
    assert ok is True
    assert "Enabled Start with Windows" in msg
    assert store["GDFO"] == mgr.default_startup_command()
    assert mgr.is_startup_enabled() is True

    ok_off, msg_off = mgr.set_startup_enabled(False)
    assert ok_off is True
    assert "Disabled Start with Windows" in msg_off
    assert "GDFO" not in store
    assert mgr.is_startup_enabled() is False


def test_facade_dispatch(monkeypatch, tmp_path: Path) -> None:
    _patch_home(monkeypatch, tmp_path)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(startup_mod.shutil, "which", lambda _cmd: None)
    plist_path = tmp_path / "Library" / "LaunchAgents" / "com.blackverse.gdfo.plist"
    desktop_path = tmp_path / ".config" / "autostart" / "gdfo.desktop"

    # Windows
    store: dict[str, str] = {}
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", _make_fake_winreg(store))
    assert isinstance(startup_mod.get_startup_manager(), startup_mod.WindowsStartupManager)
    startup_mod.WindowsStartupManager().set_startup_enabled(True)
    assert "GDFO" in store
    assert not plist_path.exists()
    assert not desktop_path.exists()

    # macOS
    monkeypatch.setattr(sys, "platform", "darwin")
    assert isinstance(startup_mod.get_startup_manager(), startup_mod.MacStartupManager)
    startup_mod.WindowsStartupManager().set_startup_enabled(True)
    assert plist_path.exists()
    assert not desktop_path.exists()

    # Linux
    monkeypatch.setattr(sys, "platform", "linux")
    assert isinstance(startup_mod.get_startup_manager(), startup_mod.LinuxStartupManager)
    startup_mod.WindowsStartupManager().set_startup_enabled(True)
    assert desktop_path.exists()


def test_no_top_level_platform_imports(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setitem(sys.modules, "winreg", None)
    reloaded = importlib.reload(startup_mod)
    assert hasattr(reloaded, "WindowsStartupManager")
    assert hasattr(reloaded, "MacStartupManager")
    assert hasattr(reloaded, "LinuxStartupManager")
