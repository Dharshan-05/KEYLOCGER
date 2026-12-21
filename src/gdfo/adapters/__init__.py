"""Cross-platform OS monitoring adapters and capability detection."""

from __future__ import annotations

import platform

from gdfo.adapters.base import BaseOSAdapter, PlatformCapabilities
from gdfo.adapters.linux import LinuxAdapter
from gdfo.adapters.macos import MacOSAdapter
from gdfo.adapters.windows import WindowsAdapter


def get_os_adapter() -> BaseOSAdapter:
    """Return the appropriate OS monitoring adapter for the current platform."""
    system = platform.system().lower()
    if system == "windows":
        return WindowsAdapter()
    if system == "darwin":
        return MacOSAdapter()
    return LinuxAdapter()


__all__ = ["BaseOSAdapter", "PlatformCapabilities", "get_os_adapter"]
