"""Cross-platform OS monitoring adapters and capability detection."""

from __future__ import annotations

import sys

from gdfo.adapters.base import BaseOSAdapter, PlatformCapabilities
from gdfo.adapters.linux import LinuxAdapter, LinuxOSAdapter
from gdfo.adapters.macos import MacOSAdapter
from gdfo.adapters.windows import WindowsAdapter


def get_os_adapter() -> BaseOSAdapter:
    """Return the appropriate OS monitoring adapter for the current platform."""
    if sys.platform == "win32":
        return WindowsAdapter()
    if sys.platform == "darwin":
        return MacOSAdapter()
    if sys.platform.startswith("linux"):
        return LinuxAdapter()
    return LinuxAdapter()


__all__ = [
    "BaseOSAdapter",
    "LinuxAdapter",
    "LinuxOSAdapter",
    "MacOSAdapter",
    "PlatformCapabilities",
    "WindowsAdapter",
    "get_os_adapter",
]
