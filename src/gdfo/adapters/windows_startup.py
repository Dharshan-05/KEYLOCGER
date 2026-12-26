"""Cross-platform startup/autostart integration (Windows Registry, macOS LaunchAgents, Linux XDG)."""

from __future__ import annotations

import logging
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_REG_VALUE = "GDFO"
MACOS_LAUNCH_AGENT_LABEL = "com.blackverse.gdfo"
MACOS_PLIST_NAME = f"{MACOS_LAUNCH_AGENT_LABEL}.plist"
LINUX_DESKTOP_NAME = "gdfo.desktop"


def _resolve_launch_command() -> list[str]:
    """Return a deterministic command list to launch GDFO at user login."""
    if getattr(sys, "frozen", False):
        exe = sys.executable
        if sys.platform == "darwin" and ".app/Contents/MacOS/" not in exe:
            exe_path = Path(exe).resolve()
            for parent in exe_path.parents:
                if parent.suffix == ".app":
                    candidate = parent / "Contents" / "MacOS" / parent.stem
                    if candidate.exists():
                        return [str(candidate)]
                    break
        return [exe]

    repo_root = Path(__file__).resolve().parents[3]
    for rel in ("main.py", "src/gdfo/main.py"):
        launcher = repo_root / rel
        if launcher.exists():
            return [sys.executable, str(launcher)]
    return [sys.executable, "-m", "gdfo.main"]


def is_interactive_user_session() -> bool:
    """Return True if running in an interactive Windows desktop session (not Session 0 service)."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        import ctypes.wintypes

        pid = os.getpid()
        session_id = ctypes.wintypes.DWORD(0)
        ok = ctypes.windll.kernel32.ProcessIdToSessionId(pid, ctypes.byref(session_id))
        if ok:
            return session_id.value > 0
    except Exception:
        pass
    return True


class MacStartupManager:
    """Manages per-user macOS LaunchAgent autostart plist."""

    def __init__(self, label: str = MACOS_LAUNCH_AGENT_LABEL) -> None:
        self.label = label

    @property
    def plist_path(self) -> Path:
        return Path.home() / "Library" / "LaunchAgents" / f"{self.label}.plist"

    def is_startup_enabled(self) -> bool:
        try:
            return self.plist_path.exists()
        except OSError:
            return False

    def set_startup_enabled(self, enabled: bool, command_line: str | None = None) -> bool:
        path = self.plist_path
        launchctl = shutil.which("launchctl")
        try:
            if enabled:
                prog_args = shlex.split(command_line) if command_line else _resolve_launch_command()
                payload: dict[str, Any] = {
                    "Label": self.label,
                    "ProgramArguments": prog_args,
                    "RunAtLoad": True,
                }
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("wb") as fh:
                    plistlib.dump(payload, fh)
                if launchctl:
                    try:
                        subprocess.run(
                            [launchctl, "load", "-w", str(path)],
                            capture_output=True,
                            text=True,
                            timeout=5.0,
                            check=False,
                        )
                    except Exception as exc:
                        logger.warning("launchctl load failed (plist was written): %s", exc)
                return True

            if launchctl:
                try:
                    subprocess.run(
                        [launchctl, "unload", "-w", str(path)],
                        capture_output=True,
                        text=True,
                        timeout=5.0,
                        check=False,
                    )
                except Exception as exc:
                    logger.warning("launchctl unload failed: %s", exc)
            if path.exists():
                path.unlink()
            return True
        except Exception as exc:
            logger.exception("Failed to update macOS LaunchAgent %s: %s", path, exc)
            return False


class LinuxStartupManager:
    """Manages per-user Linux XDG autostart .desktop entry."""

    def __init__(self, filename: str = LINUX_DESKTOP_NAME) -> None:
        self.filename = filename

    @property
    def desktop_path(self) -> Path:
        xdg_cfg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg_cfg) if xdg_cfg else (Path.home() / ".config")
        return base / "autostart" / self.filename

    def is_startup_enabled(self) -> bool:
        path = self.desktop_path
        try:
            if not path.exists():
                return False
            content = path.read_text(encoding="utf-8", errors="replace")
            return "Hidden=true" not in content
        except OSError:
            return False

    def set_startup_enabled(self, enabled: bool, command_line: str | None = None) -> bool:
        path = self.desktop_path
        try:
            if enabled:
                exec_cmd = command_line or " ".join(shlex.quote(arg) for arg in _resolve_launch_command())
                content = (
                    "[Desktop Entry]\n"
                    "Type=Application\n"
                    "Name=GDFO (Global Digital Forensics & Observation)\n"
                    "Comment=BLACKVERSE system-wide aggregate keyboard & app activity monitor\n"
                    f"Exec={exec_cmd}\n"
                    "Terminal=false\n"
                    "X-GNOME-Autostart-enabled=true\n"
                )
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                try:
                    os.chmod(path, 0o644)
                except OSError:
                    pass
                return True

            if path.exists():
                path.unlink()
            return True
        except Exception as exc:
            logger.exception("Failed to update Linux autostart entry %s: %s", path, exc)
            return False


class WindowsStartupManager:
    """Cross-platform facade managing per-user login autostart (HKCU Run on Windows, LaunchAgents on macOS, XDG on Linux)."""

    def __init__(self, value_name: str = APP_REG_VALUE) -> None:
        self.value_name = value_name

    @staticmethod
    def default_startup_command() -> str:
        exe = Path(sys.executable).resolve()
        if getattr(sys, "frozen", False):
            return f'"{exe}" --minimized'
        return f'"{exe}" -m gdfo.main --minimized'

    def is_startup_enabled(self) -> bool:
        if sys.platform == "darwin":
            return MacStartupManager().is_startup_enabled()
        if sys.platform != "win32":
            return LinuxStartupManager().is_startup_enabled()

        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, self.value_name)
                return bool(str(val).strip())
        except FileNotFoundError:
            return False
        except OSError:
            return False

    def set_startup_enabled(
        self,
        enabled: bool,
        command_line: str | None = None,
    ) -> tuple[bool, str] | bool:
        if sys.platform == "darwin":
            return MacStartupManager().set_startup_enabled(enabled, command_line=command_line)
        if sys.platform != "win32":
            return LinuxStartupManager().set_startup_enabled(enabled, command_line=command_line)

        import winreg

        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_WRITE) as key:
                if enabled:
                    cmd = command_line or self.default_startup_command()
                    winreg.SetValueEx(key, self.value_name, 0, winreg.REG_SZ, cmd)
                    return True, f"Enabled Start with Windows: {cmd}"
                try:
                    winreg.DeleteValue(key, self.value_name)
                except FileNotFoundError:
                    pass
                return True, "Disabled Start with Windows."
        except OSError as exc:
            return False, f"Failed to update Windows startup registry: {exc}"


def get_startup_manager() -> WindowsStartupManager | MacStartupManager | LinuxStartupManager:
    """Return a platform-appropriate startup manager instance."""
    if sys.platform == "win32":
        return WindowsStartupManager()
    if sys.platform == "darwin":
        return MacStartupManager()
    return LinuxStartupManager()
