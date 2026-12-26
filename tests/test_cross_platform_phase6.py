"""Phase 6 cross-platform packaging asset, spec, script, and documentation tests."""

from __future__ import annotations

import ast
import plistlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_pyinstaller_specs_parse_and_reference_entry() -> None:
    for spec_name, expected_bundle_id in (
        ("gdfo-macos.spec", "com.blackverse.gdfo"),
        ("gdfo-linux.spec", None),
    ):
        spec_path = REPO_ROOT / spec_name
        assert spec_path.exists(), f"Missing {spec_name}"
        text = spec_path.read_text(encoding="utf-8")
        ast.parse(text, filename=spec_name)
        assert "src/gdfo/main.py" in text
        assert "config/default_config.json" in text
        assert "gdfo.keypen" in text
        assert "reportlab" in text
        assert "pynput" in text
        if expected_bundle_id:
            assert expected_bundle_id in text
            assert "BUNDLE(" in text
            assert "GDFO.app" in text


def test_packaging_desktop_and_plist_valid() -> None:
    desktop_path = REPO_ROOT / "packaging" / "gdfo.desktop"
    assert desktop_path.exists()
    desktop_text = desktop_path.read_text(encoding="utf-8")
    assert "[Desktop Entry]" in desktop_text
    assert "Type=Application" in desktop_text
    assert "Exec=GDFO" in desktop_text
    assert "X-GNOME-Autostart-enabled=true" in desktop_text

    plist_path = REPO_ROOT / "packaging" / "com.blackverse.gdfo.plist"
    assert plist_path.exists()
    with plist_path.open("rb") as fh:
        plist_data = plistlib.load(fh)
    assert plist_data["Label"] == "com.blackverse.gdfo"
    assert plist_data["RunAtLoad"] is True
    assert isinstance(plist_data["ProgramArguments"], list) and plist_data["ProgramArguments"]


def test_packaging_scripts_use_lf_and_shebang() -> None:
    for script_name in ("make_dmg.sh", "make_appimage.sh"):
        path = REPO_ROOT / "packaging" / script_name
        assert path.exists(), f"Missing {script_name}"
        raw = path.read_bytes()
        assert b"\r\n" not in raw, f"{script_name} must use LF line endings"
        text = raw.decode("utf-8")
        assert text.startswith("#!/usr/bin/env bash\n")
        assert "set -euo pipefail" in text
        assert "pyinstaller" in text


def test_requirements_files_and_readme_cross_platform_section() -> None:
    mac_req = (REPO_ROOT / "requirements-macos.txt").read_text(encoding="utf-8")
    linux_req = (REPO_ROOT / "requirements-linux.txt").read_text(encoding="utf-8")
    assert "-r requirements.txt" in mac_req
    assert "pyobjc-framework-Cocoa" in mac_req
    assert "pyobjc-framework-Quartz" in mac_req
    assert "-r requirements.txt" in linux_req
    assert "python-xlib" in linux_req

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    # Existing Windows content preserved
    assert "Installation (Windows 10/11 x64)" in readme
    assert "KEYLOCGER-Setup.exe" in readme
    # Cross-platform section added
    assert "Cross-Platform Support (macOS & Linux)" in readme
    assert "Wayland" in readme
    assert "make_dmg.sh" in readme
    assert "make_appimage.sh" in readme
