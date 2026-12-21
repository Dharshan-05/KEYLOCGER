"""Comprehensive tests for GDFO v0.3 Application Access Manager & Global Monitoring."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from gdfo.core.config import AppConfig
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.app_access_manager import (
    ApplicationAccessManager,
    PERMISSION_ACTIVITY,
    PERMISSION_EXACT_TEXT,
    PERMISSION_FILE,
    PERMISSION_KEYBOARD,
)
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator
from gdfo.ui.app_access_page import ApplicationAccessManagerPage, ApplicationAuthorizationDialog


def test_v11_migration_and_tables_exist(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "v11.db")
    versions = [int(r["version"]) for r in db.fetch_all("SELECT version FROM schema_migrations")]
    assert 11 in versions
    for tbl in ("application_registry", "application_authorizations", "application_monitoring_events"):
        row = db.fetch_one("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (tbl,))
        assert row is not None, f"Missing table {tbl}"


def test_manual_registration_identity_and_duplicate_prevention(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "reg.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())

    fake_exe = tmp_path / "notepad.exe"
    fake_exe.write_bytes(b"MZ-test-binary-content")

    app1 = mgr.register_manual_executable(fake_exe)
    assert app1["status"] == "DISCOVERED"
    assert len(app1["file_identity"]) == 64
    assert all(not v for v in app1["permissions"].values())
    assert app1["capabilities"][PERMISSION_EXACT_TEXT] is True

    # Duplicate path must not create a second row
    app2 = mgr.register_manual_executable(fake_exe)
    assert app2["application_id"] == app1["application_id"]
    assert len(mgr.list_applications()) == 1


def test_excluded_app_rejected(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "excl.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())
    pw_exe = tmp_path / "1password.exe"
    pw_exe.write_bytes(b"MZ")
    with pytest.raises(ValueError):
        mgr.register_manual_executable(pw_exe)


def test_per_capability_authorization_pause_resume_revoke_and_unsupported_exact_text(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "perm.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())

    brave_exe = tmp_path / "brave.exe"
    brave_exe.write_bytes(b"MZ-brave")
    brave = mgr.register_manual_executable(brave_exe)
    assert brave["capabilities"][PERMISSION_EXACT_TEXT] is False
    assert "Integration unavailable" in brave["capabilities"]["exact_text_reason"]

    # Attempt to enable all 4 permissions on brave.exe -> EXACT_DOCUMENT_TEXT stays False
    updated = mgr.set_permissions(
        brave["application_id"],
        {
            PERMISSION_ACTIVITY: True,
            PERMISSION_KEYBOARD: True,
            PERMISSION_EXACT_TEXT: True,
            PERMISSION_FILE: False,
        },
    )
    assert updated["status"] == "AUTHORIZED"
    assert updated["permissions"][PERMISSION_ACTIVITY] is True
    assert updated["permissions"][PERMISSION_KEYBOARD] is True
    assert updated["permissions"][PERMISSION_EXACT_TEXT] is False
    assert updated["permissions"][PERMISSION_FILE] is False
    assert mgr.is_permission_enabled("brave.exe", PERMISSION_ACTIVITY, str(brave_exe)) is True
    assert mgr.is_permission_enabled("brave.exe", PERMISSION_EXACT_TEXT, str(brave_exe)) is False

    # Pause & Resume
    mgr.pause_application(brave["application_id"])
    assert mgr.is_permission_enabled("brave.exe", PERMISSION_ACTIVITY, str(brave_exe)) is False
    mgr.resume_application(brave["application_id"])
    assert mgr.is_permission_enabled("brave.exe", PERMISSION_ACTIVITY, str(brave_exe)) is True

    # Revoke
    revoked = mgr.revoke_application(brave["application_id"])
    assert revoked["status"] == "REVOKED"
    assert mgr.is_permission_enabled("brave.exe", PERMISSION_ACTIVITY, str(brave_exe)) is False

    # Audit history recorded
    hist = mgr.get_authorization_history(brave["application_id"])
    ev_types = {h["event_type"] for h in hist}
    assert "PERMISSION_AUTHORIZED" in ev_types
    assert "APP_MONITORING_PAUSED" in ev_types
    assert "APP_MONITORING_RESUMED" in ev_types
    assert "PERMISSION_REVOKED" in ev_types


def test_windows_discovery_never_auto_authorizes(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "disc.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())
    apps = mgr.discover_applications(include_running=True, include_installed=False)
    assert len(apps) > 0
    for a in apps:
        assert a["status"] == "DISCOVERED"
        assert all(not v for v in a["permissions"].values())


def test_ui_app_access_page_and_dialog(tmp_path: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _ = QApplication.instance() or QApplication(sys.argv)
    db = ForensicsDatabase(tmp_path / "ui_v03.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())
    code_exe = tmp_path / "Code.exe"
    code_exe.write_bytes(b"MZ-code")
    code_app = mgr.register_manual_executable(code_exe)

    page = ApplicationAccessManagerPage(mgr)
    page.refresh_cards()
    assert "Discovered: 1" in page.summary_lbl.text()

    dlg = ApplicationAuthorizationDialog(code_app, mgr)
    assert dlg.chk_exact.isEnabled() is True


def test_reports_include_app_discovery_and_authorization_history(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "rep_v03.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())
    code_exe = tmp_path / "Code.exe"
    code_exe.write_bytes(b"MZ-code")
    app = mgr.register_manual_executable(code_exe)
    mgr.set_permissions(app["application_id"], {PERMISSION_ACTIVITY: True, PERMISSION_EXACT_TEXT: True})

    gen = ConsolidatedPDFGenerator(db)
    res = gen.generate_report(
        output_dir=tmp_path / "reports",
        watched_roots=[str(tmp_path)],
    )
    assert res.pdf_path.exists()
    assert res.markdown_path and "Application Discovery & Authorization History" in res.markdown_path.read_text(encoding="utf-8")
    assert res.txt_path and "APPLICATION DISCOVERY & AUTHORIZATION" in res.txt_path.read_text(encoding="utf-8")


def test_authorize_all_and_revoke_all_respects_exclusions_and_integrations(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "bulk.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())

    code_exe = tmp_path / "Code.exe"
    brave_exe = tmp_path / "brave.exe"
    code_exe.write_bytes(b"MZ-code")
    brave_exe.write_bytes(b"MZ-brave")
    code_app = mgr.register_manual_executable(code_exe)
    brave_app = mgr.register_manual_executable(brave_exe)

    count = mgr.authorize_all_applications(include_exact_text=True)
    assert count == 2

    code_after = mgr.get_application(code_app["application_id"])
    brave_after = mgr.get_application(brave_app["application_id"])
    assert code_after is not None and brave_after is not None
    assert code_after["status"] == "AUTHORIZED"
    assert code_after["permissions"][PERMISSION_KEYBOARD] is True
    assert code_after["permissions"][PERMISSION_EXACT_TEXT] is True
    assert brave_after["status"] == "AUTHORIZED"
    assert brave_after["permissions"][PERMISSION_KEYBOARD] is True
    assert brave_after["permissions"][PERMISSION_EXACT_TEXT] is False

    rev_count = mgr.revoke_all_applications()
    assert rev_count == 2
    assert mgr.is_permission_enabled("Code.exe", PERMISSION_KEYBOARD, str(code_exe)) is False


def test_antigravity_ide_supports_exact_text_integration(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "ide.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())
    ide_exe = tmp_path / "Antigravity IDE.exe"
    ide_exe.write_bytes(b"MZ-antigravity-ide")
    app = mgr.register_manual_executable(ide_exe)
    assert app["capabilities"][PERMISSION_EXACT_TEXT] is True
