"""Windows startup registry integration and interactive user-session checks."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import os
import platform
import sys
from pathlib import Path

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_REG_VALUE = "GDFO"


def is_interactive_user_session() -> bool:
    """Return True if running in an interactive Windows desktop session (not Session 0 service)."""
    if platform.system().lower() != "windows":
        return True
    try:
        pid = os.getpid()
        session_id = ctypes.wintypes.DWORD(0)
        ok = ctypes.windll.kernel32.ProcessIdToSessionId(pid, ctypes.byref(session_id))
        if ok:
            return session_id.value > 0
    except Exception:
        pass
    return True


class WindowsStartupManager:
    """Manages per-user 'Start with Windows' registration via HKCU Run."""

    def __init__(self, value_name: str = APP_REG_VALUE) -> None:
        self.value_name = value_name

    @staticmethod
    def default_startup_command() -> str:
        exe = Path(sys.executable).resolve()
        if getattr(sys, "frozen", False):
            return f'"{exe}" --minimized'
        return f'"{exe}" -m gdfo.main --minimized'

    def is_startup_enabled(self) -> bool:
        if platform.system().lower() != "windows":
            return False
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, self.value_name)
                return bool(str(val).strip())
        except FileNotFoundError:
            return False
        except OSError:
            return False

    def set_startup_enabled(self, enabled: bool, command_line: str | None = None) -> tuple[bool, str]:
        if platform.system().lower() != "windows":
            return False, "Windows startup registry is only supported on Windows."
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
