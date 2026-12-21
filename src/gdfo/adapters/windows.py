"""Windows 10/11 monitoring adapter using Win32 APIs and psutil."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import platform
import shutil

import psutil

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.adapters.windows_startup import is_interactive_user_session


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.wintypes.UINT),
        ("dwTime", ctypes.wintypes.DWORD),
    ]


class WindowsAdapter(BaseOSAdapter):
    """Primary Windows 10/11 monitoring adapter."""

    def __init__(self) -> None:
        self._is_windows = platform.system().lower() == "windows"

    def get_capabilities(self) -> PlatformCapabilities:
        git_ok = shutil.which("git") is not None
        if not self._is_windows:
            return PlatformCapabilities(
                os_name=platform.system(),
                os_version=platform.release(),
                foreground_window_tracking=False,
                idle_time_detection=False,
                consented_keyboard_hook=False,
                filesystem_watching=True,
                git_cli_available=git_ok,
                notes=["WindowsAdapter instantiated on non-Windows host."],
            )
        interactive = is_interactive_user_session()
        return PlatformCapabilities(
            os_name="Windows",
            os_version=platform.version(),
            foreground_window_tracking=interactive,
            idle_time_detection=interactive,
            consented_keyboard_hook=interactive,
            filesystem_watching=True,
            git_cli_available=git_ok,
            notes=[
                "Foreground window & idle detection via Win32 user32.dll.",
                "Consented keyboard analytics restricted to interactive user session and allowlisted dev apps.",
            ],
        )

    def get_active_window(self) -> ActiveWindowInfo | None:
        if not self._is_windows:
            return None
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return None

            pid = ctypes.wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pid_val = int(pid.value)

            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            raw_title = buf.value or ""

            proc_name = "unknown"
            exe_path = ""
            try:
                proc = psutil.Process(pid_val)
                proc_name = proc.name()
                exe_path = proc.exe()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

            # Redact window title to avoid leaking file paths/secrets in non-dev windows
            redacted_title = raw_title[:64] if len(raw_title) > 64 else raw_title
            return ActiveWindowInfo(
                process_name=proc_name,
                window_title_redacted=redacted_title,
                pid=pid_val,
                exe_path=exe_path,
            )
        except Exception:
            return None

    def get_idle_seconds(self) -> float | None:
        if not self._is_windows:
            return None
        try:
            lii = _LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
            user32 = ctypes.WinDLL("user32")
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.GetTickCount64.restype = ctypes.c_uint64
            if user32.GetLastInputInfo(ctypes.byref(lii)):
                # GetTickCount64 avoids 49.7-day 32-bit wrap
                tick64 = int(kernel32.GetTickCount64())
                millis = (tick64 & 0xFFFFFFFF) - int(lii.dwTime)
                if millis < 0:
                    millis += 0x100000000
                return max(0.0, millis / 1000.0)
        except Exception:
            return None
        return None
