"""Regression tests for forensic report data reconciliation, accuracy, and layout."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.security import SecurityPrivacyManager
from gdfo.core.time_utils import format_utc_to_bundle, parse_iso_utc
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector
from gdfo.monitoring.session_manager import SessionManager
from gdfo.monitoring.text_recorder import AuthorizedTextRecorder
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator
from gdfo.reporting.report_model import (
    EvidenceAvailability,
    classify_section_status,
    compute_effective_session_duration,
    validate_reconciliation,
)


class _DummyWin(BaseOSAdapter):
    def get_capabilities(self):
        return PlatformCapabilities("Windows", "11", True, True, True, True, True)

    def get_active_window(self):
        return ActiveWindowInfo("python.exe", "GDFO", 101)

    def get_idle_seconds(self):
        return 0.0


def _ist(iso_utc: str) -> str:
    return format_utc_to_bundle(parse_iso_utc(iso_utc)).ist_timestamp


def test_1_keyboard_events_and_app_usage_reconcile(tmp_path):
    db = ForensicsDatabase(tmp_path / "app_usage.db")
    now = datetime.now(timezone.utc)
    t1 = (now - timedelta(minutes=5)).isoformat()
    t2 = (now - timedelta(minutes=2)).isoformat()
    t3 = now.isoformat()

    sid = SessionManager(db).start_session("GLOBAL")
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO application_usage (usage_id, project_id, session_id, app_name, window_title_redacted, start_utc, end_utc, duration_seconds, confidence_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("USG-1", "GLOBAL", sid, "python.exe", "GDFO", t1, t2, 180.0, "VERIFIED"),
        )
        conn.execute(
            "INSERT INTO application_usage (usage_id, project_id, session_id, app_name, window_title_redacted, start_utc, end_utc, duration_seconds, confidence_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("USG-2", "GLOBAL", sid, "Antigravity.exe", "Editor", t2, t3, 120.0, "VERIFIED"),
        )
        conn.execute(
            "INSERT INTO keyboard_stats (stat_id, project_id, session_id, app_name, window_start_utc, window_end_utc, window_ist, total_keys, keys_per_minute, avg_hold_ms, category_counts_json, shortcut_counts_json, heatmap_json, confidence_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("KBS-1", "GLOBAL", sid, "python.exe", t1, t2, _ist(t1), 283, 94.3, 45.0, json.dumps({"ALPHA": 200, "WHITESPACE": 83}), "{}", json.dumps({"A": 200, "SPACE": 83}), "VERIFIED"),
        )
        conn.execute(
            "INSERT INTO keyboard_stats (stat_id, project_id, session_id, app_name, window_start_utc, window_end_utc, window_ist, total_keys, keys_per_minute, avg_hold_ms, category_counts_json, shortcut_counts_json, heatmap_json, confidence_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("KBS-2", "GLOBAL", sid, "Antigravity.exe", t2, t3, _ist(t2), 148, 74.0, 50.0, json.dumps({"ALPHA": 100, "CONTROL": 48}), "{}", json.dumps({"E": 100, "ENTER": 48}), "VERIFIED"),
        )

    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    md_text = res.markdown_path.read_text(encoding="utf-8")
    txt_text = res.txt_path.read_text(encoding="utf-8")

    assert "python.exe" in md_text and "Antigravity.exe" in md_text
    assert "431" in md_text
    assert "180.0" in md_text and "120.0" in md_text
    assert "python.exe" in txt_text and "Antigravity.exe" in txt_text
    db.close()


def test_2_active_session_duration_not_zero(tmp_path):
    db = ForensicsDatabase(tmp_path / "active_sess.db")
    start_utc = (datetime.now(timezone.utc) - timedelta(minutes=4)).isoformat()
    sid = SessionManager(db).start_session("GLOBAL")
    with db.transaction() as conn:
        conn.execute(
            "UPDATE sessions SET start_utc = ?, start_local = ?, start_ist = ? WHERE session_id = ?",
            (start_utc, start_utc, _ist(start_utc), sid),
        )

    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    assert "ACTIVE / PROVISIONAL" in res.markdown_path.read_text(encoding="utf-8")
    assert "ACTIVE / PROVISIONAL" in res.txt_path.read_text(encoding="utf-8")
    dur, state_label = compute_effective_session_duration(
        {"start_utc": start_utc, "end_utc": None, "state": "ACTIVE", "active_duration_seconds": 0.0},
        datetime.now(timezone.utc).isoformat(),
    )
    assert dur >= 230.0
    assert state_label == "ACTIVE / PROVISIONAL"
    db.close()


def test_3_midnight_ist_rollover():
    start_utc = "2026-12-20T18:29:51+00:00"
    ref_utc = "2026-12-20T18:33:51+00:00"
    assert _ist(start_utc) == "2026-12-20 23:59:51 IST"
    assert _ist(ref_utc) == "2026-12-21 00:03:51 IST"

    dur, label = compute_effective_session_duration(
        {"start_utc": start_utc, "end_utc": None, "state": "ACTIVE", "active_duration_seconds": 0.0},
        ref_utc,
    )
    assert dur == 240.0
    assert label == "ACTIVE / PROVISIONAL"


def test_4_document_text_events_in_all_formats(tmp_path):
    db = ForensicsDatabase(tmp_path / "doctext.db")
    notes = tmp_path / "notes.txt"
    notes.write_text("What's your name?\n", encoding="utf-8")

    res_empty = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports_empty")
    assert "No authorized document text events recorded." in res_empty.markdown_path.read_text(encoding="utf-8")
    assert "No authorized document text events recorded." in res_empty.txt_path.read_text(encoding="utf-8")

    rec = AuthorizedTextRecorder(db, SecurityPrivacyManager(), authorized_roots=[tmp_path])
    rec.record_text_change("GLOBAL", notes, "TEXT_INSERTED", inserted_text="What's your name?")

    res_pop = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports_pop")
    assert "What's your name?" in res_pop.markdown_path.read_text(encoding="utf-8")
    assert "What's your name?" in res_pop.txt_path.read_text(encoding="utf-8")
    assert res_pop.pdf_path.exists() and res_pop.pdf_path.read_bytes().startswith(b"%PDF-")
    db.close()


def test_5_missing_integrations_not_verified_zero():
    assert classify_section_status(0, integration_enabled=False) == EvidenceAvailability.INTEGRATION_NOT_ENABLED


def test_6_and_7_per_key_and_app_totals_reconcile(tmp_path):
    db = ForensicsDatabase(tmp_path / "reconcile.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    kb = KeyboardAnalyticsCollector(db, sec, _DummyWin(), enable_os_hook=False)
    kb.start()
    for i, vk in enumerate([0x41, 0x41, 0x41, 0x42, 0x42, 0x43], start=1):
        kb.record_key_event(vk, True, "Code.exe", monotonic_now=float(i))
        kb.record_key_event(vk, False, "Code.exe", monotonic_now=float(i) + 0.05)
    kb.stop(project_id="GLOBAL")

    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    assert res.validation_checks["DATABASE_RECONCILIATION"] == "PASS"
    assert res.overall_health == "HEALTHY"
    db.close()


def test_8_all_14_sections_unique_and_sequential(tmp_path):
    db = ForensicsDatabase(tmp_path / "sections.db")
    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    md_text = res.markdown_path.read_text(encoding="utf-8")
    found = [int(m) for m in re.findall(r"^## (\d+)\.\s", md_text, flags=re.MULTILINE)]
    assert found == list(range(1, 10))
    assert res.validation_checks["SECTION_COMPLETENESS"] == "PASS"
    assert res.section_count == 14
    db.close()


def test_9_no_essential_truncation_in_md_txt(tmp_path):
    db = ForensicsDatabase(tmp_path / "notrunc.db")
    notes = tmp_path / "design.txt"
    notes.write_text("Long authorized forensic entry", encoding="utf-8")
    long_text = "Detailed observation entry for verification without truncation across markdown and text exports"
    rec = AuthorizedTextRecorder(db, SecurityPrivacyManager(), authorized_roots=[tmp_path])
    rec.record_text_change("GLOBAL", notes, "TEXT_INSERTED", inserted_text=long_text)

    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    assert long_text in res.markdown_path.read_text(encoding="utf-8")
    assert long_text in res.txt_path.read_text(encoding="utf-8")
    db.close()


def test_10_last_updated_degraded_when_reconciliation_fails(tmp_path):
    bad = validate_reconciliation(
        total_key_presses=100,
        per_key_counts={"A": 40},
        app_kb_totals={"Code.exe": 40},
        kb_rows=[{"total_keys": 100, "app_name": "Code.exe"}],
        section_numbers=list(range(2, 15)),
    )
    assert bad.passed is False
    assert any("Per-key sum" in e for e in bad.errors)

    db = ForensicsDatabase(tmp_path / "degraded.db")
    now = datetime.now(timezone.utc).isoformat()
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO keyboard_stats (stat_id, project_id, session_id, app_name, window_start_utc, window_end_utc, window_ist, total_keys, keys_per_minute, avg_hold_ms, category_counts_json, shortcut_counts_json, heatmap_json, confidence_status) VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("KBS-BAD", "GLOBAL", "Code.exe", now, now, _ist(now), 99, 10.0, 10.0, json.dumps({"ALPHA": 5}), "{}", json.dumps({"A": 5}), "VERIFIED"),
        )

    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    assert res.overall_health == "DEGRADED"
    assert res.validation_checks["DATABASE_RECONCILIATION"] == "FAIL"
    status_txt = (res.pdf_path.parent / "Last_Updated.txt").read_text(encoding="utf-8")
    assert "status=DEGRADED" in status_txt
    assert "DATABASE_RECONCILIATION=FAIL" in status_txt
    db.close()


def test_11_pdf_md_txt_consistent_evidence_and_hashes(tmp_path):
    db = ForensicsDatabase(tmp_path / "consistent.db")
    rec = AuthorizedTextRecorder(db, SecurityPrivacyManager(), authorized_roots=[tmp_path])
    notes = tmp_path / "design.txt"
    notes.write_text("Player jump height 2.5m\n", encoding="utf-8")
    rec.record_text_change("GLOBAL", notes, "TEXT_INSERTED", inserted_text="Player jump height 2.5m")

    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    assert res.overall_health == "HEALTHY"
    for check_name in (
        "FILE_GENERATION",
        "PDF_INTEGRITY",
        "MARKDOWN_INTEGRITY",
        "TXT_INTEGRITY",
        "DATABASE_RECONCILIATION",
        "SECTION_COMPLETENESS",
        "EVIDENCE_CONSISTENCY",
    ):
        assert res.validation_checks[check_name] == "PASS"

    status_txt = (res.pdf_path.parent / "Last_Updated.txt").read_text(encoding="utf-8")
    pdf_sha = hashlib.sha256(res.pdf_path.read_bytes()).hexdigest()
    md_sha = hashlib.sha256(res.markdown_path.read_bytes()).hexdigest()
    txt_sha = hashlib.sha256(res.txt_path.read_bytes()).hexdigest()
    assert f"pdf_sha256={pdf_sha}" in status_txt
    assert f"markdown_sha256={md_sha}" in status_txt
    assert f"txt_sha256={txt_sha}" in status_txt
    assert "Player jump height 2.5m" in res.markdown_path.read_text(encoding="utf-8")
    assert "Player jump height 2.5m" in res.txt_path.read_text(encoding="utf-8")
    db.close()
