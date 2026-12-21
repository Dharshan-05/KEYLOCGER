"""Linux capability-aware adapter (reports X11/Wayland limitations honestly)."""

from __future__ import annotations

import os
import platform
import shutil

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities


class LinuxAdapter(BaseOSAdapter):
    """Linux adapter documenting X11/Wayland capability boundaries."""

    def get_capabilities(self) -> PlatformCapabilities:
        session_type = os.environ.get("XDG_SESSION_TYPE", "unknown")
        return PlatformCapabilities(
            os_name="Linux",
            os_version=platform.release(),
            foreground_window_tracking=False,
            idle_time_detection=False,
            consented_keyboard_hook=False,
            filesystem_watching=True,
            git_cli_available=shutil.which("git") is not None,
            notes=[
                f"Linux session type '{session_type}': global keyboard/window hooks are not implemented in this Windows-primary build.",
                "Wayland restricts global input/window inspection by design.",
                "File-system watching, Git investigation, and PDF reporting remain supported.",
            ],
        )

    def get_active_window(self) -> ActiveWindowInfo | None:
        return None

    def get_idle_seconds(self) -> float | None:
        return None
