"""Windows Setup & Uninstaller wizard for GDFO — Global Digital Forensics & Observation."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import winreg
from pathlib import Path

APP_NAME = "GDFO — Global Digital Forensics & Observation"
APP_VERSION = "0.3.1"
PUBLISHER = "GDFO Forensics"
UNINSTALL_REG = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\GDFO"
RUN_REG = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _bundled_path(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / rel


def _create_shortcut(lnk_path: Path, target_exe: Path, icon_path: Path | None = None, args: str = "") -> None:
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{str(lnk_path)}'); "
        f"$s.TargetPath = '{str(target_exe)}'; "
        f"$s.WorkingDirectory = '{str(target_exe.parent)}'; "
        + (f"$s.Arguments = '{args}'; " if args else "")
        + (f"$s.IconLocation = '{str(icon_path)}'; " if icon_path and icon_path.exists() else "")
        + "$s.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        capture_output=True,
        check=False,
    )


def install_gdfo(
    install_dir: Path,
    create_desktop_shortcut: bool = True,
    create_start_menu: bool = True,
    start_with_windows: bool = False,
) -> Path:
    """Install GDFO.exe, shortcuts, optional startup entry, and ARP uninstall metadata."""
    install_dir.mkdir(parents=True, exist_ok=True)
    src_exe = _bundled_path("dist/GDFO.exe")
    if not src_exe.exists():
        src_exe = _bundled_path("GDFO.exe")
    if not src_exe.exists():
        raise FileNotFoundError("Embedded GDFO.exe payload not found.")

    dst_exe = install_dir / "GDFO.exe"
    shutil.copy2(src_exe, dst_exe)

    # Copy uninstaller / setup binary alongside installed app for ARP UninstallString
    uninstaller_exe = install_dir / "Uninstall_GDFO.exe"
    if getattr(sys, "frozen", False):
        shutil.copy2(Path(sys.executable), uninstaller_exe)

    if create_start_menu:
        sm_lnk = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk"
        _create_shortcut(sm_lnk, dst_exe, dst_exe)

    if create_desktop_shortcut:
        desk_lnk = Path.home() / "Desktop" / f"{APP_NAME}.lnk"
        _create_shortcut(desk_lnk, dst_exe, dst_exe)

    if start_with_windows:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_REG, 0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, "GDFO", 0, winreg.REG_SZ, f'"{dst_exe}" --minimized')

    # Register in Windows Installed Apps (preserves %LOCALAPPDATA%\GDFO data on uninstall)
    uninstall_cmd = f'"{uninstaller_exe}" --uninstall --silent' if uninstaller_exe.exists() else f'"{dst_exe}"'
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINSTALL_REG, 0, winreg.KEY_WRITE) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, PUBLISHER)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(dst_exe))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, uninstall_cmd)

    return dst_exe


def uninstall_gdfo(install_dir: Path | None = None) -> None:
    """Remove GDFO executable and shortcuts while preserving %LOCALAPPDATA%\\GDFO forensic databases."""
    if install_dir is None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG, 0, winreg.KEY_READ) as key:
                loc, _ = winreg.QueryValueEx(key, "InstallLocation")
                install_dir = Path(str(loc))
        except OSError:
            install_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "GDFO"

    for lnk in (
        Path.home() / "Desktop" / f"{APP_NAME}.lnk",
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk",
    ):
        if lnk.exists():
            try:
                lnk.unlink()
            except OSError:
                pass

    for reg_path, val_name in ((RUN_REG, "GDFO"),):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_WRITE) as key:
                winreg.DeleteValue(key, val_name)
        except OSError:
            pass

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG)
    except OSError:
        pass

    exe_path = install_dir / "GDFO.exe"
    if exe_path.exists():
        try:
            exe_path.unlink()
        except OSError:
            pass


def main(argv: list[str] | None = None) -> int:
    default_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Programs" / "GDFO"
    parser = argparse.ArgumentParser(description=f"{APP_NAME} Setup")
    parser.add_argument("--silent", action="store_true", help="Run non-interactive install/uninstall")
    parser.add_argument("--uninstall", action="store_true", help="Uninstall GDFO (preserves forensic DB)")
    parser.add_argument("--dir", default=str(default_dir), help="Target install directory")
    parser.add_argument("--no-desktop", action="store_true", help="Skip desktop shortcut")
    parser.add_argument("--startup", action="store_true", help="Enable Start with Windows")
    args = parser.parse_args(argv)

    if args.silent:
        if args.uninstall:
            uninstall_gdfo(Path(args.dir))
        else:
            install_gdfo(
                Path(args.dir),
                create_desktop_shortcut=not args.no_desktop,
                create_start_menu=True,
                start_with_windows=args.startup,
            )
        return 0

    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QFileDialog,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    app = QApplication(sys.argv)
    win = QWidget()
    win.setWindowTitle(f"{APP_NAME} v{APP_VERSION} Setup")
    win.resize(480, 260)
    lay = QVBoxLayout(win)

    lay.addWidget(QLabel(f"<b>{APP_NAME} (v{APP_VERSION})</b><br>Install standalone Windows executable (preserves existing forensic databases)."))
    dir_row = QHBoxLayout()
    dir_edit = QLineEdit(str(args.dir))
    btn_browse = QPushButton("Browse...")
    btn_browse.clicked.connect(lambda: (d := QFileDialog.getExistingDirectory(win, "Select Install Folder")) and dir_edit.setText(d))
    dir_row.addWidget(dir_edit)
    dir_row.addWidget(btn_browse)
    lay.addLayout(dir_row)

    chk_desk = QCheckBox("Create Desktop shortcut")
    chk_desk.setChecked(True)
    chk_sm = QCheckBox("Create Start Menu shortcut")
    chk_sm.setChecked(True)
    chk_run = QCheckBox("Start GDFO automatically with Windows (System Tray)")
    chk_run.setChecked(False)
    lay.addWidget(chk_desk)
    lay.addWidget(chk_sm)
    lay.addWidget(chk_run)

    btn_row = QHBoxLayout()
    btn_install = QPushButton("Install GDFO")
    btn_cancel = QPushButton("Cancel")

    def do_install() -> None:
        try:
            installed = install_gdfo(
                Path(dir_edit.text().strip()),
                create_desktop_shortcut=chk_desk.isChecked(),
                create_start_menu=chk_sm.isChecked(),
                start_with_windows=chk_run.isChecked(),
            )
            QMessageBox.information(win, "Installation Complete", f"GDFO installed successfully to:\n{installed}")
            win.close()
        except Exception as exc:
            QMessageBox.critical(win, "Installation Failed", str(exc))

    btn_install.clicked.connect(do_install)
    btn_cancel.clicked.connect(win.close)
    btn_row.addStretch()
    btn_row.addWidget(btn_install)
    btn_row.addWidget(btn_cancel)
    lay.addLayout(btn_row)

    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
