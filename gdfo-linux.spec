# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Linux onedir/AppImage bundle (run on Linux with Python + PyInstaller)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all

_png_icon = Path("assets/gdfo.png")
_exe_icon = str(_png_icon) if _png_icon.exists() else "assets/gdfo.ico"

datas = [
    ("config/default_config.json", "config"),
    ("assets/gdfo.ico", "assets"),
]
if _png_icon.exists():
    datas.append(("assets/gdfo.png", "assets"))

binaries = []
hiddenimports = [
    "gdfo",
    "gdfo.keypen",
    "gdfo.adapters.linux",
    "gdfo.adapters.windows_startup",
    "gdfo.core.platform_caps",
    "gdfo.monitoring.app_access_manager",
    "gdfo.ui.app_access_page",
    "pynput",
    "pynput.keyboard",
    "pynput.keyboard._xorg",
    "pynput.mouse._xorg",
    "reportlab",
    "reportlab.graphics.barcode",
    "PIL",
    "psutil",
    "zoneinfo",
    "tzdata",
    "Xlib",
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
