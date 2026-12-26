"""Phase 5 cross-platform tests: OS-aware executable identity and sensitive-app exclusions."""

from __future__ import annotations

import importlib
import plistlib
import re
import sys
from pathlib import Path

import gdfo.core.security as security_mod
import gdfo.monitoring.app_access_manager as aam_mod


def test_windows_publisher_unchanged(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    fake_exe = tmp_path / "app.exe"
    fake_exe.write_bytes(b"MZ-fake-binary")
    monkeypatch.setattr(aam_mod, "get_windows_publisher", lambda _p: "Acer Incorporated")

    ident = aam_mod.get_executable_identity(fake_exe)
    assert ident["publisher"] == "Acer Incorporated"
    assert ident["company_name"] == "Acer Incorporated"
    assert re.fullmatch(r"[0-9a-f]{64}", ident["sha256"])


def test_linux_identity_from_proc(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    fake_bin = tmp_path / "code"
    fake_bin.write_bytes(b"\x7fELF-fake")

    orig_read_text = Path.read_text

    def _fake_read_text(self: Path, *args, **kwargs) -> str:
        if str(self).replace("\\", "/") == "/proc/4321/comm":
            return "code-oss\n"
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", _fake_read_text)

    ident = aam_mod.get_executable_identity(fake_bin, pid=4321)
    assert ident["app_name"] == "code-oss"
    assert ident["publisher"] == "UNKNOWN"
    assert re.fullmatch(r"[0-9a-f]{64}", ident["sha256"])


def test_macos_identity_from_plist(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    app_bundle = tmp_path / "Foo.app"
    macos_bin = app_bundle / "Contents" / "MacOS" / "Foo"
    info_plist = app_bundle / "Contents" / "Info.plist"
    macos_bin.parent.mkdir(parents=True, exist_ok=True)
    macos_bin.write_bytes(b"\xcf\xfa\xed\xfe-macho")
    with info_plist.open("wb") as fh:
        plistlib.dump(
            {"CFBundleIdentifier": "com.example.foo", "CFBundleName": "Foo"},
            fh,
        )

    ident = aam_mod.get_executable_identity(macos_bin)
    assert ident["bundle_id"] == "com.example.foo"
    assert ident["app_name"] == "Foo"
    assert ident["publisher"] == "UNKNOWN"
    assert re.fullmatch(r"[0-9a-f]{64}", ident["sha256"])


def test_macos_identity_missing_plist(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    macos_bin = tmp_path / "Bar.app" / "Contents" / "MacOS" / "Bar"
    macos_bin.parent.mkdir(parents=True, exist_ok=True)
    macos_bin.write_bytes(b"\xcf\xfa\xed\xfe-macho")

    ident = aam_mod.get_executable_identity(macos_bin)
    assert ident["app_name"] == "Bar"
    assert ident["bundle_id"] == ""
    assert ident["publisher"] == "UNKNOWN"

    # Non-existent file must not raise
    missing = aam_mod.get_executable_identity(tmp_path / "Missing.app" / "Contents" / "MacOS" / "Missing")
    assert missing["publisher"] == "UNKNOWN"
    assert missing["sha256"] == ""


def test_sensitive_apps_linux(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    assert aam_mod.is_sensitive_app("keepassxc", "/usr/bin/keepassxc") is True
    assert aam_mod.is_sensitive_app("firefox", "/usr/bin/firefox") is False
    assert security_mod.default_excluded_apps_for_platform() == [
        "1password",
        "bitwarden",
        "keepassxc",
        "keepass",
    ]


def test_sensitive_apps_macos(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    assert aam_mod.is_sensitive_app("1Password", "/Applications/1Password.app/Contents/MacOS/1Password") is True
    assert aam_mod.is_sensitive_app("com.1password.1password", "/Applications/1Password.app") is True
    assert aam_mod.is_sensitive_app("Safari", "/Applications/Safari.app/Contents/MacOS/Safari") is False


def test_sensitive_apps_windows_unchanged(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    assert aam_mod.is_sensitive_app("1password.exe", r"C:\Program Files\1Password\1password.exe") is True
    assert aam_mod.is_sensitive_app("notepad.exe", r"C:\Windows\System32\notepad.exe") is False


def test_windows_exclusion_list_unchanged(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    assert aam_mod.get_sensitive_apps_for_platform() == {
        "1password.exe",
        "bitwarden.exe",
        "keepass.exe",
        "keepassxc.exe",
    }
    assert set(security_mod.default_excluded_apps_for_platform()) == {
        "1password.exe",
        "bitwarden.exe",
        "keepass.exe",
        "keepassxc.exe",
    }


def test_no_top_level_platform_imports(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setitem(sys.modules, "winreg", None)
    monkeypatch.setitem(sys.modules, "ctypes", None)
    reloaded = importlib.reload(aam_mod)
    assert hasattr(reloaded, "get_executable_identity")
    assert hasattr(reloaded, "is_sensitive_app")
