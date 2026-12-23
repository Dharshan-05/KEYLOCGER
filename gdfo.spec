# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [
    ("config/default_config.json", "config"),
    ("assets/gdfo.ico", "assets"),
]
binaries = []
hiddenimports = [
    "gdfo",
    "gdfo.keypen",
    "gdfo.adapters.windows",
    "gdfo.adapters.windows_startup",
    "gdfo.monitoring.app_access_manager",
    "gdfo.ui.app_access_page",
    "psutil",
    "pynput",
    "pynput.keyboard",
    "pynput.keyboard._win32",
    "pynput.mouse._win32",
    "tzdata",
    "zoneinfo",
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
    a.binaries,
    a.datas,
    [],
    name="GDFO",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/gdfo.ico",
    version="build/version_info.txt",
)
