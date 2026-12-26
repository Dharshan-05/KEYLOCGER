# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for macOS .app bundle (run on macOS with Python + PyInstaller)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all

_icns_path = Path("assets/gdfo.icns")
_exe_icon = str(_icns_path) if _icns_path.exists() else "assets/gdfo.ico"
_bundle_icon = str(_icns_path) if _icns_path.exists() else None

datas = [
    ("config/default_config.json", "config"),
    ("assets/gdfo.ico", "assets"),
]
if _icns_path.exists():
    datas.append(("assets/gdfo.icns", "assets"))

binaries = []
hiddenimports = [
    "gdfo",
    "gdfo.keypen",
    "gdfo.adapters.macos",
    "gdfo.adapters.windows_startup",
    "gdfo.core.platform_caps",
    "gdfo.monitoring.app_access_manager",
    "gdfo.ui.app_access_page",
    "pynput",
    "pynput.keyboard",
    "pynput.keyboard._darwin",
    "pynput.mouse._darwin",
    "reportlab",
    "reportlab.graphics.barcode",
    "PIL",
    "psutil",
    "zoneinfo",
    "tzdata",
    "AppKit",
    "Quartz",
]

for pkg in ("reportlab",):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ["src/gdfo/main.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GDFO",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # Note: macOS ideally uses assets/gdfo.icns; provide it for native app icon support.
    icon=_exe_icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="GDFO",
)

app = BUNDLE(
    coll,
    name="GDFO.app",
    icon=_bundle_icon,
    bundle_identifier="com.blackverse.gdfo",
    info_plist={
        "CFBundleName": "GDFO",
        "CFBundleDisplayName": "GDFO — Global Digital Forensics & Observation",
        "CFBundleShortVersionString": "0.3.1",
        "CFBundleVersion": "0.3.1",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
        "NSAppleEventsUsageDescription": (
            "GDFO monitors foreground applications and aggregate keyboard metadata "
            "for forensic reporting."
        ),
    },
)
