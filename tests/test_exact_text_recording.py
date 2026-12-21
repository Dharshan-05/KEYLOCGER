"""Regression tests for exact document text recording, reconstruction, UI review, and reports."""

from __future__ import annotations

import json
import os
import sys

import pytest
from PySide6.QtWidgets import QApplication

from gdfo.core.config import AppConfig
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.session_manager import SessionManager
from gdfo.monitoring.text_recorder import AuthorizedTextRecorder
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator
from gdfo.ui.main_window import ForensicsMainWindow


def test_01_exact_diff_unicode_tamil_multiline_undo_redo_and_save(tmp_path):
    db = ForensicsDatabase(tmp_path / "exact_text.db")
    sec = SecurityPrivacyManager()
    rec = AuthorizedTextRecorder(db, sec, authorized_roots=[tmp_path])
    sess_mgr = SessionManager(db)
    s1 = sess_mgr.start_session("GLOBAL")

    doc = tmp_path / "notes.txt"
    doc.write_text("", encoding="utf-8")

    # 1. Exact insertion + Tamil/Unicode + special chars
    e1 = rec.record_document_diff("GLOBAL", doc, "", "Hello ", session_id=s1, cursor_pos=6)
    e2 = rec.record_document_diff("GLOBAL", doc, "Hello ", "Hello வணக்கம்! ★ <> &", session_id=s1, cursor_pos=22)
    # 2. Deletion
    e3 = rec.record_document_diff("GLOBAL", doc, "Hello வணக்கம்! ★ <> &", "Hello வணக்கம்!", session_id=s1, cursor_pos=15)
    # 3. Replacement
    e4 = rec.record_document_diff("GLOBAL", doc, "Hello வணக்கம்!", "Hi வணக்கம்!", session_id=s1, cursor_pos=2)
    # 4. Multiline paste
    e5 = rec.record_document_diff("GLOBAL", doc, "Hi வணக்கம்!", "Hi வணக்கம்!\nLine 2\nLine 3", session_id=s1, cursor_pos=25)
    # 5. Undo & Redo
    e6 = rec.record_document_diff("GLOBAL", doc, "Hi வணக்கம்!\nLine 2\nLine 3", "Hi வணக்கம்!", session_id=s1, action_override="UNDO")
    e7 = rec.record_document_diff("GLOBAL", doc, "Hi வணக்கம்!", "Hi வணக்கம்!\nLine 2\nLine 3", session_id=s1, action_override="REDO")
    # 6. Save
    e8 = rec.record_document_diff("GLOBAL", doc, "Hi வணக்கம்!\nLine 2\nLine 3", "Hi வணக்கம்!\nLine 2\nLine 3", session_id=s1, is_unsaved=False, action_override="DOCUMENT_SAVED")

    assert [e.action for e in (e1, e2, e3, e4, e5, e6, e7, e8)] == [
        "TEXT_INSERTED",
        "TEXT_INSERTED",
        "TEXT_DELETED",
        "TEXT_REPLACED",
        "MULTILINE_PASTE",
        "UNDO",
        "REDO",
        "DOCUMENT_SAVED",
    ]
    assert [e.sequence_no for e in (e1, e2, e3, e4, e5, e6, e7, e8)] == list(range(1, 9))

    # Session separation
    sess_mgr.stop_session()
    s2 = sess_mgr.start_session("GLOBAL")
    e9 = rec.record_document_diff("GLOBAL", doc, "Hi வணக்கம்!\nLine 2\nLine 3", "Hi வணக்கம்!\nLine 2\nLine 3\nSession2", session_id=s2)
    assert len(rec.get_document_events(file_path=str(doc.resolve()), session_id=s1)) == 8
    assert len(rec.get_document_events(file_path=str(doc.resolve()), session_id=s2)) == 1
    assert e9.sequence_no == 9

    # Reconstruction at previous sequence (seq=2) and current (seq=9)
    prev_txt, ok_prev, _ = rec.reconstruct_document_state(str(doc.resolve()), up_to_sequence=2)
    assert ok_prev and prev_txt == "Hello வணக்கம்! ★ <> &"
    cur_txt, ok_cur, _ = rec.reconstruct_document_state(str(doc.resolve()))
    assert ok_cur and cur_txt == "Hi வணக்கம்!\nLine 2\nLine 3\nSession2"

    # Search & Export
    hits = rec.get_document_events(search_query="வணக்கம்")
    assert len(hits) >= 7
    exp_path = rec.export_document_history(str(doc.resolve()), tmp_path / "export.json")
    exp_data = json.loads(exp_path.read_text(encoding="utf-8"))
    assert exp_data["reconstruction_complete"] is True
    assert len(exp_data["events"]) == 9

    # Reports consistency
    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    md = res.markdown_path.read_text(encoding="utf-8")
    txt = res.txt_path.read_text(encoding="utf-8")
    assert "Exact Document Text History" in md
    assert "EXACT DOCUMENT TEXT HISTORY" in txt
    assert "Reconstructed Document Content" in md
    assert "RECONSTRUCTED DOCUMENT CONTENT" in txt
    assert "Hi வணக்கம்!\nLine 2\nLine 3\nSession2" in md
    assert "Hi வணக்கம்!\nLine 2\nLine 3\nSession2" in txt
    assert res.pdf_path.exists() and res.pdf_path.read_bytes().startswith(b"%PDF-")
    db.close()


def test_02_privacy_exclusions_block_env_outside_roots_and_secrets(tmp_path):
    db = ForensicsDatabase(tmp_path / "priv.db")
    ws = tmp_path / "ws"
    ws.mkdir()
    rec = AuthorizedTextRecorder(db, SecurityPrivacyManager(), authorized_roots=[ws])

    env_file = ws / ".env"
    env_file.write_text("API_KEY=123", encoding="utf-8")
    with pytest.raises(PermissionError):
        rec.record_document_diff("GLOBAL", env_file, "", "API_KEY=123")

    outside = tmp_path / "outside.txt"
    outside.write_text("hello", encoding="utf-8")
    with pytest.raises(PermissionError):
        rec.record_document_diff("GLOBAL", outside, "", "hello")

    doc = ws / "notes.txt"
    doc.write_text("", encoding="utf-8")
    with pytest.raises(PermissionError):
        rec.record_document_diff("GLOBAL", doc, "", "ghp_1234567890abcdefghijklmnopqrstuvwxyz")
    db.close()


def test_03_ui_exact_text_history_viewer_displays_text_and_diff(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    db = ForensicsDatabase(tmp_path / "ui_eth.db")
    cfg = AppConfig()
    cfg.database_path = str(tmp_path / "ui_eth.db")
    doc = tmp_path / "story.txt"
    doc.write_text("", encoding="utf-8")

    rec = AuthorizedTextRecorder(db, SecurityPrivacyManager(), authorized_roots=[tmp_path])
    rec.record_document_diff("GLOBAL", doc, "", "Initial exact line", is_unsaved=True, cursor_pos=18)

    win = ForensicsMainWindow(cfg, db)
    win.refresh_all_views()
    win.nav_list.setCurrentRow(6)  # Exact Text History
    assert win.eth_tbl.rowCount() == 1
    win.eth_tbl.selectRow(0)
    app.processEvents()
    assert "Initial exact line" in win.eth_full_viewer.toPlainText()
    assert "Initial exact line" in win.eth_diff_viewer.toPlainText()
    win._quitting = True
    win.close()
    db.close()
    app.processEvents()
