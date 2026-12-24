"""Comprehensive tests for full 104/105-key Windows keyboard visualization and analytics."""

from __future__ import annotations

import os
import sys

from PySide6.QtWidgets import QApplication

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector, classify_vk_code
from gdfo.monitoring.keyboard_layout import (
    build_windows_keyboard_layout,
    query_filtered_keyboard_analytics,
)
from gdfo.monitoring.session_manager import SessionManager
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator, _build_keyboard_heatmap_drawing
from gdfo.ui.keyboard_widget import FullKeyboardWidget


class _DummyWin(BaseOSAdapter):
    def get_capabilities(self):
        return PlatformCapabilities("Windows", "11", True, True, True, True, True)

    def get_active_window(self):
        return ActiveWindowInfo("Code.exe", "editor", 100)

    def get_idle_seconds(self):
        return 0.0


def test_01_layout_104_and_105_key_completeness():
    ansi = build_windows_keyboard_layout(iso_105=False)
    iso = build_windows_keyboard_layout(iso_105=True)
    assert len(ansi) == 105
    assert len(iso) == 106
    ids = {k.key_id for k in ansi}
    assert "FN" in ids
    for f_idx in range(1, 13):
        assert f"F{f_idx}" in ids
    for req in ("ESC", "PRTSCR", "SCRLK", "PAUSE", "INSERT", "HOME", "PGUP", "DELETE", "END", "PGDN", "UP", "DOWN", "LEFT", "RIGHT", "NUMLOCK", "NUMPAD_DIV", "NUMPAD_MUL", "NUMPAD_SUB", "NUMPAD_ADD", "NUMPAD_DEC", "NUMPAD_ENTER", "LCTRL", "RCTRL", "LALT", "RALT", "LSHIFT", "RSHIFT", "LWIN", "RWIN", "APPS"):
        assert req in ids
    for n in range(10):
        assert f"NUMPAD_{n}" in ids


def test_02_vk_classification_distinguishes_all_groups_and_unknown():
    # F1-F12, PrtSc, ScrLk, Pause
    for i in range(12):
        assert classify_vk_code(0x70 + i) == ("FUNCTION", f"F{i + 1}")
    assert classify_vk_code(0x2C) == ("FUNCTION", "PRTSCR")
    assert classify_vk_code(0x91) == ("FUNCTION", "SCRLK")
    assert classify_vk_code(0x13) == ("FUNCTION", "PAUSE")

    # Main 1 vs Numpad 1, Main Enter vs Numpad Enter, Main . vs Numpad .
    assert classify_vk_code(0x31) == ("0-9", "1")
    assert classify_vk_code(0x61) == ("NUMPAD", "NUMPAD_1")
    assert classify_vk_code(0x0D, is_extended=False) == ("ENTER", "ENTER")
    assert classify_vk_code(0x0D, is_extended=True) == ("NUMPAD", "NUMPAD_ENTER")
    assert classify_vk_code(0xBE) == ("SYMBOL", ".")
    assert classify_vk_code(0x6E) == ("NUMPAD", "NUMPAD_DEC")

    # Left vs Right Modifiers
    assert classify_vk_code(0xA2) == ("CTRL", "LCTRL")
    assert classify_vk_code(0xA3) == ("CTRL", "RCTRL")
    assert classify_vk_code(0xA4) == ("ALT", "LALT")
    assert classify_vk_code(0xA5) == ("ALT", "RALT")
    assert classify_vk_code(0xA0) == ("SHIFT", "LSHIFT")
    assert classify_vk_code(0xA1) == ("SHIFT", "RSHIFT")
    assert classify_vk_code(0x5B) == ("MODIFIER", "LWIN")
    assert classify_vk_code(0x5C) == ("MODIFIER", "RWIN")
    assert classify_vk_code(0x5D) == ("MODIFIER", "APPS")

    # Navigation & Arrows
    assert classify_vk_code(0x2D) == ("NAVIGATION", "INSERT")
    assert classify_vk_code(0x24) == ("NAVIGATION", "HOME")
    assert classify_vk_code(0x21) == ("NAVIGATION", "PGUP")
    assert classify_vk_code(0x2E) == ("NAVIGATION", "DELETE")
    assert classify_vk_code(0x23) == ("NAVIGATION", "END")
    assert classify_vk_code(0x22) == ("NAVIGATION", "PGDN")
    assert classify_vk_code(0x26) == ("ARROWS", "UP")
    assert classify_vk_code(0x28) == ("ARROWS", "DOWN")
    assert classify_vk_code(0x25) == ("ARROWS", "LEFT")
    assert classify_vk_code(0x27) == ("ARROWS", "RIGHT")

    # Unsupported key -> UNKNOWN
    assert classify_vk_code(0xFF) == ("UNKNOWN", "UNKNOWN")


