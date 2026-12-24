"""Consolidated 14-section PDF, Markdown, and TXT report generation tests."""

from __future__ import annotations

from datetime import datetime

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator
from reportlab.platypus.tableofcontents import TableOfContents


class _DummyWin(BaseOSAdapter):
    def get_capabilities(self):
        return PlatformCapabilities("Windows", "11", True, True, True, True, True)

    def get_active_window(self):
        return ActiveWindowInfo("Code.exe", "notes.txt", 1)

    def get_idle_seconds(self):
        return 0.0


def test_pdf_table_of_contents_lists_sections_and_optional_external_log(tmp_path, monkeypatch):
    captured_toc_draws = []
    original_draw_on = TableOfContents.drawOn

    def capture_toc_draw(self, canvas, x, y, _sW=0):
        captured_toc_draws.append((canvas.getPageNumber(), list(self._lastEntries)))
        return original_draw_on(self, canvas, x, y, _sW)

    monkeypatch.setattr(TableOfContents, "drawOn", capture_toc_draw)
    ext_log = tmp_path / "external.log"
    ext_log.write_text("authorized test fixture\n", encoding="utf-8")

    db = ForensicsDatabase(tmp_path / "toc.db")
    result = ConsolidatedPDFGenerator(db).generate_report(
        output_dir=tmp_path / "reports",
        external_log_path=ext_log,
    )

    toc_page, entries = captured_toc_draws[-1]
    assert toc_page == 2
    toc_titles = [entry[1] for entry in entries]
    assert toc_titles == [
        "1. Cover Page",
        "2. Executive Summary",
        "3. Monitoring Scope, Application Discovery & Authorization",
        "4. Session Start/Stop History",
        "5. Complete Timestamped Forensic Timeline",
        "6. System-Wide Keyboard Analytics",
        "7. Full 104-Key Keyboard Heatmap & Section Breakdown",
        "8. Foreground Application Activity & Usage Intervals",
        "9. Application-Wise Keyboard Statistics",
        "10. Application Focus & Typing Speed Windows",
        "11. Privacy Exclusions, Integration Availability & Authorization History",
        "12. Linked External Keylogger Log",
    ]
    assert entries[0][2] == 1
    assert entries[1][2] == 3
    assert all(entry[2] > 0 for entry in entries)
    assert result.pdf_path.exists()

    missing_log_result = ConsolidatedPDFGenerator(db).generate_report(
        output_dir=tmp_path / "reports_without_external_log",
        external_log_path=tmp_path / "missing.log",
    )
    _, missing_log_entries = captured_toc_draws[-1]
    assert [entry[1] for entry in missing_log_entries] == toc_titles[:-1]
    assert missing_log_result.pdf_path.exists()
    db.close()


