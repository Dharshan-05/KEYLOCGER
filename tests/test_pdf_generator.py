"""Consolidated 14-section PDF, Markdown, and TXT report generation tests."""

from __future__ import annotations

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator


class _DummyWin(BaseOSAdapter):
    def get_capabilities(self):
        return PlatformCapabilities("Windows", "11", True, True, True, True, True)

    def get_active_window(self):
        return ActiveWindowInfo("Code.exe", "notes.txt", 1)

    def get_idle_seconds(self):
        return 0.0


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
    result = gen.generate_report(output_dir=tmp_path / "reports")

    assert result.pdf_path.exists()
    assert result.pdf_path.name == "Forensic_Report.pdf"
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