def test_03_auto_repeat_reconciliation_and_filtered_analytics(tmp_path):
    db = ForensicsDatabase(tmp_path / "full_kb.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    sid1 = SessionManager(db).start_session("GLOBAL")

    kb = KeyboardAnalyticsCollector(db, sec, _DummyWin(), enable_os_hook=False)
    kb._active_session_id = sid1
    kb.start()

    # Main 1, Numpad 1, Main Enter, Numpad Enter, F5, RCTRL, Unknown, + auto-repeat on Main 1
    events = [
        (0x31, False, True, "Code.exe", 1.0),
        (0x31, False, True, "Code.exe", 1.1),  # Auto-repeat! Should not inflate total_keys or distinct_keys
        (0x31, False, False, "Code.exe", 1.2),
        (0x61, False, True, "Code.exe", 2.0),  # NUMPAD_1
        (0x61, False, False, "Code.exe", 2.05),
        (0x0D, False, True, "Code.exe", 3.0),  # ENTER
        (0x0D, False, False, "Code.exe", 3.05),
        (0x0D, True, True, "Code.exe", 4.0),   # NUMPAD_ENTER
        (0x0D, True, False, "Code.exe", 4.05),
        (0x74, False, True, "chrome.exe", 5.0),  # F5
        (0x74, False, False, "chrome.exe", 5.05),
        (0xA3, False, True, "chrome.exe", 6.0),  # RCTRL
        (0xA3, False, False, "chrome.exe", 6.05),
        (0xFF, False, True, "chrome.exe", 7.0),  # UNKNOWN
        (0xFF, False, False, "chrome.exe", 7.05),
    ]
    for vk, ext, down, app, mono in events:
        kb.record_key_event(vk, down, app, monotonic_now=mono, is_extended=ext)

    kb.stop(project_id="GLOBAL", session_id=sid1)

    all_fa = query_filtered_keyboard_analytics(db)
    assert all_fa.total_keys == 7
    assert all_fa.repeat_events == 1
    assert all_fa.distinct_keys == 7
    assert all_fa.per_key_counts["1"] == 1
    assert all_fa.per_key_counts["NUMPAD_1"] == 1
    assert all_fa.per_key_counts["ENTER"] == 1
    assert all_fa.per_key_counts["NUMPAD_ENTER"] == 1
    assert all_fa.per_key_counts["F5"] == 1
    assert all_fa.per_key_counts["RCTRL"] == 1
    assert all_fa.per_key_counts["UNKNOWN"] == 1
    assert sum(all_fa.group_counts.values()) == all_fa.total_keys

    # Application filter
    chrome_fa = query_filtered_keyboard_analytics(db, app_name="chrome.exe")
    assert chrome_fa.total_keys == 3
    assert set(chrome_fa.per_key_counts.keys()) == {"F5", "RCTRL", "UNKNOWN"}

    # Session filter
    sess_fa = query_filtered_keyboard_analytics(db, session_id=sid1)
    assert sess_fa.total_keys == 7

    # PDF + MD + TXT report generation with landscape 104-key heatmap
    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    assert res.overall_health == "HEALTHY"
    assert res.pdf_path.exists() and res.pdf_path.read_bytes().startswith(b"%PDF-")
    md = res.markdown_path.read_text(encoding="utf-8")
    txt = res.txt_path.read_text(encoding="utf-8")
    assert "NUMPAD_1" in md and "NUMPAD_ENTER" in md
    assert "KEYBOARD SECTION BREAKDOWN:" in txt
    assert "NUMPAD=2" in txt

    drawing = _build_keyboard_heatmap_drawing(all_fa.per_key_counts)
    assert drawing.width > 700
    db.close()


def test_04_small_screen_keyboard_widget_and_click_selection():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    w = FullKeyboardWidget()
    w.resize(640, 360)  # Small screen width -> QScrollArea handles horizontal scroll without hiding keys
    assert len(w._buttons) == 105

    w.update_counts({"NUMPAD_ENTER": 5, "ENTER": 3, "F12": 2})
    assert "5" in w._buttons["NUMPAD_ENTER"].text()
    assert "3" in w._buttons["ENTER"].text()

    clicked: list[str] = []
    w.keySelected.connect(clicked.append)
    w._buttons["NUMPAD_ENTER"].click()
    assert clicked == ["NUMPAD_ENTER"]

    w.set_iso_105(True)
    assert len(w._buttons) == 106
    assert "ISO_BS" in w._buttons
    w.close()
    app.processEvents()


def test_05_ansi_iso_ansi_switch_renders_visible_keys():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    w = FullKeyboardWidget()
    w.resize(1100, 380)
    w.show()
    w.update_counts({"A": 12, "ENTER": 7, "NUMPAD_ENTER": 4, "F1": 3})
    app.processEvents()

    def _assert_rendered(expected_count: int, require_iso: bool):
        assert len(w._buttons) == expected_count
        assert len(w._key_rects) == expected_count
        assert w.minimumHeight() >= 260
        assert w.height() > 0
        assert all(not r.isEmpty() and r.width() > 0 and r.height() > 0 for r in w._key_rects.values())
        assert all(btn.isVisible() for btn in w._buttons.values())
        if require_iso:
            assert "ISO_BS" in w._key_rects
            assert w._buttons["ISO_BS"].isVisible()
        else:
            assert "ISO_BS" not in w._key_rects
        assert "12" in w._buttons["A"].text()
        assert "7" in w._buttons["ENTER"].text()
        img = w.grab().toImage()
        assert not img.isNull()
        assert img.width() > 0 and img.height() > 0
        # Ensure canvas is not a single uniform blank color
        sample_colors = {
            img.pixel(x, y)
            for x in range(0, img.width(), max(1, img.width() // 25))
            for y in range(0, img.height(), max(1, img.height() // 15))
        }
        assert len(sample_colors) >= 2
        return img

    try:
        # 104-ANSI -> 105-ISO -> 104-ANSI
        _assert_rendered(105, require_iso=False)
        w.set_iso_105(True)
        app.processEvents()
        _assert_rendered(106, require_iso=True)
        w.set_iso_105(False)
        app.processEvents()
        _assert_rendered(105, require_iso=False)
    finally:
        w.close()
        app.processEvents()
