"""Base OS adapter and capability matrix definitions."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class PlatformCapabilities:
    """Explicit capability detection for the current OS."""

    os_name: str
    os_version: str
    foreground_window_tracking: bool
    idle_time_detection: bool
    consented_keyboard_hook: bool
    filesystem_watching: bool
    git_cli_available: bool
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ActiveWindowInfo:
    """Currently focused application metadata (no sensitive content)."""

    process_name: str
    window_title_redacted: str
    pid: int
    exe_path: str = ""


class BaseOSAdapter(ABC):
    """Abstract interface for platform-specific monitoring adapters."""

    @abstractmethod
    def get_capabilities(self) -> PlatformCapabilities:
        """Detect and report actual OS monitoring capabilities."""

    @abstractmethod
    def get_active_window(self) -> ActiveWindowInfo | None:
        """Return currently focused process name and redacted window title, or None."""

    @abstractmethod
    def get_idle_seconds(self) -> float | None:
        """Return seconds since last user input, or None if unsupported."""
