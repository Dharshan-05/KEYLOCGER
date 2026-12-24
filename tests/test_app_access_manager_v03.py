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


def test_touch_activity_recreates_application_row_if_it_disappears(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = ForensicsDatabase(tmp_path / "missing_app.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())
    exe_path = tmp_path / "editor.exe"
    exe_path.write_bytes(b"MZ-editor")
    app = mgr.register_manual_executable(exe_path)
    mgr.set_permissions(app["application_id"], {PERMISSION_ACTIVITY: True})

    db.execute("DELETE FROM application_registry WHERE application_id = ?", (app["application_id"],))
    # Simulate the app disappearing after lookup but before its activity event is written.
    monkeypatch.setattr(mgr, "_find_app_by_name_or_path", lambda *_args: app)

    mgr.touch_application_activity("editor.exe", str(exe_path), pid=42)

    recreated = db.fetch_one(
        "SELECT application_id FROM application_registry WHERE executable_path = ?",
        (str(exe_path.resolve()),),
    )
    assert recreated is not None


def test_record_app_event_logs_and_ignores_missing_application_fk(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    import logging

    db = ForensicsDatabase(tmp_path / "missing_app_event.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())

    with caplog.at_level(logging.DEBUG):
        assert mgr.record_app_event("missing-app", "APP_ACTIVITY_OBSERVED") == ""
    assert "application event" in caplog.text.lower()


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


def test_app_access_cards_are_created_in_ui_batches(tmp_path: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _ = QApplication.instance() or QApplication(sys.argv)
    db = ForensicsDatabase(tmp_path / "batched_cards.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())
    for i in range(25):
        exe = tmp_path / f"app_{i}.exe"
        exe.write_bytes(b"MZ")
        mgr.register_manual_executable(exe)

    page = ApplicationAccessManagerPage(mgr)
    page.refresh_cards()
    visible_cards = sum(
        1 for i in range(page.cards_layout.count())
        if page.cards_layout.itemAt(i).widget() is not None
    )
    assert visible_cards <= 10
    assert page._card_timer.isActive()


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


def test_auto_authorize_selected_core_apps_and_respect_revocation(tmp_path: Path) -> None:
    db = ForensicsDatabase(tmp_path / "core_apps.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())
    cfg = AppConfig()

    registered = {}
    for name in ("brave.exe", "chrome.exe", "msedge.exe", "firefox.exe", "Code.exe", "Antigravity.exe", "Antigravity IDE.exe", "WindowsTerminal.exe", "vlc.exe"):
        p = tmp_path / name
        p.write_bytes(f"MZ-{name}".encode())
        registered[name] = mgr.register_manual_executable(p)

    count = mgr.authorize_selected_apps(cfg.auto_track_apps)
    assert count == 8  # All 8 core apps authorized; vlc.exe left DISCOVERED

    for core in ("brave.exe", "chrome.exe", "msedge.exe", "firefox.exe", "Code.exe", "Antigravity.exe", "Antigravity IDE.exe", "WindowsTerminal.exe"):
        st = mgr.get_application(registered[core]["application_id"])
        assert st is not None and st["status"] == "AUTHORIZED"
        assert st["permissions"][PERMISSION_KEYBOARD] is True

    vlc_st = mgr.get_application(registered["vlc.exe"]["application_id"])
    assert vlc_st is not None and vlc_st["status"] == "DISCOVERED"

    # Explicit revocation must not be overwritten by subsequent auto-authorize calls
    mgr.revoke_application(registered["brave.exe"]["application_id"])
    assert mgr.authorize_selected_apps(cfg.auto_track_apps) == 0
    brave_st = mgr.get_application(registered["brave.exe"]["application_id"])
    assert brave_st is not None and brave_st["status"] == "REVOKED"


def test_master_software_catalog_auto_detect_and_excludes_password_managers(tmp_path: Path) -> None:
    from gdfo.monitoring.software_catalog import CATALOG_CATEGORIES, SOFTWARE_CATALOG

    assert len(CATALOG_CATEGORIES) == 24
    assert len(SOFTWARE_CATALOG) >= 100

    db = ForensicsDatabase(tmp_path / "catalog_apps.db")
    mgr = ApplicationAccessManager(db, SecurityPrivacyManager())

    sample_catalog_exes = [
        ("chrome.exe", "Google Chrome", "Web Browsers"),
        ("Code.exe", "Visual Studio Code", "IDEs & Code Editors"),
        ("wt.exe", "Windows Terminal", "Terminals & CLI"),
        ("ollama.exe", "Ollama", "AI & ML Platforms"),
        ("dbeaver.exe", "DBeaver", "Database Management"),
        ("Postman.exe", "Postman", "API Development & Testing"),
        ("Docker Desktop.exe", "Docker Desktop", "DevOps & Cloud"),
        ("Figma.exe", "Figma", "UI/UX & Design"),
        ("obs64.exe", "OBS Studio", "Video, Audio & Streaming"),
        ("Notion.exe", "Notion", "Office & Productivity"),
        ("Wireshark.exe", "Wireshark", "API Development & Testing"),
        ("Unity.exe", "Unity", "Gaming & Game Development"),
        ("Obsidian.exe", "Obsidian", "Office & Productivity"),
    ]
    registered = {}
    for exe_name, expected_name, expected_cat in sample_catalog_exes:
        p = tmp_path / exe_name
        p.write_bytes(f"MZ-{exe_name}".encode())
        app = mgr.register_manual_executable(p)
        assert app["application_name"] == expected_name
        assert app["capabilities"]["category"] == expected_cat
        assert app["status"] == "DISCOVERED"
        registered[exe_name] = app

    # Password managers must stay excluded and never auto-authorized
    for pm_exe in ("1password.exe", "bitwarden.exe", "keepassxc.exe"):
        pm_path = tmp_path / pm_exe
        pm_path.write_bytes(b"MZ-pm")
        assert mgr._upsert_discovered_app(pm_exe, pm_exe, str(pm_path)) is None

    authorized_count = mgr.authorize_catalog_apps()
    assert authorized_count == len(sample_catalog_exes)

    for exe_name, _, _ in sample_catalog_exes:
        st = mgr.get_application(registered[exe_name]["application_id"])
        assert st is not None and st["status"] == "AUTHORIZED"
        assert st["permissions"][PERMISSION_ACTIVITY] is True
        assert st["permissions"][PERMISSION_KEYBOARD] is True


def test_shutdown_and_missing_fk_do_not_raise_or_log_errors(tmp_path: Path, caplog) -> None:
    import logging
    from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
    from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor

    class _LocalOS(BaseOSAdapter):
        def get_capabilities(self):
            return PlatformCapabilities("Windows", "11", True, True, True, True, False)

        def get_active_window(self):
            return ActiveWindowInfo("editor.exe", "doc.txt", 42)

        def get_idle_seconds(self):
            return 0.0

    db = ForensicsDatabase(tmp_path / "fk_shutdown.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    cfg = AppConfig(database_path=str(tmp_path / "fk_shutdown.db"), keyboard_consent_granted=True)
    mgr = ApplicationAccessManager(db, sec)

    fake_exe = tmp_path / "editor.exe"
    fake_exe.write_bytes(b"MZ-ed")
    app = mgr.register_manual_executable(fake_exe)
    app_id = app["application_id"]

    with caplog.at_level(logging.WARNING):
        # 1. Missing application_id skips cleanly without warning/error
        assert mgr.record_app_event("MISSING-APP-ID", "APP_ACTIVITY_OBSERVED", session_id="NO-SUCH-SESSION") == ""

        # 2. Valid application_id with non-existent session_id stores event with session_id=None
        ev_id = mgr.record_app_event(app_id, "APP_ACTIVITY_OBSERVED", session_id="NO-SUCH-SESSION", metadata={"ok": True})
        assert ev_id.startswith("APPEVT-")
        row = db.fetch_one("SELECT session_id FROM application_monitoring_events WHERE event_id = ?", (ev_id,))
        assert row is not None and row["session_id"] is None

        # 3. _track_app_switch during stop_monitoring() / stale session raises no IntegrityError or ERROR log
        mon = LiveDevelopmentMonitor(db, cfg, _LocalOS(), sec)
        mon.keyboard.enable_os_hook = False
        sid = mon.start_monitoring("GLOBAL")
        mon._track_app_switch("editor.exe", "doc.txt", 42, str(fake_exe), "DELETED-SESSION-ID")
        mon.stop_monitoring()
        assert mon._shutting_down is True
        # Calling _track_app_switch after shutdown started is safely ignored
        mon._track_app_switch("other.exe", "other.txt", 99, "", sid)

    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert not [r for r in caplog.records if "FOREIGN KEY" in r.getMessage()]
    db.close()
