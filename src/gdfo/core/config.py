"""Configuration loader and persistence for GDFO — Global Digital Forensics & Observation."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gdfo.core.paths import get_persistent_data_dir, get_resource_path, is_frozen


@dataclass
class AppConfig:
    """Application configuration."""

    app_name: str = "GDFO — Global Digital Forensics & Observation"
    version: str = "0.3.1"
    database_path: str = "data/forensics.db"
    log_dir: str = "logs"
    watched_roots: list[str] = field(default_factory=list)
    approved_dev_apps: list[str] = field(
        default_factory=lambda: [
            "Code.exe",
            "chrome.exe",
            "msedge.exe",
            "notepad.exe",
            "explorer.exe",
            "WindowsTerminal.exe",
            "pwsh.exe",
        ]
    )
    idle_threshold_seconds: int = 300
    retention_days: int = 365
    keyboard_enabled: bool = False
    keyboard_consent_granted: bool = True
    global_keyboard_monitoring_enabled: bool = True
    auto_start_monitoring_on_launch: bool = False
    auto_authorize_selected_apps: bool = True
    auto_track_apps: list[str] = field(
        default_factory=lambda: [
            "brave.exe",
            "chrome.exe",
            "msedge.exe",
            "firefox.exe",
            "Code.exe",
            "Antigravity.exe",
            "Antigravity IDE.exe",
            "Antigravity-x64.exe",
            "WindowsTerminal.exe",
            "pwsh.exe",
            "powershell.exe",
            "cmd.exe",
            "Cursor.exe",
            "Notepad.exe",
        ]
    )
    keyboard_aggregate_interval_seconds: int = 60
    fn_vk_code: int | None = None
    keyboard_listener_backend: str = "auto"
    content_tracking_consent_granted: bool = False
    content_tracking_apps: list[str] = field(
        default_factory=lambda: [
            "Code.exe",
            "Cursor.exe",
            "Antigravity.exe",
            "notepad.exe",
            "notepad++.exe",
            "devenv.exe",
        ]
    )
    report_dir_name: str = "FORENSIC_REPORTS"
    include_markdown_companion: bool = True
    include_json_evidence: bool = True
    external_keylogger_log_path: str | None = None
    scan_reports_for_secrets: bool = True
    excluded_apps: list[str] = field(
        default_factory=lambda: [
            "1password.exe",
            "bitwarden.exe",
            "keepass.exe",
            "keepassxc.exe",
        ]
    )

    @staticmethod
    def resolve_user_config_path() -> Path:
        if is_frozen():
            return get_persistent_data_dir() / "config" / "user_config.json"
        return get_persistent_data_dir() / "data" / "user_config.json"

    @staticmethod
    def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
        merged = dict(base)
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = AppConfig._deep_merge(merged[key], value)
            else:
                merged[key] = value
        return merged

    @classmethod
    def load(cls, path: Path | str | None = None) -> AppConfig:
        """Load configuration from JSON file, overlaying user config onto bundled defaults."""
        data_root = get_persistent_data_dir()
        raw: dict[str, Any] = {}
        if path is None:
            bundled = get_resource_path("config/default_config.json")
            if bundled.exists():
                raw = json.loads(bundled.read_text(encoding="utf-8"))
            user_cfg = cls.resolve_user_config_path()
            if user_cfg.exists():
                user_raw: dict[str, Any] = json.loads(user_cfg.read_text(encoding="utf-8"))
                raw = cls._deep_merge(raw, user_raw)
            if not raw:
                cfg = cls()
                if is_frozen():
                    cfg.database_path = str(data_root / "data" / "forensics.db")
                    cfg.log_dir = str(data_root / "logs")
                return cfg
        else:
            cfg_path = Path(path)
            if not cfg_path.exists():
                cfg = cls()
                if is_frozen():
                    cfg.database_path = str(data_root / "data" / "forensics.db")
                    cfg.log_dir = str(data_root / "logs")
                return cfg
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        kb = raw.get("keyboard_analytics", {})
        ct = raw.get("content_tracking", {})
        rep = raw.get("reporting", {})
        sec = raw.get("security", {})

        db_raw = Path(raw.get("database_path", "data/forensics.db"))
        log_raw = Path(raw.get("log_dir", "logs"))
        if is_frozen():
            if not db_raw.is_absolute():
                db_raw = data_root / db_raw
            if not log_raw.is_absolute():
                log_raw = data_root / log_raw

        return cls(
            app_name=raw.get("app_name", cls.app_name),
            version=raw.get("version", cls.version),
            database_path=str(db_raw),
            log_dir=str(log_raw),
            watched_roots=list(raw.get("watched_roots", [])),
            approved_dev_apps=list(raw.get("approved_dev_apps", cls().approved_dev_apps)),
            idle_threshold_seconds=int(raw.get("idle_threshold_seconds", 300)),
            retention_days=int(raw.get("retention_days", 365)),
            keyboard_enabled=bool(kb.get("enabled", False)),
            keyboard_consent_granted=bool(kb.get("consent_granted", True)),
            global_keyboard_monitoring_enabled=bool(kb.get("global_monitoring_enabled", True)),
            auto_start_monitoring_on_launch=bool(kb.get("auto_start_on_launch", False)),
            auto_authorize_selected_apps=bool(raw.get("auto_authorize_selected_apps", True)),
            auto_track_apps=list(raw.get("auto_track_apps", cls().auto_track_apps)),
            keyboard_aggregate_interval_seconds=int(kb.get("aggregate_interval_seconds", 60)),
            fn_vk_code=int(kb["fn_vk_code"]) if kb.get("fn_vk_code") is not None else None,
            keyboard_listener_backend=str(kb.get("listener_backend", "auto")),
            content_tracking_consent_granted=bool(ct.get("consent_granted", False)),
            content_tracking_apps=list(ct.get("selected_apps", cls().content_tracking_apps)),
            report_dir_name=rep.get("report_dir_name", "FORENSIC_REPORTS"),
            include_markdown_companion=bool(rep.get("include_markdown_companion", True)),
            include_json_evidence=bool(rep.get("include_json_evidence", True)),
            external_keylogger_log_path=rep.get("external_keylogger_log_path"),
            scan_reports_for_secrets=bool(sec.get("scan_reports_for_secrets", True)),
        )

    def save(self, path: Path | str) -> None:
        """Persist configuration to a JSON file."""
        cfg_path = Path(path)
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "app_name": self.app_name,
            "version": self.version,
            "database_path": self.database_path,
            "log_dir": self.log_dir,
            "watched_roots": self.watched_roots,
            "approved_dev_apps": self.approved_dev_apps,
            "auto_authorize_selected_apps": self.auto_authorize_selected_apps,
            "auto_track_apps": self.auto_track_apps,
            "idle_threshold_seconds": self.idle_threshold_seconds,
            "retention_days": self.retention_days,
            "keyboard_analytics": {
                "enabled": self.keyboard_enabled,
                "consent_granted": self.keyboard_consent_granted,
                "global_monitoring_enabled": self.global_keyboard_monitoring_enabled,
                "auto_start_on_launch": self.auto_start_monitoring_on_launch,
                "aggregate_interval_seconds": self.keyboard_aggregate_interval_seconds,
                "fn_vk_code": self.fn_vk_code,
                "listener_backend": self.keyboard_listener_backend,
            },
            "content_tracking": {
                "consent_granted": self.content_tracking_consent_granted,
                "selected_apps": self.content_tracking_apps,
            },
            "reporting": {
                "report_dir_name": self.report_dir_name,
                "include_markdown_companion": self.include_markdown_companion,
                "include_json_evidence": self.include_json_evidence,
                "external_keylogger_log_path": self.external_keylogger_log_path,
            },
            "security": {
                "scan_reports_for_secrets": self.scan_reports_for_secrets,
            },
        }
        cfg_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
