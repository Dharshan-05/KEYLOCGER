"""Linux OS adapter with X11 (xdotool / python-xlib / xprintidle / DBus) and Wayland handling."""

from __future__ import annotations

import importlib.util
import logging
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities

logger = logging.getLogger(__name__)


def _module_available(name: str) -> bool:
    """Safely check if a module is importable without importing it."""
    if name in sys.modules:
        return sys.modules[name] is not None
    try:
        return importlib.util.find_spec(name) is not None
    except (ValueError, ModuleNotFoundError):
        return False


def _read_proc_info(pid: int) -> tuple[str, str]:
    """Read /proc/<pid>/comm and /proc/<pid>/exe best-effort."""
    proc_name = ""
    exe_path = ""
    if pid > 0:
        try:
            proc_name = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            pass
        try:
            exe_path = os.readlink(f"/proc/{pid}/exe")
        except OSError:
            pass
    return proc_name, exe_path


class LinuxAdapter(BaseOSAdapter):
    """Linux adapter supporting X11 monitoring with honest Wayland degradation."""

    def __init__(self) -> None:
        self._xdotool_path: str | None = shutil.which("xdotool")
        self._xprintidle_path: str | None = shutil.which("xprintidle")
        self._warned_keys: set[str] = set()

    @property
    def platform_name(self) -> str:
        return "linux"

    @property
    def is_wayland(self) -> bool:
        return os.environ.get("XDG_SESSION_TYPE", "").strip().lower() == "wayland"

    def _warn_once(self, key: str, message: str) -> None:
        if key not in self._warned_keys:
            self._warned_keys.add(key)
            logger.warning("%s", message)

    def _get_xdotool(self) -> str | None:
        found = shutil.which("xdotool")
        if found:
            self._xdotool_path = found
            return found
        self._xdotool_path = None
        return None

    def _get_xprintidle(self) -> str | None:
        found = shutil.which("xprintidle")
        if found:
            self._xprintidle_path = found
            return found
        self._xprintidle_path = None
        return None

    def _has_dbus_idle(self) -> bool:
        return bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS") and _module_available("dbus"))

    def get_capabilities(self) -> PlatformCapabilities:
        wayland = self.is_wayland
        session_type = os.environ.get("XDG_SESSION_TYPE", "unknown")
        if wayland:
            fg_ok = False
            idle_ok = False
            kb_ok = False
            notes = [
                "Wayland session restricts global input, foreground window, and idle inspection by design.",
                "File-system watching, Git investigation, and PDF reporting remain supported.",
            ]
        else:
            fg_ok = bool(self._get_xdotool() or _module_available("Xlib"))
            idle_ok = bool(self._get_xprintidle() or self._has_dbus_idle())
            kb_ok = True
            notes = [
                f"Linux session type '{session_type}': X11 foreground/idle detection uses xdotool/Xlib and xprintidle/DBus.",
                "File-system watching, Git investigation, and PDF reporting remain supported.",
            ]
        return PlatformCapabilities(
            os_name="Linux",
            os_version=platform.release(),
            foreground_window_tracking=fg_ok,
            idle_time_detection=idle_ok,
            consented_keyboard_hook=kb_ok,
            filesystem_watching=True,
            git_cli_available=shutil.which("git") is not None,
            notes=notes,
        )

    def capabilities(self) -> PlatformCapabilities:
        return self.get_capabilities()

    def get_active_window(self) -> ActiveWindowInfo | None:
        if self.is_wayland:
            self._warn_once("wayland_fg", "Wayland session: foreground app tracking unavailable")
            return None

        xdotool = self._get_xdotool()
        if xdotool:
            try:
                name_res = subprocess.run(
                    [xdotool, "getactivewindow", "getwindowname"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                pid_res = subprocess.run(
                    [xdotool, "getactivewindow", "getwindowpid"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                if name_res.returncode == 0 and pid_res.returncode == 0:
                    title = name_res.stdout.strip()
                    pid_str = pid_res.stdout.strip()
                    pid = int(pid_str) if pid_str.isdigit() else 0
                    comm_name, exe_path = _read_proc_info(pid)
                    proc_name = title or comm_name or "unknown"
                    return ActiveWindowInfo(
                        process_name=proc_name,
                        window_title_redacted=title[:64],
                        pid=pid,
                        exe_path=exe_path,
                    )
            except Exception as exc:
                logger.debug("xdotool foreground query failed: %s", exc)

        # Fallback 1: python-xlib (lazy import inside method)
        if _module_available("Xlib"):
            disp = None
            try:
                from Xlib import display as xlib_display  # type: ignore[import-not-found]

                disp = xlib_display.Display()
                win = disp.get_input_focus().focus
                if win is not None and not isinstance(win, int):
                    atom_name = disp.intern_atom("_NET_WM_NAME")
                    atom_pid = disp.intern_atom("_NET_WM_PID")
                    name_prop = win.get_full_property(atom_name, 0)
                    pid_prop = win.get_full_property(atom_pid, 0)
                    title = ""
                    if name_prop is not None and name_prop.value:
                        val = name_prop.value
                        title = val.decode("utf-8", errors="replace") if isinstance(val, bytes) else str(val)
                    pid = int(pid_prop.value[0]) if (pid_prop is not None and pid_prop.value) else 0
                    comm_name, exe_path = _read_proc_info(pid)
                    proc_name = comm_name or title or "unknown"
                    return ActiveWindowInfo(
                        process_name=proc_name,
                        window_title_redacted=title[:64],
                        pid=pid,
                        exe_path=exe_path,
                    )
            except Exception as exc:
                logger.debug("python-xlib foreground query failed: %s", exc)
            finally:
                if disp is not None:
                    try:
                        disp.close()
                    except Exception:
                        pass

        self._warn_once(
            "missing_fg_tools",
            "Linux foreground app tracking unavailable: neither xdotool nor python-xlib is available.",
        )
        return None

    def get_active_window_info(self) -> ActiveWindowInfo | None:
        return self.get_active_window()

    def get_idle_seconds(self) -> float | None:
        if self.is_wayland:
            return None

        xprintidle = self._get_xprintidle()
        if xprintidle:
            try:
                res = subprocess.run(
                    [xprintidle],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                if res.returncode == 0 and res.stdout.strip():
                    ms = float(res.stdout.strip())
                    return max(0.0, ms / 1000.0)
            except Exception as exc:
                logger.debug("xprintidle failed: %s", exc)

        # Fallback 1: DBus org.freedesktop.ScreenSaver.GetSessionIdleTime (lazy import)
        if _module_available("dbus"):
            try:
                import dbus  # type: ignore[import-not-found]

                bus = dbus.SessionBus()
                proxy = bus.get_object("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver")
                iface = dbus.Interface(proxy, "org.freedesktop.ScreenSaver")
                idle_ms = iface.GetSessionIdleTime()
                return max(0.0, float(idle_ms) / 1000.0)
            except Exception as exc:
                logger.debug("DBus idle query failed: %s", exc)

        self._warn_once(
            "missing_idle_tools",
            "Linux OS idle detection unavailable: neither xprintidle nor DBus ScreenSaver is available.",
        )
        return None


LinuxOSAdapter = LinuxAdapter
