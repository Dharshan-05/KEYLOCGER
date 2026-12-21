"""Security, privacy, secret-scanning, and OS capability tests."""

from __future__ import annotations

import pytest

from gdfo.adapters import get_os_adapter
from gdfo.core.security import SecurityPrivacyManager


def test_secret_scanner_detects_tokens_and_privacy_blocks_raw_text(tmp_path):
    sec = SecurityPrivacyManager(approved_dev_apps=["Code.exe"])

    with pytest.raises(PermissionError):
        sec.validate_payload_privacy({"raw_text": "secret password 123"})

    with pytest.raises(PermissionError):
        sec.validate_payload_privacy({"clipboard_content": "copied secret"})

    bad_file = tmp_path / "leak.md"
    bad_file.write_text("token = ghp_1234567890abcdef1234567890abcdef1234\n", encoding="utf-8")
    findings = sec.scan_files_for_secrets([bad_file])
    assert len(findings) == 1
    assert findings[0].rule_name == "GitHub Personal Access Token"

    caps = get_os_adapter().get_capabilities()
    assert caps.filesystem_watching is True
