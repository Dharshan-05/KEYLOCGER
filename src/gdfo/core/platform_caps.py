"""Cross-platform capability detection for GDFO (stdlib-only top-level imports)."""

from __future__ import annotations

import importlib.util
import logging
import os
import shutil
import sys
from dataclasses import dataclass
from typing import Literal

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PlatformCapabilities:
    """Detected OS capabilities for monitoring backends and shortcut handling."""

    platform_name: Literal["windows", "linux", "macos", "unknown"]
    is_wayland: bool
    can_capture_global_keyboard: bool
    can_track_foreground_app: bool
    can_measure_os_idle: bool
    supports_startup_registration: bool
    default_modifier_for_shortcuts: str


_cached_caps: PlatformCapabilities | None = None


def _is_dbus_idle_monitor_reachable() -> bool:
    """Best-effort, non-blocking check for DBus IdleMonitor availability on Linux."""
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False
    return bool(shutil.which("gdbus") or importlib.util.find_spec("dbus") is not None)


def _detect_platform_capabilities() -> PlatformCapabilities:
    if sys.platform == "win32":
        return PlatformCapabilities(
            platform_name="windows",
            is_wayland=False,
            can_capture_global_keyboard=True,
            can_track_foreground_app=True,
            can_measure_os_idle=True,
            supports_startup_registration=True,
            default_modifier_for_shortcuts="CTRL",
        )

    if sys.platform == "darwin":
        return PlatformCapabilities(
            platform_name="macos",
            is_wayland=False,
            can_capture_global_keyboard=True,
            can_track_foreground_app=True,
            can_measure_os_idle=True,
            supports_startup_registration=True,
            default_modifier_for_shortcuts="CMD",
        )

    if sys.platform.startswith("linux"):
        is_wayland = os.environ.get("XDG_SESSION_TYPE", "").strip().lower() == "wayland"
        if is_wayland:
            logger.warning(
                "Wayland session detected: OS blocks global keyboard capture; "
                "GDFO will run in limited mode."
            )
        has_x11_window_tools = bool(
            shutil.which("xdotool") or importlib.util.find_spec("Xlib") is not None
        )
        can_measure_idle = bool(shutil.which("xprintidle") or _is_dbus_idle_monitor_reachable())
        return PlatformCapabilities(
            platform_name="linux",
            is_wayland=is_wayland,
            can_capture_global_keyboard=not is_wayland,
            can_track_foreground_app=(not is_wayland) and has_x11_window_tools,
            can_measure_os_idle=can_measure_idle,
            supports_startup_registration=True,
            default_modifier_for_shortcuts="CTRL",
        )

    return PlatformCapabilities(
        platform_name="unknown",
        is_wayland=False,
        can_capture_global_keyboard=False,
        can_track_foreground_app=False,
        can_measure_os_idle=False,
        supports_startup_registration=False,
        default_modifier_for_shortcuts="CTRL",
    )


def get_platform_capabilities() -> PlatformCapabilities:
    """Return cached PlatformCapabilities singleton for the current environment."""
    global _cached_caps
    if _cached_caps is None:
        _cached_caps = _detect_platform_capabilities()
    return _cached_caps


def reset_platform_capabilities_cache() -> None:
    """Clear the cached PlatformCapabilities singleton (useful in tests)."""
    global _cached_caps
    _cached_caps = None
