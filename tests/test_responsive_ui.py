"""Responsive layout, HiDPI, collapsible navigation, and keyboard scaling tests."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QApplication

from gdfo.core.config import AppConfig
from gdfo.db.database import ForensicsDatabase
from gdfo.main import _configure_hidpi
from gdfo.ui.keyboard_widget import FullKeyboardWidget
from gdfo.ui.main_window import ForensicsMainWindow, NAV_ITEMS, NAV_SHORT_LABELS


def test_hidpi_configuration_helper() -> None:
    _configure_hidpi()


def test_responsive_breakpoints_sidebar_and_splitter(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    db = ForensicsDatabase(tmp_path / "resp.db")
    cfg = AppConfig(database_path=str(tmp_path / "resp.db"))
    win = ForensicsMainWindow(cfg, db)
    try:
        # Compact breakpoint (< 1050)
        win._sidebar_user_override = None
        win._apply_responsive_layout(920)
        assert win._sidebar_collapsed is True
        assert win.sidebar_frame.maximumWidth() == 64
        assert win.nav_list.item(0).text() == NAV_SHORT_LABELS[0]
        assert win.nav_list.item(0).toolTip() == NAV_ITEMS[0]
        assert win._rep_splitter.orientation() == Qt.Orientation.Vertical
        ov_cols = {win._ov_cards_grid.getItemPosition(i)[1] for i in range(win._ov_cards_grid.count())}
        rep_cols = {win._rep_kpi_grid.getItemPosition(i)[1] for i in range(win._rep_kpi_grid.count())}
        assert ov_cols == {0, 1}
        assert rep_cols == {0, 1}

        # Medium breakpoint (1050..1399)
        win._apply_responsive_layout(1280)
        assert win._sidebar_collapsed is False
        assert win.nav_list.item(0).text() == NAV_ITEMS[0]
        assert win._rep_splitter.orientation() == Qt.Orientation.Horizontal
        ov_cols = {win._ov_cards_grid.getItemPosition(i)[1] for i in range(win._ov_cards_grid.count())}
        rep_cols = {win._rep_kpi_grid.getItemPosition(i)[1] for i in range(win._rep_kpi_grid.count())}
        assert ov_cols == {0, 1, 2}
        assert rep_cols == {0, 1, 2, 3}

        # Wide breakpoint (>= 1400)
        win._apply_responsive_layout(1600)
        ov_cols = {win._ov_cards_grid.getItemPosition(i)[1] for i in range(win._ov_cards_grid.count())}
        assert ov_cols == {0, 1, 2, 3, 4}

        # Manual sidebar toggle overrides auto state
        win._toggle_sidebar()
        assert win._sidebar_collapsed is True
        win._toggle_sidebar()
        assert win._sidebar_collapsed is False

        # Geometry save/restore helpers work cleanly
        win._save_window_geometry()
        win._restore_window_geometry()
    finally:
        win.close()
        db.close()


def test_full_keyboard_widget_scales_with_width() -> None:
    app = QApplication.instance() or QApplication([])
    kb = FullKeyboardWidget()
    try:
        kb.resize(700, 320)
        kb.resizeEvent(QResizeEvent(QSize(700, 320), QSize(1000, 320)))
        assert kb._unit_px >= kb.MIN_UNIT_PX
        assert kb._unit_px <= 32

        kb.resize(1500, 420)
        kb.resizeEvent(QResizeEvent(QSize(1500, 420), QSize(700, 320)))
        assert kb._unit_px <= kb.MAX_UNIT_PX
        assert kb._unit_px >= 46
    finally:
        kb.close()
