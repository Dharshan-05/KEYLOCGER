"""Regression tests for conditional Function Layer display rules (Cases A-D) and Fn tracking."""

from __future__ import annotations

import os
import sys

from PySide6.QtWidgets import QApplication

from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
from gdfo.core.config import AppConfig
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector
from gdfo.monitoring.keyboard_layout import (
    FN_COMBO_KEYS,
    build_windows_keyboard_layout,
    detect_fn_hardware_capability,
    query_filtered_keyboard_analytics,
)
from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator
from gdfo.ui.keyboard_widget import FullKeyboardWidget


class _DummyWin(BaseOSAdapter):
    def get_capabilities(self):
        return PlatformCapabilities("Windows", "11", True, True, True, True, True)

    def get_active_window(self):
        return ActiveWindowInfo("Code.exe", "editor", 101)

    def get_idle_seconds(self):
        return 0.0


def test_case_c_fn_unavailable_shows_single_notice_no_39_rows(tmp_path):
    assert len(FN_COMBO_KEYS) == 39
    detectable, msg = detect_fn_hardware_capability(None)
    assert detectable is False
    assert "PRESENT — NOT DETECTABLE" in msg

    db = ForensicsDatabase(tmp_path / "case_c.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    kb = KeyboardAnalyticsCollector(db, sec, _DummyWin(), enable_os_hook=False)
    kb.start()
    kb.record_key_event(0x70, True, "Code.exe", monotonic_now=1.0)
    kb.record_key_event(0x70, False, "Code.exe", monotonic_now=1.05)
    kb.stop(project_id="GLOBAL")

    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports")
    md = res.markdown_path.read_text(encoding="utf-8")
    txt = res.txt_path.read_text(encoding="utf-8")
    assert "Physical Fn key: PRESENT — NOT DETECTABLE" in md
    assert "Reason: Hardware firmware does not expose Fn events to Windows." in md
    assert "Physical Fn key: PRESENT — NOT DETECTABLE" in txt
    assert "Reason: Hardware firmware does not expose Fn events to Windows." in txt
    for combo in FN_COMBO_KEYS:
        assert combo not in md
        assert combo not in txt
    db.close()


def test_case_b_fn_supported_no_usage_shows_single_message(tmp_path):
    db = ForensicsDatabase(tmp_path / "case_b.db")
    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports", fn_detectable=True)
    md = res.markdown_path.read_text(encoding="utf-8")
    txt = res.txt_path.read_text(encoding="utf-8")
    assert "No Fn combinations recorded in this session." in md
    assert "No Fn combinations recorded in this session." in txt
    for combo in FN_COMBO_KEYS:
        assert combo not in md
        assert combo not in txt
    db.close()


def test_case_a_mixed_usage_shows_only_recorded_combinations(tmp_path):
    db = ForensicsDatabase(tmp_path / "case_a.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    FN_VK = 0xFC
    kb = KeyboardAnalyticsCollector(db, sec, _DummyWin(), enable_os_hook=False, fn_vk_code=FN_VK)
    kb.start()
    kb.record_key_event(FN_VK, True, "Code.exe", monotonic_now=1.0)
    kb.record_key_event(0x70, True, "Code.exe", monotonic_now=1.1)   # FN+F1
    kb.record_key_event(0x70, False, "Code.exe", monotonic_now=1.15)
    kb.record_key_event(0x26, True, "Code.exe", monotonic_now=1.2)   # FN+UP
    kb.record_key_event(0x26, False, "Code.exe", monotonic_now=1.25)
    kb.record_key_event(0x61, True, "Code.exe", monotonic_now=1.3)   # FN+NUMPAD_1
    kb.record_key_event(0x61, False, "Code.exe", monotonic_now=1.35)
    kb.record_key_event(FN_VK, False, "Code.exe", monotonic_now=1.4)
    kb.stop(project_id="GLOBAL")

    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports", fn_detectable=True)
    md = res.markdown_path.read_text(encoding="utf-8")
    txt = res.txt_path.read_text(encoding="utf-8")
    for used in ("FN+F1", "FN+UP", "FN+NUMPAD_1"):
        assert f"| {used} | 1 events |" in md
        assert used in txt and "1 events" in txt
    for unused in ("FN+F2", "FN+F3", "FN+DOWN", "FN+NUMPAD_9"):
        assert unused not in md
        assert unused not in txt
    db.close()


def test_case_d_fn_unsupported_shows_single_message(tmp_path):
    db = ForensicsDatabase(tmp_path / "case_d.db")
    res = ConsolidatedPDFGenerator(db).generate_report(output_dir=tmp_path / "reports", fn_supported=False)
    md = res.markdown_path.read_text(encoding="utf-8")
    txt = res.txt_path.read_text(encoding="utf-8")
    assert "Function Layer Detection: UNSUPPORTED" in md
    assert "Function Layer Detection: UNSUPPORTED" in txt
    for combo in FN_COMBO_KEYS:
        assert combo not in md
        assert combo not in txt
    db.close()


def test_app_config_and_live_monitor_fn_vk_wiring(tmp_path):
    cfg_path = tmp_path / "cfg.json"
    cfg = AppConfig(fn_vk_code=0xFC)
    cfg.save(cfg_path)
    loaded = AppConfig.load(cfg_path)
    assert loaded.fn_vk_code == 0xFC

    db = ForensicsDatabase(tmp_path / "wiring.db")
    sec = SecurityPrivacyManager()
    mon = LiveDevelopmentMonitor(db, loaded, _DummyWin(), sec)
    assert mon.keyboard.fn_vk_code == 0xFC
    assert mon.keyboard.fn_detectable is True
    db.close()


def test_ansi_iso_layouts_and_fn_widget_states():
    assert len(build_windows_keyboard_layout(iso_105=False)) == 105
    assert len(build_windows_keyboard_layout(iso_105=True)) == 106

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    w = FullKeyboardWidget()
    assert "FN" in w._buttons
    assert "N/D" in w._buttons["FN"].text()
    w.set_fn_detectable(True)
    w.update_counts({"FN": 3})
    assert "3" in w._buttons["FN"].text()
    w.close()
    app.processEvents()
