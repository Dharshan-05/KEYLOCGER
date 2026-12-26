"""Security, privacy, consent enforcement, and secret scanning."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path


def default_excluded_apps_for_platform() -> list[str]:
    """Return default sensitive password-manager app names for the active platform."""
    if sys.platform == "win32":
        return ["1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe"]
    if sys.platform == "darwin":
        return ["1password", "1password 7", "1password 8", "bitwarden", "keepassxc"]
    return ["1password", "bitwarden", "keepassxc", "keepass"]


@dataclass(frozen=True, slots=True)
class SecretFinding:
    """Represents a potential secret detected during pre-publish scanning."""

    rule_name: str
    file_path: str
    line_number: int
    redacted_preview: str


_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("GitHub Personal Access Token", re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}")),
    ("GitHub Fine-Grained Token", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("AWS Access Key ID", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Private Key Block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("OpenAI/Anthropic-style Key", re.compile(r"sk-[A-Za-z0-9_-]{20,}")),
    ("Google API Key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("Slack Token", re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}")),
    (
        "Generic Secret Assignment",
        re.compile(
            r"(?i)(?:api_key|secret_key|password|passwd|access_token|auth_token)\s*[:=]\s*['\"][^'\"]{8,}['\"]"
        ),
    ),
]


class SecurityPrivacyManager:
    """Enforces consent boundaries, privacy rules, and secret scanning."""

    FORBIDDEN_CAPTURE_FIELDS = frozenset(
        {"raw_text", "clipboard_content", "password", "keystroke_sequence", "private_message"}
    )

    def __init__(
        self,
        approved_dev_apps: list[str] | None = None,
        excluded_apps: list[str] | None = None,
    ) -> None:
        self.approved_dev_apps: set[str] = {
            app.lower() for app in (approved_dev_apps or [])
        }
        self.excluded_apps: set[str] = {
            app.lower() for app in (excluded_apps or ["1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe"])
        }
        self._keyboard_consent: bool = False
        self._publish_approvals: set[str] = set()

    def is_app_excluded(self, process_name: str) -> bool:
        """Return True if process_name is explicitly excluded from monitoring."""
        if not process_name:
            return False
        norm = process_name.lower()
        return any(ex in norm or norm == ex for ex in self.excluded_apps)

    def set_keyboard_consent(self, granted: bool) -> None:
        """Set explicit user consent for aggregate keyboard analytics."""
        self._keyboard_consent = bool(granted)

    def has_keyboard_consent(self) -> bool:
        """Return whether explicit keyboard analytics consent is active."""
        return self._keyboard_consent

    def is_app_approved(self, process_name: str) -> bool:
        """Check if an application executable is on the explicit allowlist."""
        if not process_name:
            return False
        norm = process_name.lower()
        return any(allowed in norm or norm == allowed for allowed in self.approved_dev_apps)

    def validate_payload_privacy(self, payload: dict[str, object]) -> None:
        """Reject any payload containing forbidden raw text or clipboard fields."""
        for key in payload:
            if key.lower() in self.FORBIDDEN_CAPTURE_FIELDS:
                raise PermissionError(
                    f"Privacy violation: forbidden capture field '{key}' is not permitted."
                )

    def grant_publish_approval(self, job_id: str) -> None:
        """Record explicit user approval for a specific publish job."""
        self._publish_approvals.add(job_id)

    def is_publish_approved(self, job_id: str) -> bool:
        """Verify explicit user approval for a specific publish job."""
        return job_id in self._publish_approvals

    def scan_text_for_secrets(self, text: str, source_label: str = "<memory>") -> list[SecretFinding]:
        """Scan text content for accidental credentials or tokens."""
        findings: list[SecretFinding] = []
        for idx, line in enumerate(text.splitlines(), start=1):
            for rule_name, pattern in _SECRET_PATTERNS:
                match = pattern.search(line)
                if match:
                    matched = match.group(0)
                    redacted = matched[:4] + "***" + matched[-2:] if len(matched) > 8 else "***"
                    findings.append(
                        SecretFinding(
                            rule_name=rule_name,
                            file_path=source_label,
                            line_number=idx,
                            redacted_preview=redacted,
                        )
                    )
        return findings

    def scan_files_for_secrets(self, file_paths: list[Path]) -> list[SecretFinding]:
        """Scan a list of text/markdown/json files for secrets."""
        all_findings: list[SecretFinding] = []
        for fp in file_paths:
            if not fp.exists() or not fp.is_file():
                continue
            if fp.suffix.lower() in {".pdf", ".png", ".jpg", ".sqlite", ".db"}:
                continue
            try:
                content = fp.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            all_findings.extend(self.scan_text_for_secrets(content, str(fp)))
        return all_findings
