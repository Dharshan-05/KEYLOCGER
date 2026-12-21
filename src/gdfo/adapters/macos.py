"""macOS capability-aware adapter (reports unsupported live hooks honestly)."""

from __future__ import annotations

import platform
import shutil

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities


class MacOSAdapter(BaseOSAdapter):
    """macOS adapter documenting platform capability boundaries."""

    def get_capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            os_name="macOS",
            os_version=platform.mac_ver()[0] or platform.release(),
            foreground_window_tracking=False,
            idle_time_detection=False,
            consented_keyboard_hook=False,
            filesystem_watching=True,
            git_cli_available=shutil.which("git") is not None,
            notes=[
                "macOS live foreground window and Accessibility/Input Monitoring hooks are not implemented in this Windows-primary build.",
                "File-system watching, Git investigation, and PDF reporting remain supported.",
            ],
        )

    def get_active_window(self) -> ActiveWindowInfo | None:
        return None

    def get_idle_seconds(self) -> float | None:
        return None
