"""macOS OS adapter with lazy AppKit/Quartz imports and lsappinfo/ioreg subprocess fallbacks."""

from __future__ import annotations

import importlib.util
import logging
import platform
import re
import shutil
import subprocess
import sys

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities

logger = logging.getLogger(__name__)

_LSAPPINFO_NAME_RE = re.compile(r'"(?:name|LSDisplayName)"\s*=\s*"([^"]+)"', re.IGNORECASE)
_LSAPPINFO_PID_RE = re.compile(r'"pid"\s*=\s*(\d+)', re.IGNORECASE)
_IOREG_IDLE_RE = re.compile(r"HIDIdleTime\D*(\d+)")
_backend_logged = False


def _module_available(name: str) -> bool:
    """Safely check if a module is importable without importing it."""
    if name in sys.modules:
        return sys.modules[name] is not None
    try:
        return importlib.util.find_spec(name) is not None
    except (ValueError, ModuleNotFoundError):
        return False


class MacOSAdapter(BaseOSAdapter):
    """macOS adapter supporting NSWorkspace/Quartz with lsappinfo/ioreg fallbacks."""

    def __init__(self) -> None:
        global _backend_logged
        self._lsappinfo_path: str | None = shutil.which("lsappinfo")
        self._ioreg_path: str | None = shutil.which("ioreg")
        self._warned_keys: set[str] = set()
        if not _backend_logged:
            if _module_available("AppKit"):
                logger.info("macOS foreground tracking via NSWorkspace")
                _backend_logged = True
            elif self._lsappinfo_path:
                logger.info("macOS foreground tracking via lsappinfo fallback")
                _backend_logged = True

    @property
    def platform_name(self) -> str:
        return "macos"

    def _warn_once(self, key: str, message: str) -> None:
        if key not in self._warned_keys:
            self._warned_keys.add(key)
            logger.warning("%s", message)

    def get_capabilities(self) -> PlatformCapabilities:
        fg_ok = bool(_module_available("AppKit") or shutil.which("lsappinfo"))
        idle_ok = bool(_module_available("Quartz") or shutil.which("ioreg"))
        return PlatformCapabilities(
            os_name="macOS",
            os_version=platform.mac_ver()[0] or platform.release(),
            foreground_window_tracking=fg_ok,
            idle_time_detection=idle_ok,
            consented_keyboard_hook=True,
            filesystem_watching=True,
            git_cli_available=shutil.which("git") is not None,
            notes=[
                "macOS foreground tracking uses NSWorkspace (or lsappinfo fallback).",
                "macOS idle detection uses Quartz CGEventSource (or ioreg fallback).",
                "Global keyboard capture requires Accessibility and Input Monitoring permissions.",
            ],
        )

    def capabilities(self) -> PlatformCapabilities:
        return self.get_capabilities()

    def get_active_window(self) -> ActiveWindowInfo | None:
        # Primary: NSWorkspace (lazy import)
        try:
            from AppKit import NSWorkspace  # type: ignore[import-not-found]

            app = NSWorkspace.sharedWorkspace().frontmostApplication()
            if app is None:
                return None
            name = str(app.localizedName() or "unknown")
            pid = int(app.processIdentifier() or 0)
            bundle_id = str(app.bundleIdentifier() or "")
            exe_path = ""
            exe_url_fn = getattr(app, "executableURL", None)
            if callable(exe_url_fn):
                exe_url = exe_url_fn()
                if exe_url is not None and callable(getattr(exe_url, "path", None)):
                    exe_path = str(exe_url.path() or "")
            return ActiveWindowInfo(
                process_name=name,
                window_title_redacted=bundle_id[:64],
                pid=pid,
                exe_path=exe_path,
            )
        except Exception as exc:
            logger.debug("NSWorkspace foreground query unavailable: %s", exc)

        # Fallback: lsappinfo subprocess
        lsappinfo = shutil.which("lsappinfo") or self._lsappinfo_path
        if lsappinfo:
            try:
                front_res = subprocess.run(
                    [lsappinfo, "front"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                asn = front_res.stdout.strip()
                if front_res.returncode == 0 and asn:
                    info_res = subprocess.run(
                        [lsappinfo, "info", "-only", "name,pid", asn],
                        capture_output=True,
                        text=True,
                        timeout=2.0,
                        check=False,
                    )
                    if info_res.returncode == 0 and info_res.stdout:
                        name_m = _LSAPPINFO_NAME_RE.search(info_res.stdout)
                        pid_m = _LSAPPINFO_PID_RE.search(info_res.stdout)
                        name = name_m.group(1) if name_m else "unknown"
                        pid = int(pid_m.group(1)) if pid_m else 0
                        return ActiveWindowInfo(
                            process_name=name,
                            window_title_redacted="",
                            pid=pid,
                            exe_path="",
                        )
            except Exception as exc:
                logger.debug("lsappinfo fallback failed: %s", exc)

        self._warn_once(
            "missing_macos_fg",
            "macOS foreground app tracking unavailable: neither AppKit.NSWorkspace nor lsappinfo succeeded.",
        )
        return None

    def get_active_window_info(self) -> ActiveWindowInfo | None:
        return self.get_active_window()

    def get_idle_seconds(self) -> float | None:
        # Primary: Quartz CGEventSourceSecondsSinceLastEventType (lazy import)
        try:
            from Quartz import (  # type: ignore[import-not-found]
                CGEventSourceSecondsSinceLastEventType,
                kCGEventSourceStateHIDSystemState,
            )

            secs = CGEventSourceSecondsSinceLastEventType(
                kCGEventSourceStateHIDSystemState,
                0xFFFFFFFF,
            )
            return max(0.0, float(secs))
        except Exception as exc:
            logger.debug("Quartz idle query unavailable: %s", exc)

        # Fallback: ioreg subprocess (pure-Python HIDIdleTime parsing)
        ioreg = shutil.which("ioreg") or self._ioreg_path
        if ioreg:
            try:
                res = subprocess.run(
                    [ioreg, "-c", "IOHIDSystem"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                if res.returncode == 0 and res.stdout:
                    m = _IOREG_IDLE_RE.search(res.stdout)
                    if m:
                        idle_ns = int(m.group(1))
                        return float(idle_ns // 1_000_000_000)
            except Exception as exc:
                logger.debug("ioreg fallback failed: %s", exc)

        self._warn_once(
            "missing_macos_idle",
            "macOS OS idle detection unavailable: neither Quartz nor ioreg succeeded.",
        )
        return None