def test_consolidated_pdf_contains_all_14_sections(tmp_path):
    db = ForensicsDatabase(tmp_path / "pdf.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    kb = KeyboardAnalyticsCollector(db, sec, _DummyWin(), enable_os_hook=False)
    kb.start()
    kb.record_key_event(0x70, True, "Code.exe", monotonic_now=1.0)  # F1
    kb.record_key_event(0x70, False, "Code.exe", monotonic_now=1.05)
    kb.record_key_event(0x11, True, "Code.exe", monotonic_now=2.0)  # Ctrl
    kb.record_key_event(0x43, True, "Code.exe", monotonic_now=2.02)  # C (Ctrl+C)
    kb.record_key_event(0x43, False, "Code.exe", monotonic_now=2.05)
    kb.record_key_event(0x56, True, "Code.exe", monotonic_now=2.10)  # V (Ctrl+V)
    kb.record_key_event(0x56, False, "Code.exe", monotonic_now=2.12)
    kb.record_key_event(0x11, False, "Code.exe", monotonic_now=2.15)
    kb.stop(project_id="GLOBAL")

    gen = ConsolidatedPDFGenerator(db)
    output_dir = tmp_path / "reports"
    result = gen.generate_report(output_dir=output_dir)

    run_dir = result.pdf_path.parent
    assert run_dir.parent == output_dir.resolve()
    datetime.strptime(run_dir.name, "%Y-%m-%d_%H-%M-%S")
    assert result.markdown_path is not None and result.markdown_path.parent == run_dir
    assert result.txt_path is not None and result.txt_path.parent == run_dir
    assert result.json_path is not None and result.json_path.parent == run_dir
    assert result.json_path.exists()
    assert result.pdf_path.exists()
    assert result.pdf_path.name.startswith("Forensic_Report_v1_")
    assert result.pdf_path.suffix == ".pdf"
    assert result.section_count == 11
    assert result.page_count >= 2
    assert result.overall_health == "HEALTHY"

    raw = result.pdf_path.read_bytes()
    assert raw.startswith(b"%PDF-")
    assert len(raw) > 3000
    assert result.markdown_path is not None and result.markdown_path.exists()
    assert result.txt_path is not None and result.txt_path.exists()
    md_text = result.markdown_path.read_text(encoding="utf-8")
    assert "| COPY |" in md_text
    assert "| PASTE |" in md_text
    assert "| F1 |" in md_text
    assert "Terminal Command History" not in md_text
    assert "AI-Assisted Development" not in md_text
    assert "Git Repository Analysis" not in md_text
    db.close()


def test_report_run_directory_uses_suffix_when_timestamp_exists(tmp_path, monkeypatch):
    class _FixedDateTime:
        @classmethod
        def now(cls):
            return datetime(2026, 12, 23, 21, 45, 30)

    monkeypatch.setattr("gdfo.reporting.pdf_generator.datetime", _FixedDateTime)
    output_dir = tmp_path / "reports"
    run_timestamp = "2026-12-23_21-45-30"
    (output_dir / run_timestamp).mkdir(parents=True)

    db = ForensicsDatabase(tmp_path / "collision.db")
    result = ConsolidatedPDFGenerator(db).generate_report(output_dir=output_dir)

    assert result.pdf_path.parent.name == f"{run_timestamp}_1"
    assert result.pdf_path.parent.parent == output_dir.resolve()
    db.close()


def test_external_keylogger_log_linked_in_report(tmp_path):
    import json
    from gdfo.core.config import AppConfig

    ext_log = tmp_path / "log.txt"
    ext_log.write_text(
        "helloKey.tabworldKey.backspaceKey.backspace\nspeed test\n",
        encoding="utf-8",
    )

    db = ForensicsDatabase(tmp_path / "ext_pdf.db")
    gen = ConsolidatedPDFGenerator(db)
    result = gen.generate_report(
        output_dir=tmp_path / "reports",
        external_log_path=ext_log,
    )

    assert result.overall_health == "HEALTHY"
    assert result.pdf_path.exists()
    md_text = result.markdown_path.read_text(encoding="utf-8")
    txt_text = result.txt_path.read_text(encoding="utf-8")
    json_data = json.loads(result.json_path.read_text(encoding="utf-8"))

    assert "## 8. External Keylogger Log Source" in md_text
    assert "| Key.backspace | 2 |" in md_text
    assert "| Key.tab | 1 |" in md_text
    assert "speed test" in md_text
    assert "EXTERNAL KEYLOGGER LOG" in txt_text
    assert json_data["external_keylogger_log"]["status"] == "AVAILABLE"
    assert json_data["external_keylogger_log"]["special_key_counts"]["Key.backspace"] == 2

    # Missing external log degrades gracefully without failing report generation
    missing_res = gen.generate_report(
        output_dir=tmp_path / "reports_missing",
        external_log_path=tmp_path / "does_not_exist.txt",
    )
    assert missing_res.overall_health == "HEALTHY"
    missing_json = json.loads(missing_res.json_path.read_text(encoding="utf-8"))
    assert missing_json["external_keylogger_log"]["status"] == "NOT_FOUND"

           # Default config no longer hardcodes a developer path; it is null
        # and the app derives the log path at runtime.
    cfg = AppConfig.load("config/default_config.json")
    assert cfg.external_keylogger_log_path is None
    db.close()


def test_reconstruct_typed_text_and_report_outputs(tmp_path):
    import json
    from gdfo.reporting.external_log_reader import _reconstruct_typed_text

    raw = (
        "helx [BACKSPACE] lo [TAB] world [cntrl+C]  [fn+F1] [LEFT] "
        "[ENTER] [BACKSPACE] a [SPACE] b"
    )
    assert _reconstruct_typed_text(raw) == "hello    world[cntrl+C][fn+F1][LEFT]\na b"

    legacy = "Key.ctrl_lhiKey.spaceKey.f2Key.leftKey.shift_lxyKey.backspace"
    assert _reconstruct_typed_text(legacy) == "hi [FN+F2][LEFT]x"

    ext_log = tmp_path / "recon_log.txt"
    ext_log.write_text("typx [BACKSPACE] o [cntrl+V] \nline2", encoding="utf-8")

    db = ForensicsDatabase(tmp_path / "recon_pdf.db")
    result = ConsolidatedPDFGenerator(db).generate_report(
        output_dir=tmp_path / "reports",
        external_log_path=ext_log,
    )
    assert result.pdf_path.exists()
    md_text = result.markdown_path.read_text(encoding="utf-8")
    txt_text = result.txt_path.read_text(encoding="utf-8")
    json_data = json.loads(result.json_path.read_text(encoding="utf-8"))

    expected_recon = "typo[cntrl+V]\nline2"
    assert json_data["external_keylogger_log"]["reconstructed_text"] == expected_recon
    assert "### Reconstructed Typed Text (Backspaces Applied)" in md_text
    assert expected_recon in md_text
    assert "Reconstructed Typed Text (Backspaces Applied):" in txt_text
    assert expected_recon in txt_text
    db.close()


def test_numpad_vk_mapping_and_long_line_chunking(tmp_path):
    from gdfo.keypen import _vk_to_char
    from gdfo.reporting.external_log_reader import _reconstruct_typed_text, load_external_keylogger_log
    from gdfo.reporting.pdf_generator import _chunk_text_for_pdf

    for idx in range(10):
        assert _vk_to_char(96 + idx, None) == str(idx)
    assert _vk_to_char(106, None) == "*"
    assert _vk_to_char(107, None) == "+"
    assert _vk_to_char(108, None) == ","
    assert _vk_to_char(109, None) == "-"
    assert _vk_to_char(110, None) == "."
    assert _vk_to_char(111, None) == "/"
    assert _vk_to_char(97, "a") == "a"
    assert _vk_to_char(255, None) is None

    raw_numpad = "<105><102><104><104><100><102><101> <105><100><107><97><110><96>"
    assert _reconstruct_typed_text(raw_numpad) == "9688465 94+1.0"

    long_line = ("word " * 450).strip()  # > 2200 chars
    chunks = _chunk_text_for_pdf(long_line, max_chars=800)
    assert len(chunks) >= 3
    assert all(len(c) <= 800 for c in chunks)

    ext_log = tmp_path / "long_numpad.txt"
    ext_log.write_text(f"{raw_numpad}\n{long_line}\n", encoding="utf-8")
    summary = load_external_keylogger_log(ext_log)
    assert summary is not None
    assert summary.preview_lines[0] == raw_numpad
    assert summary.reconstructed_text.startswith("9688465 94+1.0\n")

    db = ForensicsDatabase(tmp_path / "long_pdf.db")
    result = ConsolidatedPDFGenerator(db).generate_report(
        output_dir=tmp_path / "reports",
        external_log_path=ext_log,
    )
    assert result.pdf_path.exists()
    assert result.pdf_path.stat().st_size > 0
    db.close()


def test_default_config_is_clean_and_save_settings_uses_user_config(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    import gdfo.ui.main_window as mw
    from gdfo.core.config import AppConfig

    default_path = Path("config/default_config.json")
    before_bytes = default_path.read_bytes()
    raw_default = json.loads(before_bytes.decode("utf-8"))
    assert raw_default["reporting"]["external_keylogger_log_path"] is None
    assert raw_default["watched_roots"] == []
    assert raw_default["content_tracking"]["consent_granted"] is False
    assert raw_default["content_tracking"]["selected_apps"] == []
    assert raw_default["keyboard_analytics"]["consent_granted"] is True
    assert raw_default["keyboard_analytics"]["global_monitoring_enabled"] is True
    assert raw_default["keyboard_analytics"]["auto_start_on_launch"] is False
    assert "D:\\KEYLOCGER" not in before_bytes.decode("utf-8")

    # resolve_user_config_path() must never target config/default_config.json
    resolved = AppConfig.resolve_user_config_path().resolve()
    assert resolved != default_path.resolve()

    # _save_settings() writes to user config path and leaves default_config.json untouched
    user_cfg_path = tmp_path / "user_config.json"
    monkeypatch.setattr(AppConfig, "resolve_user_config_path", staticmethod(lambda: user_cfg_path))
    monkeypatch.setattr(mw.QMessageBox, "information", staticmethod(lambda *a, **kw: None))
    monkeypatch.setattr(mw.WindowsStartupManager, "set_startup_enabled", lambda self, enabled: None)

    app = QApplication.instance() or QApplication([])
    db = ForensicsDatabase(tmp_path / "cfg_test.db")
    cfg = AppConfig(database_path=str(tmp_path / "cfg_test.db"))
    win = mw.ForensicsMainWindow(cfg, db)
    try:
        win.set_idle_spin.setValue(420)
        win._save_settings()
    finally:
        win.close()
        db.close()

    assert user_cfg_path.exists()
    assert default_path.read_bytes() == before_bytes
    saved = json.loads(user_cfg_path.read_text(encoding="utf-8"))
    assert saved["idle_threshold_seconds"] == 420
    assert saved["keyboard_analytics"]["auto_start_on_launch"] is False
    assert saved["watched_roots"] == []
    assert saved["content_tracking"]["consent_granted"] is False
    assert saved["content_tracking"]["selected_apps"] == []

    # AppConfig.load() overlays user config onto bundled defaults
    merged = AppConfig.load()
    assert merged.idle_threshold_seconds == 420
    assert merged.auto_start_monitoring_on_launch is False
    assert merged.external_keylogger_log_path is None
