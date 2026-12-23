"""Main PySide6 desktop window for GDFO — Global Digital Forensics & Observation."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import time
from pathlib import Path

import psutil

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gdfo.adapters import get_os_adapter
from gdfo.adapters.windows_startup import WindowsStartupManager
from gdfo.analysis.evidence_manager import EvidenceConfidenceManager
from gdfo.analysis.timeline_engine import TimelineReconstructionEngine
from gdfo.core.config import AppConfig
from gdfo.core.paths import get_persistent_data_dir, get_resource_path, is_frozen
from gdfo.core.security import SecurityPrivacyManager
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.document_recorder import ProjectDocumentRecorder
from gdfo.monitoring.keyboard_layout import FN_COMBO_KEYS, FilteredKeyboardAnalytics, format_function_layer_display, key_group_for_id, query_filtered_keyboard_analytics
from gdfo.monitoring.live_monitor import LiveDevelopmentMonitor
from gdfo.monitoring.text_recorder import AuthorizedTextRecorder
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator
from gdfo.ui.app_access_page import ApplicationAccessManagerPage
from gdfo.ui.keyboard_widget import FullKeyboardWidget
from gdfo.ui.theme import DARK_CRIMSON_QSS

logger = logging.getLogger(__name__)

NAV_ITEMS = [
    "Overview",
    "Live Monitor",
    "Session History",
    "Keyboard Analytics",
    "Application Activity",
    "Application Access Manager",
    "Forensic Reports",
    "Settings",
]


def _make_table(headers: list[str]) -> QTableWidget:
    tbl = QTableWidget(0, len(headers))
    tbl.setHorizontalHeaderLabels(headers)
    tbl.setAlternatingRowColors(True)
    tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    return tbl


def _populate_table(tbl: QTableWidget, rows: list[list[str]]) -> None:
    tbl.setRowCount(len(rows))
    for r_idx, row in enumerate(rows):
        for c_idx, val in enumerate(row):
            tbl.setItem(r_idx, c_idx, QTableWidgetItem(str(val)))


class ForensicsMainWindow(QMainWindow):
    """GDFO — Global Digital Forensics & Observation primary desktop window."""

    def __init__(self, config: AppConfig, db: ForensicsDatabase) -> None:
        super().__init__()
        self.config = config
        self.db = db
        self.os_adapter = get_os_adapter()
        self.security = SecurityPrivacyManager(config.approved_dev_apps)
        self.security.set_keyboard_consent(config.keyboard_consent_granted)

        self.evidence_manager = EvidenceConfidenceManager(db)
        self.timeline_engine = TimelineReconstructionEngine(db)
        self.doc_recorder = ProjectDocumentRecorder(db, self.security)
        self.text_recorder = AuthorizedTextRecorder(db, self.security, config.watched_roots)
        self.pdf_generator = ConsolidatedPDFGenerator(db)
        self.monitor = LiveDevelopmentMonitor(
            db,
            config,
            self.os_adapter,
            self.security,
            on_project_activity=self._on_activity,
        )
        self._editor_file_path: Path | None = None
        self._editor_last_text: str = ""
        self._editor_loading: bool = False
        self._kb_heatmap_cards: dict[str, QLabel] = {}
        self._quitting: bool = False
        self._keypen_proc: subprocess.Popen | None = None
        self._keypen_listener: object | None = None

        self.setWindowTitle("GDFO — Global Digital Forensics & Observation")
        self.resize(1360, 860)
        self.setStyleSheet(DARK_CRIMSON_QSS)

        self._build_ui()
        self._setup_tray()

        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh_live_views)
        self._refresh_timer.start(500)

        self.refresh_all_views()
        if self.config.auto_start_monitoring_on_launch and self.config.keyboard_consent_granted:
            QTimer.singleShot(250, self._start_monitoring)

    def _on_activity(self, _scope: str, _reason: str) -> None:
        pass

    def _build_ui(self) -> None:
        central = QWidget()
        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Left sidebar
        sidebar_frame = QFrame()
        sidebar_frame.setFixedWidth(228)
        sidebar_frame.setStyleSheet("QFrame { background-color: #14171D; border-right: 1px solid #232834; }")
        sidebar_layout = QVBoxLayout(sidebar_frame)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)

        brand_box = QFrame()
        brand_box.setStyleSheet("QFrame { background-color: #14171D; border-bottom: 2px solid #B91C1C; padding: 14px 14px; }")
        brand_lay = QVBoxLayout(brand_box)
        brand_lay.setContentsMargins(4, 2, 4, 2)
        brand_lay.setSpacing(2)
        brand = QLabel("GDFO // FORENSICS")
        brand.setStyleSheet("font-size: 15px; font-weight: 800; color: #FFFFFF; border: none;")
        brand_sub = QLabel("Global Observation & Audit")
        brand_sub.setStyleSheet("font-size: 11px; color: #94A3B8; border: none;")
        brand_lay.addWidget(brand)
        brand_lay.addWidget(brand_sub)
        sidebar_layout.addWidget(brand_box)

        self.nav_list = QListWidget()
        self.nav_list.setObjectName("SidebarNav")
        for item in NAV_ITEMS:
            self.nav_list.addItem(item)
        self.nav_list.setCurrentRow(0)
        self.nav_list.currentRowChanged.connect(self._on_nav_changed)
        sidebar_layout.addWidget(self.nav_list)

        sidebar_footer = QLabel("v0.3.1  •  Consent-Based Mode")
        sidebar_footer.setStyleSheet("padding: 10px 14px; font-size: 11px; color: #64748B; border-top: 1px solid #232834;")
        sidebar_layout.addWidget(sidebar_footer)
        root_layout.addWidget(sidebar_frame)

        # Right content area
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(14, 12, 14, 12)
        right_layout.setSpacing(12)

        # Top control bar (styled card)
        top_frame = QFrame()
        top_frame.setObjectName("TopBar")
        top_bar = QHBoxLayout(top_frame)
        top_bar.setContentsMargins(12, 8, 12, 8)
        top_bar.setSpacing(10)

        self.consent_chk = QCheckBox("Keyboard Consent")
        self.consent_chk.setChecked(self.config.keyboard_consent_granted)
        self.consent_chk.toggled.connect(self._on_consent_toggled)
        top_bar.addWidget(self.consent_chk)

        self.session_status_lbl = QLabel("Session: IDLE")
        self.session_status_lbl.setStyleSheet(
            "padding: 5px 12px; border-radius: 5px; background-color: #1E242E; "
            "border: 1px solid #334155; color: #F87171; font-weight: 700;"
        )
        top_bar.addWidget(self.session_status_lbl)

        top_bar.addStretch()

        self.start_btn = QPushButton("START MONITORING")
        self.start_btn.setObjectName("PrimaryBtn")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.clicked.connect(self._start_monitoring)
        top_bar.addWidget(self.start_btn)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.clicked.connect(self._stop_monitoring)
        top_bar.addWidget(self.stop_btn)

        self.clear_btn = QPushButton("Clear History")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self._clear_history)
        top_bar.addWidget(self.clear_btn)

        right_layout.addWidget(top_frame)

        # Pages stack
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_overview_page())
        self.stack.addWidget(self._build_live_monitor_page())
        self.stack.addWidget(self._build_session_history_page())
        self.stack.addWidget(self._build_keyboard_page())
        self.stack.addWidget(self._build_app_activity_page())
        self.app_access_page = ApplicationAccessManagerPage(
            self.monitor.app_access,
            on_view_history=self._jump_to_app_history,
            on_permissions_changed=self._populate_apps_list,
        )
        self.stack.addWidget(self.app_access_page)
        self.stack.addWidget(self._build_reports_page())
        self.stack.addWidget(self._build_settings_page())
        right_layout.addWidget(self.stack)

        root_layout.addWidget(right_widget)
        self.setCentralWidget(central)

    def _setup_tray(self) -> None:
        self.tray_icon = QSystemTrayIcon(self)
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.tray_icon.setIcon(icon)
        self.tray_icon.setToolTip("GDFO — Global Digital Forensics & Observation — Idle")

        menu = QMenu(self)
        show_act = menu.addAction("Show GDFO")
        show_act.triggered.connect(self.showNormal)
        start_act = menu.addAction("Start Monitoring")
        start_act.triggered.connect(self._start_monitoring)
        stop_act = menu.addAction("Stop Monitoring")
        stop_act.triggered.connect(self._stop_monitoring)
        menu.addSeparator()
        quit_act = menu.addAction("Quit")
        quit_act.triggered.connect(self._quit_application)

        self.tray_icon.setContextMenu(menu)
        self.tray_icon.show()

    def _on_nav_changed(self, idx: int) -> None:
        if 0 <= idx < self.stack.count():
            self.stack.setCurrentIndex(idx)
            self.refresh_all_views()

    def _on_global_kb_toggled(self, checked: bool) -> None:
        self.config.global_keyboard_monitoring_enabled = checked
        if not checked and self.monitor.keyboard.is_running:
            self.monitor.keyboard.stop()

    def _jump_to_app_history(self, exe_name: str) -> None:
        idx = NAV_ITEMS.index("Application Activity")
        self.nav_list.setCurrentRow(idx)
        self.refresh_all_views()

    def _on_consent_toggled(self, checked: bool) -> None:
        self.config.keyboard_consent_granted = checked
        self.security.set_keyboard_consent(checked)
        if not checked and self.monitor.keyboard.is_running:
            self.monitor.keyboard.stop()

    def _confirm_content_tracking(self) -> bool:
        apps_txt = ", ".join(self.config.content_tracking_apps) or "(none selected)"
        roots_txt = ", ".join(self.config.watched_roots) or "(none configured — add in Settings)"
        reply = QMessageBox.question(
            self,
            "Confirm Content Tracking",
            "Enable exact document content tracking for your selected apps and watched folders?\n\n"
            f"Selected Apps: {apps_txt}\n"
            f"Watched Folders: {roots_txt}\n\n"
            "Only non-sensitive documents in Watched Folders (or authorized editor streams) "
            "edited by your selected apps will be recorded. Passwords, .env files, and "
            "credentials are never recorded.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        return reply == QMessageBox.StandardButton.Yes

    def _on_content_consent_toggled(self, checked: bool) -> None:
        if checked and not self._confirm_content_tracking():
            self.content_consent_chk.blockSignals(True)
            self.content_consent_chk.setChecked(False)
            self.content_consent_chk.blockSignals(False)
            self.config.content_tracking_consent_granted = False
            if hasattr(self, "set_content_consent_chk"):
                self.set_content_consent_chk.setChecked(False)
            return
        self.config.content_tracking_consent_granted = checked
        if hasattr(self, "set_content_consent_chk"):
            self.set_content_consent_chk.setChecked(checked)

    def _make_page_header(self, title_text: str, subtitle_text: str, actions: list[QPushButton] | None = None) -> QFrame:
        hdr_frame = QFrame()
        hdr_frame.setStyleSheet(
            "QFrame { background-color: #161A22; border: 1px solid #262C38; "
            "border-left: 4px solid #B91C1C; border-radius: 8px; padding: 10px 14px; }"
        )
        hdr = QHBoxLayout(hdr_frame)
        hdr.setContentsMargins(6, 4, 6, 4)
        tbox = QVBoxLayout()
        tbox.setSpacing(2)
        t_lbl = QLabel(title_text)
        t_lbl.setStyleSheet("font-size: 17px; font-weight: 700; color: #F8FAFC; border: none;")
        s_lbl = QLabel(subtitle_text)
        s_lbl.setStyleSheet("font-size: 12px; color: #94A3B8; border: none;")
        tbox.addWidget(t_lbl)
        tbox.addWidget(s_lbl)
        hdr.addLayout(tbox)
        hdr.addStretch()
        for btn in actions or []:
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            hdr.addWidget(btn)
        return hdr_frame

    # -------------------- PAGE 0: OVERVIEW --------------------
    def _build_overview_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        layout.addWidget(
            self._make_page_header(
                "Overview — Global Digital Forensics & Observation",
                "Real-time system-wide telemetry, session lifecycle, and latest dossier summary",
            )
        )

        cards = QGridLayout()
        cards.setSpacing(10)
        self.ov_sessions = QLabel("Sessions: 0")
        self.ov_keys = QLabel("Total Key Presses: 0")
        self.ov_apps = QLabel("App Intervals: 0")
        self.ov_files = QLabel("File Events: 0")
        self.ov_report = QLabel("Latest Report: None")
        accents = ["#B91C1C", "#3B82F6", "#10B981", "#F59E0B", "#8B5CF6"]
        for idx, lbl in enumerate([self.ov_sessions, self.ov_keys, self.ov_apps, self.ov_files, self.ov_report]):
            lbl.setStyleSheet(
                f"padding: 12px 14px; background-color: #14171D; border: 1px solid #262C38; "
                f"border-top: 2px solid {accents[idx]}; border-radius: 8px; font-weight: 700; font-size: 13px; color: #F8FAFC;"
            )
            cards.addWidget(lbl, idx // 3, idx % 3)
        layout.addLayout(cards)

        tbl_card = QFrame()
        tbl_card.setStyleSheet("QFrame { background-color: #14171D; border: 1px solid #262C38; border-radius: 8px; }")
        tbl_lay = QVBoxLayout(tbl_card)
        tbl_lay.setContentsMargins(10, 10, 10, 10)
        tbl_lay.setSpacing(6)
        ev_hdr = QLabel("Recent Forensic Events")
        ev_hdr.setStyleSheet("font-size: 13px; font-weight: 700; color: #E2E8F0; border: none;")
        tbl_lay.addWidget(ev_hdr)
        self.ov_events_tbl = _make_table(["IST Timestamp", "Source", "Type", "Confidence", "Summary"])
        tbl_lay.addWidget(self.ov_events_tbl)
        layout.addWidget(tbl_card, 1)
        return page

    # -------------------- PAGE 1: LIVE MONITOR --------------------
    def _build_live_monitor_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        layout.addWidget(
            self._make_page_header(
                "Live Global Monitor",
                "Streaming OS-level foreground focus, keyboard flush windows, and file events",
            )
        )

        self.lm_health_lbl = QLabel("Collector Health: IDLE | Active Window: - | Watched Roots: 0")
        self.lm_health_lbl.setStyleSheet(
            "background-color: #14171D; border: 1px solid #262C38; border-radius: 6px; "
            "padding: 8px 12px; font-weight: 600; color: #CBD5E1;"
        )
        layout.addWidget(self.lm_health_lbl)

        self.lm_events_tbl = _make_table(["UTC", "IST", "Source", "Type", "Confidence", "Summary"])
        layout.addWidget(self.lm_events_tbl, 1)
        return page

    # -------------------- PAGE 2: SESSION HISTORY --------------------
    def _build_session_history_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        rec_btn = QPushButton("Recover Interrupted Sessions")
        rec_btn.clicked.connect(self._recover_sessions)
        exp_btn = QPushButton("Export Sessions JSON")
        exp_btn.clicked.connect(self._export_sessions_json)
        layout.addWidget(
            self._make_page_header(
                "Session History",
                "Monitored observation sessions with IST timestamps, active duration, and crash recovery",
                [rec_btn, exp_btn],
            )
        )

        self.sess_tbl = _make_table(["Session ID", "State", "Start IST", "Stop IST", "Active (s)", "Idle (s)"])
        layout.addWidget(self.sess_tbl, 1)
        return page

    # -------------------- PAGE 3: KEYBOARD ANALYTICS --------------------
    def _build_keyboard_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)
        flush_btn = QPushButton("Flush Live Stats Now")
        flush_btn.setObjectName("PrimaryBtn")
        flush_btn.clicked.connect(self._flush_kb_now)
        layout.addWidget(
            self._make_page_header(
                "Keyboard Analytics (Consent-Based, Aggregate Only)",
                "Raw typed text, passwords, clipboard contents, and keystroke sequences are NEVER captured.",
                [flush_btn],
            )
        )

        self.global_kb_enabled_chk = QCheckBox(
            "Global Keyboard Monitoring Enabled (Aggregate Metadata Only — Independent of Per-App Permissions)"
        )
        self.global_kb_enabled_chk.setChecked(self.config.global_keyboard_monitoring_enabled)
        self.global_kb_enabled_chk.toggled.connect(self._on_global_kb_toggled)
        layout.addWidget(self.global_kb_enabled_chk)

        self.kb_banner = QLabel("SYSTEM-WIDE KEYBOARD TRACKING STOPPED")
        self.kb_banner.setStyleSheet("padding: 8px 12px; background-color: #2A1215; border: 1px solid #B91C1C; border-radius: 6px; font-weight: 700; color: #FCA5A5;")
        layout.addWidget(self.kb_banner)

        stats_card = QFrame()
        stats_card.setStyleSheet("QFrame { background-color: #14171D; border: 1px solid #262C38; border-radius: 8px; padding: 8px 12px; }")
        stats_vbox = QVBoxLayout(stats_card)
        stats_vbox.setContentsMargins(6, 4, 6, 4)
        stats_vbox.setSpacing(6)
        stats_grid = QGridLayout()
        stats_grid.setSpacing(6)
        self.kb_start_lbl = QLabel("Session Start: -")
        self.kb_total_lbl = QLabel("System-Wide Total Keys: 0")
        self.kb_total_lbl.setStyleSheet("color: #F87171; font-weight: bold; border: none;")
        self.kb_speed_lbl = QLabel("Activity Speed: 0.0 keys/min")
        self.kb_active_lbl = QLabel("Active Typing: 0.0s")
        self.kb_idle_lbl = QLabel("Idle Duration: 0.0s")
        self.kb_last_lbl = QLabel("Last Activity: -")
        self.kb_health_lbl = QLabel("Collector Health: STOPPED")
        self.kb_repeat_lbl = QLabel("Repeat Events: 0")
        self.kb_mod_lbl = QLabel("Modifiers: CTRL=0, ALT=0, SHIFT=0")
        for i, lbl in enumerate([self.kb_start_lbl, self.kb_total_lbl, self.kb_speed_lbl, self.kb_active_lbl, self.kb_idle_lbl, self.kb_last_lbl, self.kb_health_lbl, self.kb_repeat_lbl, self.kb_mod_lbl]):
            if lbl is not self.kb_total_lbl:
                lbl.setStyleSheet("border: none; color: #E2E8F0;")
            stats_grid.addWidget(lbl, i // 3, i % 3)
        stats_vbox.addLayout(stats_grid)

        self.kb_shortcuts_lbl = QLabel("Shortcuts: None")
        self.kb_shortcuts_lbl.setStyleSheet("border: none; color: #CBD5E1;")
        stats_vbox.addWidget(self.kb_shortcuts_lbl)

        self.kb_app_lbl = QLabel("App Activity: None")
        self.kb_app_lbl.setStyleSheet("border: none; color: #CBD5E1;")
        self.kb_app_lbl.setWordWrap(True)
        stats_vbox.addWidget(self.kb_app_lbl)
        layout.addWidget(stats_card)

        # Filters + Layout configuration bar
        flt_row = QHBoxLayout()
        flt_row.addWidget(QLabel("Scope:"))
        self.kb_scope_combo = QComboBox()
        self.kb_scope_combo.addItems(["All Time", "Current Session"])
        self.kb_scope_combo.currentIndexChanged.connect(self._apply_kb_filters)
        flt_row.addWidget(self.kb_scope_combo)

        flt_row.addWidget(QLabel("Date (IST):"))
        self.kb_date_combo = QComboBox()
        self.kb_date_combo.addItem("All Dates")
        self.kb_date_combo.currentIndexChanged.connect(self._apply_kb_filters)
        flt_row.addWidget(self.kb_date_combo)

        flt_row.addWidget(QLabel("Application:"))
        self.kb_app_combo = QComboBox()
        self.kb_app_combo.addItem("All Applications")
        self.kb_app_combo.currentIndexChanged.connect(self._apply_kb_filters)
        flt_row.addWidget(self.kb_app_combo)

        flt_row.addWidget(QLabel("Layout:"))
        self.kb_layout_combo = QComboBox()
        self.kb_layout_combo.addItems(["104-Key ANSI", "105-Key ISO"])
        self.kb_layout_combo.currentIndexChanged.connect(self._on_kb_layout_changed)
        flt_row.addWidget(self.kb_layout_combo)

        self.kb_pct_chk = QCheckBox("Show %")
        self.kb_pct_chk.toggled.connect(lambda c: self.full_keyboard.set_show_percentage(c))
        flt_row.addWidget(self.kb_pct_chk)
        flt_row.addStretch()
        layout.addLayout(flt_row)

        self.kb_group_lbl = QLabel("Groups: Function=0 | Main=0 | Nav=0 | Arrows=0 | Numpad=0 | Modifiers=0 | Distinct=0")
        self.kb_group_lbl.setStyleSheet("color: #CBD5E1; font-size: 12px;")
        layout.addWidget(self.kb_group_lbl)

        # Complete interactive 104/105-key Windows keyboard heatmap
        self.full_keyboard = FullKeyboardWidget()
        self.full_keyboard.keySelected.connect(self._on_keyboard_key_selected)
        layout.addWidget(self.full_keyboard)

        # Key click detail panel
        self.kb_detail_lbl = QLabel("Click any key on the keyboard above to inspect count, percentage, timestamps, and app/session distribution.")
        self.kb_detail_lbl.setWordWrap(True)
        self.kb_detail_lbl.setStyleSheet("padding: 8px; background-color: #161A22; border: 1px solid #262C38; border-radius: 4px; color: #E2E8F0;")
        layout.addWidget(self.kb_detail_lbl)

        self._selected_kb_key: str | None = None
        self._last_kb_analytics: FilteredKeyboardAnalytics | None = None

        self.fn_summary_lbl = QLabel("Function Layer: Fn=PRESENT — NOT DETECTABLE | F1-F12=0 | Fn+F1-F12=NOT DETECTABLE")
        self.fn_summary_lbl.setStyleSheet("color: #CBD5E1; font-size: 12px;")
        layout.addWidget(self.fn_summary_lbl)

        self.fn_layer_tbl = _make_table(["Fn Combination", "Status / Intensity", "Count", "Last Used (IST)"])
        self.fn_layer_tbl.setMaximumHeight(160)
        layout.addWidget(self.fn_layer_tbl)

        self.kb_tbl = _make_table(["App", "Window IST", "Total Keys", "KPM", "Avg Hold (ms)", "Shortcuts"])
        layout.addWidget(self.kb_tbl)
        return page

    # -------------------- PAGE 4: APPLICATION ACTIVITY --------------------
    def _build_app_activity_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        layout.addWidget(
            self._make_page_header(
                "Foreground Application Activity",
                "Verified Windows foreground window focus intervals, PIDs, and durations",
            )
        )

        self.app_tbl = _make_table(["Application", "PID", "Start UTC", "End UTC", "Duration (s)", "Confidence"])
        layout.addWidget(self.app_tbl, 1)
        return page

    # -------------------- PAGE 5: DOCUMENT RECORDER --------------------
    def _build_document_recorder_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        hdr = QHBoxLayout()
        title = QLabel("Authorized Document Text Recorder & File Activity")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        hdr.addWidget(title)
        hdr.addStretch()
        open_btn = QPushButton("Open Document...")
        open_btn.clicked.connect(self._open_editor_file)
        hdr.addWidget(open_btn)
        save_btn = QPushButton("Save & Record Snapshot")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.clicked.connect(self._save_editor_file)
        hdr.addWidget(save_btn)
        layout.addLayout(hdr)

        self.doc_file_lbl = QLabel("No document open.")
        layout.addWidget(self.doc_file_lbl)

        self.doc_editor = QTextEdit()
        self.doc_editor.setPlaceholderText("Open an authorized text/notes document to record incremental edits and snapshots...")
        self.doc_editor.textChanged.connect(self._on_editor_text_changed)
        self.doc_editor.setMaximumHeight(220)
        layout.addWidget(self.doc_editor)

        self.doc_events_tbl = _make_table(["IST", "File", "Action", "State", "Inserted / Deleted"])
        layout.addWidget(self.doc_events_tbl)
        return page

    # -------------------- PAGE 6: EXACT TEXT HISTORY --------------------
    def _build_exact_text_history_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        hdr = QHBoxLayout()
        title = QLabel("Exact Document Text History & Forensic Review")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        hdr.addWidget(title)
        hdr.addStretch()

        prev_btn = QPushButton("Prev Change")
        prev_btn.clicked.connect(lambda: self._step_eth_row(-1))
        hdr.addWidget(prev_btn)
        next_btn = QPushButton("Next Change")
        next_btn.clicked.connect(lambda: self._step_eth_row(1))
        hdr.addWidget(next_btn)
        exp_btn = QPushButton("Export History JSON")
        exp_btn.setObjectName("PrimaryBtn")
        exp_btn.clicked.connect(self._export_exact_text_history)
        hdr.addWidget(exp_btn)
        layout.addLayout(hdr)

        flt = QHBoxLayout()
        flt.addWidget(QLabel("Document:"))
        self.eth_doc_combo = QComboBox()
        self.eth_doc_combo.addItem("All Documents")
        self.eth_doc_combo.currentIndexChanged.connect(self._refresh_exact_text_history)
        flt.addWidget(self.eth_doc_combo, 2)

        flt.addWidget(QLabel("Session:"))
        self.eth_sess_combo = QComboBox()
        self.eth_sess_combo.addItem("All Sessions")
        self.eth_sess_combo.currentIndexChanged.connect(self._refresh_exact_text_history)
        flt.addWidget(self.eth_sess_combo, 1)

        flt.addWidget(QLabel("Search:"))
        self.eth_search_edit = QLineEdit()
        self.eth_search_edit.setPlaceholderText("Search recorded text...")
        self.eth_search_edit.textChanged.connect(self._refresh_exact_text_history)
        flt.addWidget(self.eth_search_edit, 1)
        layout.addLayout(flt)

        self.eth_info_lbl = QLabel("Select a document or event to inspect exact recorded text and reconstructed state.")
        self.eth_info_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        layout.addWidget(self.eth_info_lbl)

        self.eth_tbl = _make_table(["Seq", "IST Timestamp", "Action", "Editor", "State", "Preview"])
        self.eth_tbl.itemSelectionChanged.connect(self._on_eth_row_selected)
        layout.addWidget(self.eth_tbl, 2)

        viewers = QHBoxLayout()
        left_v = QVBoxLayout()
        left_v.addWidget(QLabel("Reconstructed Document Text"))
        self.eth_full_viewer = QTextEdit()
        self.eth_full_viewer.setReadOnly(True)
        left_v.addWidget(self.eth_full_viewer)
        viewers.addLayout(left_v, 1)

        right_v = QVBoxLayout()
        right_v.addWidget(QLabel("Before / After Comparison (Inserted = Green, Deleted = Red)"))
        self.eth_diff_viewer = QTextEdit()
        self.eth_diff_viewer.setReadOnly(True)
        right_v.addWidget(self.eth_diff_viewer)
        viewers.addLayout(right_v, 1)
        layout.addLayout(viewers, 2)

        self._eth_events_cache: list[dict] = []
        return page

    # -------------------- PAGE 6: FORENSIC REPORTS --------------------
    def _build_reports_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)

        # Header bar
        hdr_frame = QFrame()
        hdr_frame.setStyleSheet(
            "QFrame { background-color: #161A22; border: 1px solid #262C38; "
            "border-left: 4px solid #B91C1C; border-radius: 8px; padding: 10px 14px; }"
        )
        hdr = QHBoxLayout(hdr_frame)
        hdr.setContentsMargins(6, 4, 6, 4)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("Forensic Reports Center")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #F8FAFC; border: none;")
        subtitle = QLabel("Consolidated Evidence Dossiers — Synchronized PDF, Markdown & Plaintext with SHA-256 Integrity")
        subtitle.setStyleSheet("font-size: 12px; color: #94A3B8; border: none;")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        hdr.addLayout(title_box)
        hdr.addStretch()

        gen_btn = QPushButton("Generate Consolidated Report")
        gen_btn.setObjectName("CrimsonBtn")
        gen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        gen_btn.clicked.connect(self._generate_report_now)
        hdr.addWidget(gen_btn)

        open_dir_btn = QPushButton("Open Reports Folder")
        open_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_dir_btn.clicked.connect(self._open_reports_folder)
        hdr.addWidget(open_dir_btn)
        layout.addWidget(hdr_frame)

        # Executive KPI Strip
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(10)

        def _make_kpi_card(caption: str, initial: str, accent: str) -> tuple[QFrame, QLabel]:
            card = QFrame()
            card.setStyleSheet(
                f"QFrame {{ background-color: #14171D; border: 1px solid #262C38; "
                f"border-top: 2px solid {accent}; border-radius: 8px; padding: 8px 12px; }}"
            )
            vb = QVBoxLayout(card)
            vb.setContentsMargins(4, 2, 4, 2)
            vb.setSpacing(3)
            cap = QLabel(caption)
            cap.setStyleSheet("font-size: 11px; color: #94A3B8; font-weight: 600; border: none;")
            val = QLabel(initial)
            val.setStyleSheet("font-size: 15px; color: #F8FAFC; font-weight: 700; border: none;")
            vb.addWidget(cap)
            vb.addWidget(val)
            return card, val

        c1, self.rep_kpi_version = _make_kpi_card("LATEST DOSSIER", "None", "#B91C1C")
        c2, self.rep_kpi_total = _make_kpi_card("TOTAL GENERATED", "0 Reports", "#3B82F6")
        c3, self.rep_kpi_health = _make_kpi_card("INTEGRITY & HEALTH", "IDLE", "#10B981")
        c4, self.rep_kpi_time = _make_kpi_card("LAST GENERATED (IST)", "-", "#F59E0B")
        kpi_grid.addWidget(c1, 0, 0)
        kpi_grid.addWidget(c2, 0, 1)
        kpi_grid.addWidget(c3, 0, 2)
        kpi_grid.addWidget(c4, 0, 3)
        layout.addLayout(kpi_grid)

        self.rep_status_lbl = QLabel("Status: Ready. Click 'Generate Consolidated Report' to compile a fresh dossier.")
        self.rep_status_lbl.setStyleSheet(
            "background-color: #14171D; border: 1px solid #232834; border-radius: 6px; "
            "padding: 7px 12px; color: #CBD5E1; font-size: 12px;"
        )
        layout.addWidget(self.rep_status_lbl)

        # Split Workspace: Archive Table (left) + Live Inspector/Preview (right)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(6)

        left_card = QFrame()
        left_card.setStyleSheet("QFrame { background-color: #14171D; border: 1px solid #262C38; border-radius: 8px; }")
        left_lay = QVBoxLayout(left_card)
        left_lay.setContentsMargins(10, 10, 10, 10)
        left_lay.setSpacing(8)

        left_hdr = QHBoxLayout()
        left_title = QLabel("Generated Report Archive")
        left_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #F1F5F9; border: none;")
        left_hdr.addWidget(left_title)
        left_hdr.addStretch()

        self.rep_open_pdf_btn = QPushButton("Open PDF")
        self.rep_open_md_btn = QPushButton("Open MD")
        self.rep_open_txt_btn = QPushButton("Open TXT")
        self.rep_copy_sha_btn = QPushButton("Copy SHA-256")
        for btn in (self.rep_open_pdf_btn, self.rep_open_md_btn, self.rep_open_txt_btn, self.rep_copy_sha_btn):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setEnabled(False)
            btn.setStyleSheet("padding: 4px 10px; font-size: 12px;")
            left_hdr.addWidget(btn)

        self.rep_open_pdf_btn.clicked.connect(lambda: self._open_selected_report_file("pdf"))
        self.rep_open_md_btn.clicked.connect(lambda: self._open_selected_report_file("md"))
        self.rep_open_txt_btn.clicked.connect(lambda: self._open_selected_report_file("txt"))
        self.rep_copy_sha_btn.clicked.connect(self._copy_selected_report_sha)
        left_lay.addLayout(left_hdr)

        self.rep_tbl = _make_table(["Report ID", "Generated IST", "Version", "Pages", "PDF Path", "SHA-256"])
        self.rep_tbl.itemSelectionChanged.connect(self._on_report_selected)
        left_lay.addWidget(self.rep_tbl)
        splitter.addWidget(left_card)

        right_card = QFrame()
        right_card.setStyleSheet("QFrame { background-color: #14171D; border: 1px solid #262C38; border-radius: 8px; }")
        right_lay = QVBoxLayout(right_card)
        right_lay.setContentsMargins(10, 10, 10, 10)
        right_lay.setSpacing(8)

        right_hdr = QHBoxLayout()
        self.rep_preview_title = QLabel("Report Inspector")
        self.rep_preview_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #F1F5F9; border: none;")
        right_hdr.addWidget(self.rep_preview_title)
        self.rep_preview_badge = QLabel("NO SELECTION")
        self.rep_preview_badge.setStyleSheet(
            "background-color: #1E293B; color: #94A3B8; border: 1px solid #334155; "
            "border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: 700;"
        )
        right_hdr.addWidget(self.rep_preview_badge)
        right_hdr.addStretch()

        self._rep_preview_mode = "md"
        self.rep_tab_md = QPushButton("Markdown")
        self.rep_tab_txt = QPushButton("Plaintext")
        self.rep_tab_meta = QPushButton("Integrity")
        for mode_key, btn in (("md", self.rep_tab_md), ("txt", self.rep_tab_txt), ("meta", self.rep_tab_meta)):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _chk=False, m=mode_key: self._set_report_preview_mode(m))
            right_hdr.addWidget(btn)
        right_lay.addLayout(right_hdr)

        self.rep_preview_view = QTextEdit()
        self.rep_preview_view.setReadOnly(True)
        self.rep_preview_view.setStyleSheet(
            "QTextEdit { background-color: #0B0D11; color: #E2E8F0; border: 1px solid #232834; "
            "border-radius: 6px; padding: 10px; font-family: 'Consolas', 'Courier New', monospace; font-size: 12px; }"
        )
        self.rep_preview_view.setPlainText("Select a generated report from the archive to inspect its contents and SHA-256 verification details.")
        right_lay.addWidget(self.rep_preview_view)
        splitter.addWidget(right_card)

        splitter.setSizes([560, 620])
        layout.addWidget(splitter, 1)

        self._rep_rows_cache: list[dict] = []
        self._update_report_tab_styles()
        return page

    # -------------------- PAGE 7: SETTINGS --------------------
    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        layout.addWidget(
            self._make_page_header(
                "Settings — GDFO Global Digital Forensics & Observation",
                "Configure watched folders, idle detection, Windows startup, and consent preferences",
            )
        )

        self.set_db_lbl = QLabel(f"Database: {self.db.db_path}")
        self.set_db_lbl.setStyleSheet(
            "background-color: #14171D; border: 1px solid #262C38; border-radius: 6px; "
            "padding: 7px 12px; color: #94A3B8; font-family: 'Consolas', monospace; font-size: 12px;"
        )
        layout.addWidget(self.set_db_lbl)

        roots_row = QHBoxLayout()
        roots_row.addWidget(QLabel("Watched Folders (comma-separated):"))
        self.set_roots_edit = QLineEdit(", ".join(self.config.watched_roots))
        roots_row.addWidget(self.set_roots_edit)
        add_root_btn = QPushButton("Browse...")
        add_root_btn.clicked.connect(self._browse_watch_root)
        roots_row.addWidget(add_root_btn)
        layout.addLayout(roots_row)

        idle_row = QHBoxLayout()
        idle_row.addWidget(QLabel("Idle Threshold (seconds):"))
        self.set_idle_spin = QSpinBox()
        self.set_idle_spin.setRange(30, 3600)
        self.set_idle_spin.setValue(self.config.idle_threshold_seconds)
        idle_row.addWidget(self.set_idle_spin)
        idle_row.addStretch()
        layout.addLayout(idle_row)

        self.set_startup_chk = QCheckBox("Run GDFO on Windows Startup")
        self.set_startup_chk.setChecked(WindowsStartupManager().is_startup_enabled())
        layout.addWidget(self.set_startup_chk)

        self.set_auto_start_mon_chk = QCheckBox(
            "Auto-start System-Wide Keyboard Count Monitoring on Launch (requires Keyboard Consent; counts only)"
        )
        self.set_auto_start_mon_chk.setChecked(self.config.auto_start_monitoring_on_launch)
        layout.addWidget(self.set_auto_start_mon_chk)

        self.set_content_consent_chk = QCheckBox(
            "Allow Document Content Tracking (Watched Folders & Selected Apps Only)"
        )
        self.set_content_consent_chk.setChecked(self.config.content_tracking_consent_granted)
        layout.addWidget(self.set_content_consent_chk)

        apps_hdr = QLabel("Selected Apps for Content Tracking (all running & observed apps shown):")
        apps_hdr.setStyleSheet("font-weight: bold; margin-top: 6px;")
        layout.addWidget(apps_hdr)

        filter_row = QHBoxLayout()
        self.set_app_filter_edit = QLineEdit()
        self.set_app_filter_edit.setPlaceholderText("Filter apps (e.g., notepad, code, brave)...")
        self.set_app_filter_edit.textChanged.connect(self._filter_apps_list)
        filter_row.addWidget(self.set_app_filter_edit)
        refresh_apps_btn = QPushButton("Refresh Running Apps")
        refresh_apps_btn.clicked.connect(self._populate_apps_list)
        filter_row.addWidget(refresh_apps_btn)
        layout.addLayout(filter_row)

        self.set_apps_list = QListWidget()
        self.set_apps_list.setMaximumHeight(180)
        self._populate_apps_list()
        layout.addWidget(self.set_apps_list)

        add_app_row = QHBoxLayout()
        self.set_custom_app_edit = QLineEdit()
        self.set_custom_app_edit.setPlaceholderText("Add custom app executable (e.g., sublime_text.exe)")
        add_app_row.addWidget(self.set_custom_app_edit)
        add_app_btn = QPushButton("Add App")
        add_app_btn.clicked.connect(self._add_content_tracking_app)
        add_app_row.addWidget(add_app_btn)
        layout.addLayout(add_app_row)

        note_lbl = QLabel(
            "Privacy: Exact content is captured only from saved files in Watched Folders or "
            "authorized editor streams when edited by Selected Apps. Passwords and .env/secret files are excluded."
        )
        note_lbl.setWordWrap(True)
        note_lbl.setStyleSheet("color: #9CA3AF;")
        layout.addWidget(note_lbl)

        btn_row = QHBoxLayout()
        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.clicked.connect(self._save_settings)
        btn_row.addWidget(save_btn)

        bak_btn = QPushButton("Backup Database...")
        bak_btn.clicked.connect(self._backup_db)
        btn_row.addWidget(bak_btn)

        res_btn = QPushButton("Restore Database...")
        res_btn.clicked.connect(self._restore_db)
        btn_row.addWidget(res_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)
        layout.addStretch()
        return page

    def _get_keypen_log_path(self) -> Path:
        """Return the active keypen log.txt path for dev or frozen execution."""
        if is_frozen():
            return get_persistent_data_dir() / "log.txt"
        return Path(__file__).resolve().parents[1] / "log.txt"

    @staticmethod
    def _validate_log_path(p: Path) -> Path:
        p = p.resolve()
        if p.is_dir():
            raise ValueError("Log path is a directory")
        allowed_roots = [
            Path.home() / "AppData" / "Local" / "GDFO",
            Path(__file__).resolve().parents[1],
        ]
        if not any(p == r or r in p.parents for r in allowed_roots):
            raise ValueError(f"Log path outside allowed directories: {p}")
        return p

    def _start_keypen_script(self) -> None:
        """Launch keypen tracking (in-process when frozen, subprocess in dev)."""
        if is_frozen():
            if self._keypen_listener is not None and getattr(self._keypen_listener, "running", False):
                return
            from gdfo.keypen import start_keypen_listener

            self._keypen_listener = start_keypen_listener(self._get_keypen_log_path())
            return

        if self._keypen_proc is not None and self._keypen_proc.poll() is None:
            return
        script_path = Path(__file__).resolve().parents[1] / "keypen.py"
        if script_path.exists():
            self._keypen_proc = subprocess.Popen(
                [sys.executable, str(script_path)],
                cwd=str(script_path.parent),
            )

    def _stop_keypen_script(self) -> None:
        """Stop the background keypen listener or subprocess if it is running."""
        if self._keypen_listener is not None:
            stop_fn = getattr(self._keypen_listener, "stop", None)
            if callable(stop_fn):
                stop_fn()
            self._keypen_listener = None
        if self._keypen_proc is not None and self._keypen_proc.poll() is None:
            self._keypen_proc.terminate()
        self._keypen_proc = None

    # -------------------- ACTIONS --------------------
    def _start_monitoring(self) -> None:
        self.config.keyboard_consent_granted = self.consent_chk.isChecked()
        self.security.set_keyboard_consent(self.consent_chk.isChecked())
        self.config.content_tracking_consent_granted = False
        self.monitor.start_monitoring("GLOBAL")
        try:
            self._start_keypen_script()
        except Exception as e:
            print(f"[keypen] startup failed: {e}", file=sys.stderr)
        except Exception:
            pass
        self.tray_icon.setToolTip("GDFO — Monitoring Active")
        self.refresh_all_views()

    def _stop_monitoring(self) -> None:
        self.monitor.stop_monitoring()
        self._stop_keypen_script()
        self.tray_icon.setToolTip("GDFO — Idle")
        self.refresh_all_views()

    def _clear_history(self) -> None:
        reply = QMessageBox.question(
            self,
            "Clear History",
            "Clear all recorded sessions, keyboard stats, application intervals, and events?",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.db.clear_history()
            for candidate in {
                self._get_keypen_log_path(),
                Path(self.config.external_keylogger_log_path)
                if self.config.external_keylogger_log_path
                else None,
            }:
                if candidate is not None and candidate.exists() and candidate.is_file():
                    try:
                        candidate.write_text("", encoding="utf-8")
                    except OSError:
                        pass
            self.refresh_all_views()

    def _flush_kb_now(self) -> None:
        ctx = self.monitor.session_manager.current_session
        self.monitor.keyboard.flush(project_id="GLOBAL", session_id=ctx.session_id if ctx else None)
        self.refresh_all_views()

    def _recover_sessions(self) -> None:
        rec = self.monitor.session_manager.recover_interrupted_sessions()
        QMessageBox.information(self, "Session Recovery", f"Recovered {len(rec)} interrupted session(s).")
        self.refresh_all_views()

    def _export_sessions_json(self) -> None:
        dest, _ = QFileDialog.getSaveFileName(self, "Export Sessions JSON", "sessions_export.json", "JSON (*.json)")
        if not dest:
            return
        rows = self.db.fetch_all("SELECT * FROM sessions ORDER BY start_utc DESC")
        Path(dest).write_text(json.dumps(rows, indent=2), encoding="utf-8")
        QMessageBox.information(self, "Export Complete", f"Exported {len(rows)} session(s) to {dest}")

    def _open_editor_file(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(self, "Open Authorized Document", "", "Text & Code (*.txt *.md *.py *.json *.log);;All Files (*)")
        if not path_str:
            return
        p = Path(path_str)
        content = p.read_text(encoding="utf-8", errors="replace")
        self._editor_loading = True
        self._editor_file_path = p
        self._editor_last_text = content
        self.doc_file_lbl.setText(f"Editing: {p}")
        self.doc_editor.setPlainText(content)
        self._editor_loading = False

    def _on_editor_text_changed(self) -> None:
        if self._editor_loading or self._editor_file_path is None:
            return
        new_text = self.doc_editor.toPlainText()
        if new_text == self._editor_last_text:
            return
        ctx = self.monitor.session_manager.current_session
        cur = self.doc_editor.textCursor()
        try:
            self.text_recorder.record_document_diff(
                project_id="GLOBAL",
                file_path=self._editor_file_path,
                before_text=self._editor_last_text,
                after_text=new_text,
                session_id=ctx.session_id if ctx else None,
                is_unsaved=True,
                cursor_pos=cur.position(),
                selection_start=cur.selectionStart(),
                selection_end=cur.selectionEnd(),
            )
            self._editor_last_text = new_text
        except Exception:
            pass

    def _save_editor_file(self) -> None:
        if self._editor_file_path is None:
            QMessageBox.warning(self, "No Document", "Open a document first.")
            return
        content = self.doc_editor.toPlainText()
        self._editor_file_path.write_text(content, encoding="utf-8")
        ctx = self.monitor.session_manager.current_session
        cur = self.doc_editor.textCursor()
        try:
            self.text_recorder.record_document_diff(
                project_id="GLOBAL",
                file_path=self._editor_file_path,
                before_text=self._editor_last_text,
                after_text=content,
                session_id=ctx.session_id if ctx else None,
                is_unsaved=False,
                cursor_pos=cur.position(),
                selection_start=cur.selectionStart(),
                selection_end=cur.selectionEnd(),
                action_override="DOCUMENT_SAVED",
            )
        except Exception:
            pass
        self.doc_recorder.record_document_save(
            project_id="GLOBAL",
            file_path=self._editor_file_path,
            session_id=ctx.session_id if ctx else None,
        )
        self.refresh_all_views()

    def _step_eth_row(self, delta: int) -> None:
        cnt = self.eth_tbl.rowCount()
        if cnt == 0:
            return
        cur = self.eth_tbl.currentRow()
        nxt = max(0, min(cnt - 1, (0 if cur < 0 else cur + delta)))
        self.eth_tbl.selectRow(nxt)

    def _export_exact_text_history(self) -> None:
        doc_val = self.eth_doc_combo.currentText()
        if doc_val == "All Documents":
            QMessageBox.warning(self, "Select Document", "Select a specific document to export.")
            return
        dest, _ = QFileDialog.getSaveFileName(self, "Export Document Text History", "document_history.json", "JSON (*.json)")
        if dest:
            self.text_recorder.export_document_history(doc_val, dest)
            QMessageBox.information(self, "Export Complete", f"Exported exact document history to {dest}")

    def _refresh_exact_text_history(self) -> None:
        doc_val = None if self.eth_doc_combo.currentText() == "All Documents" else self.eth_doc_combo.currentText()
        sess_val = None if self.eth_sess_combo.currentText() == "All Sessions" else self.eth_sess_combo.currentText()
        q = self.eth_search_edit.text().strip() or None
        rows = self.text_recorder.get_document_events(file_path=doc_val, session_id=sess_val, search_query=q)
        self._eth_events_cache = rows
        _populate_table(
            self.eth_tbl,
            [
                [
                    str(r.get("sequence_no") or 0),
                    r["ist_timestamp"],
                    r["action"],
                    r["editor_name"],
                    "UNSAVED" if r["is_unsaved"] else "SAVED",
                    (r["inserted_text"] or r["deleted_text"] or "").replace("\n", " ")[:70],
                ]
                for r in rows
            ],
        )
        if doc_val:
            txt, complete, note = self.text_recorder.reconstruct_document_state(doc_val)
            self.eth_full_viewer.setPlainText(txt)
            self.eth_info_lbl.setText(f"Document: {doc_val} | Events: {len(rows)} | {note}")
        elif rows:
            self.eth_info_lbl.setText(f"Showing {len(rows)} authorized document text event(s).")
        else:
            self.eth_full_viewer.setPlainText("")
            self.eth_diff_viewer.setHtml("")
            self.eth_info_lbl.setText("No authorized document text events recorded.")

    def _on_eth_row_selected(self) -> None:
        row_idx = self.eth_tbl.currentRow()
        if row_idx < 0 or row_idx >= len(self._eth_events_cache):
            return
        ev = self._eth_events_cache[row_idx]
        fp = str(ev["file_path"])
        seq = int(ev.get("sequence_no") or 0)
        txt, _complete, note = self.text_recorder.reconstruct_document_state(fp, up_to_sequence=seq if seq > 0 else None)
        self.eth_full_viewer.setPlainText(txt)
        self.eth_info_lbl.setText(
            f"File: {fp} | Seq: {seq} | Time: {ev['ist_timestamp']} | Editor: {ev['editor_name']} | "
            f"Cursor: {ev.get('cursor_pos', 0)} | {note}"
        )
        esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
        ins_html = f"<span style='background-color:#052E16; color:#86EFAC;'>{esc(ev.get('inserted_text') or '')}</span>" if ev.get("inserted_text") else ""
        del_html = f"<span style='background-color:#450A0A; color:#FCA5A5; text-decoration:line-through;'>{esc(ev.get('deleted_text') or '')}</span>" if ev.get("deleted_text") else ""
        html = (
            f"<div><b>Action:</b> {esc(ev['action'])} ({esc(ev['ist_timestamp'])})</div>"
            f"<div style='margin-top:6px;'><b>Changes:</b> {del_html} {ins_html}</div>"
            f"<hr><div><b>Before:</b><pre>{esc(ev.get('before_text') or '')}</pre></div>"
            f"<div><b>After:</b><pre>{esc(ev.get('after_text') or '')}</pre></div>"
        )
        self.eth_diff_viewer.setHtml(html)

    def _get_reports_dir(self) -> Path:
        if is_frozen():
            return get_persistent_data_dir() / "data" / "reports"
        return Path("data/reports").resolve()

    def _generate_report_now(self) -> None:
        ctx = self.monitor.session_manager.current_session
        if ctx is not None:
            self.monitor._flush_active_app()
            self.monitor.keyboard.flush(project_id=ctx.project_id, session_id=ctx.session_id)
        else:
            self.monitor.keyboard.flush(project_id="GLOBAL", session_id=None)

        out_dir = self._get_reports_dir()
        default_log = self._get_keypen_log_path()
        if not self.config.external_keylogger_log_path:
            self.config.external_keylogger_log_path = str(default_log)
        else:
            self.config.external_keylogger_log_path = str(
                self._validate_log_path(Path(self.config.external_keylogger_log_path))
            )
        ext_log_path: str | Path | None = self.config.external_keylogger_log_path
        res = self.pdf_generator.generate_report(
            output_dir=out_dir,
            watched_roots=self.config.watched_roots,
            excluded_apps=self.config.excluded_apps,
            external_log_path=ext_log_path,
        )
        self.rep_status_lbl.setText(
            f"Status: {res.overall_health} | Version: v{res.report_version} | Pages: {res.page_count} | "
            f"SHA-256: {res.pdf_sha256[:16]}... | Files: PDF + MD + TXT | Folder: {res.pdf_path.parent}"
        )
        self.rep_kpi_health.setText(f"{res.overall_health} • SHA-256 Verified")
        self.refresh_all_views()
        if self.rep_tbl.rowCount() > 0:
            self.rep_tbl.selectRow(0)
            self._on_report_selected()

    def _update_report_tab_styles(self) -> None:
        mapping = {"md": self.rep_tab_md, "txt": self.rep_tab_txt, "meta": self.rep_tab_meta}
        for key, btn in mapping.items():
            if key == self._rep_preview_mode:
                btn.setStyleSheet(
                    "background-color: #991B1B; border: 1px solid #B91C1C; color: #FFFFFF; "
                    "padding: 4px 10px; font-size: 12px; font-weight: 600;"
                )
            else:
                btn.setStyleSheet(
                    "background-color: #1E2430; border: 1px solid #333B4D; color: #CBD5E1; "
                    "padding: 4px 10px; font-size: 12px;"
                )

    def _set_report_preview_mode(self, mode: str) -> None:
        self._rep_preview_mode = mode
        self._update_report_tab_styles()
        self._on_report_selected()

    def _selected_report_record(self) -> dict | None:
        row = self.rep_tbl.currentRow()
        if 0 <= row < len(self._rep_rows_cache):
            return self._rep_rows_cache[row]
        return None

    def _on_report_selected(self) -> None:
        rec = self._selected_report_record()
        has_sel = rec is not None
        for btn in (self.rep_open_pdf_btn, self.rep_open_md_btn, self.rep_open_txt_btn, self.rep_copy_sha_btn):
            btn.setEnabled(has_sel)
        if not rec:
            self.rep_preview_title.setText("Report Inspector")
            self.rep_preview_badge.setText("NO SELECTION")
            return

        rid = str(rec.get("report_id") or "")
        ver = rec.get("report_version", 1)
        self.rep_preview_title.setText(f"Inspector — {rid}")
        self.rep_preview_badge.setText(f"v{ver} • {rec.get('page_count', 0)} PAGES")
        self.rep_preview_badge.setStyleSheet(
            "background-color: #450A0A; color: #FCA5A5; border: 1px solid #991B1B; "
            "border-radius: 4px; padding: 2px 8px; font-size: 11px; font-weight: 700;"
        )

        pdf_p = Path(str(rec.get("pdf_path") or ""))
        md_p = Path(str(rec.get("markdown_path") or "")) if rec.get("markdown_path") else pdf_p.with_suffix(".md")
        txt_p = pdf_p.with_suffix(".txt")

        if self._rep_preview_mode == "md":
            if md_p.exists():
                self.rep_preview_view.setPlainText(md_p.read_text(encoding="utf-8", errors="replace"))
            else:
                self.rep_preview_view.setPlainText(f"Markdown file not found at:\n{md_p}")
        elif self._rep_preview_mode == "txt":
            if txt_p.exists():
                self.rep_preview_view.setPlainText(txt_p.read_text(encoding="utf-8", errors="replace"))
            else:
                self.rep_preview_view.setPlainText(f"Plaintext file not found at:\n{txt_p}")
        else:
            pdf_size = f"{pdf_p.stat().st_size:,} bytes" if pdf_p.exists() else "Missing"
            md_size = f"{md_p.stat().st_size:,} bytes" if md_p.exists() else "Missing"
            txt_size = f"{txt_p.stat().st_size:,} bytes" if txt_p.exists() else "Missing"
            meta_lines = [
                "FORENSIC DOSSIER INTEGRITY & METADATA",
                "=" * 48,
                f"Report ID      : {rid}",
                f"Version        : v{ver}",
                f"Generated UTC  : {rec.get('generated_at_utc', '-')}",
                f"Generated IST  : {rec.get('generated_at_ist', '-')}",
                f"Page Count     : {rec.get('page_count', 0)}",
                f"Section Count  : {rec.get('section_count', 11)}",
                f"PDF SHA-256    : {rec.get('pdf_sha256', '-')}",
                "",
                "OUTPUT ARTIFACTS",
                "-" * 48,
                f"PDF ({pdf_size}) : {pdf_p}",
                f"MD  ({md_size}) : {md_p}",
                f"TXT ({txt_size}) : {txt_p}",
            ]
            self.rep_preview_view.setPlainText("\n".join(meta_lines))

    def _open_selected_report_file(self, kind: str) -> None:
        rec = self._selected_report_record()
        if not rec:
            return
        pdf_p = Path(str(rec.get("pdf_path") or ""))
        if kind == "pdf":
            target = pdf_p
        elif kind == "md":
            target = Path(str(rec.get("markdown_path") or "")) if rec.get("markdown_path") else pdf_p.with_suffix(".md")
        else:
            target = pdf_p.with_suffix(".txt")
        if target.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.resolve())))
        else:
            QMessageBox.warning(self, "File Not Found", f"Report artifact does not exist:\n{target}")

    def _copy_selected_report_sha(self) -> None:
        rec = self._selected_report_record()
        if not rec:
            return
        sha = str(rec.get("pdf_sha256") or "")
        cb = QApplication.clipboard()
        if cb is not None and sha:
            cb.setText(sha)
            self.rep_status_lbl.setText(f"Copied full SHA-256 to clipboard: {sha}")

    def _open_reports_folder(self) -> None:
        rec = self._selected_report_record()
        report_path = rec.get("pdf_path") if rec else None
        out_dir = Path(str(report_path)).parent if report_path else self._get_reports_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_dir)))

    def _browse_watch_root(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Folder to Watch")
        if folder:
            existing = [r.strip() for r in self.set_roots_edit.text().split(",") if r.strip()]
            if folder not in existing:
                existing.append(folder)
            self.set_roots_edit.setText(", ".join(existing))

    def _discover_available_apps(self) -> list[str]:
        """Collect selected, default, previously observed, and currently running Windows apps."""
        candidates: list[str] = list(self.config.content_tracking_apps) + [
            "Code.exe",
            "Cursor.exe",
            "Antigravity.exe",
            "Notepad.exe",
            "notepad++.exe",
            "devenv.exe",
            "WINWORD.EXE",
            "obsidian.exe",
        ]
        try:
            obs_rows = self.db.fetch_all(
                "SELECT DISTINCT app_name FROM application_usage WHERE app_name IS NOT NULL AND app_name != ''"
            )
            candidates.extend(str(r["app_name"]) for r in obs_rows)
        except Exception:
            pass
        try:
            for proc in psutil.process_iter(["name"]):
                pname = proc.info.get("name")
                if pname:
                    candidates.append(str(pname))
        except Exception:
            pass

        excluded = {a.strip().lower() for a in (list(self.security.excluded_apps) + list(self.config.excluded_apps))}
        seen: dict[str, str] = {}
        for raw in candidates:
            name = raw.strip()
            low = name.lower()
            if not name or low in excluded or low in seen:
                continue
            seen[low] = name
        selected_low = {a.strip().lower() for a in self.config.content_tracking_apps}
        return sorted(seen.values(), key=lambda x: (0 if x.lower() in selected_low else 1, x.lower()))

    def _populate_apps_list(self) -> None:
        checked_low = {a.strip().lower() for a in self.config.content_tracking_apps}
        for i in range(self.set_apps_list.count()):
            it = self.set_apps_list.item(i)
            if it and it.checkState() == Qt.CheckState.Checked:
                checked_low.add(it.text().strip().lower())
        self.set_apps_list.clear()
        for app in self._discover_available_apps():
            item = QListWidgetItem(app)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if app.lower() in checked_low else Qt.CheckState.Unchecked
            )
            self.set_apps_list.addItem(item)
        if hasattr(self, "set_app_filter_edit"):
            self._filter_apps_list(self.set_app_filter_edit.text())

    def _filter_apps_list(self, query: str) -> None:
        q = query.strip().lower()
        for i in range(self.set_apps_list.count()):
            item = self.set_apps_list.item(i)
            if item is not None:
                item.setHidden(bool(q) and q not in item.text().lower())

    def _add_content_tracking_app(self) -> None:
        name = self.set_custom_app_edit.text().strip()
        if not name:
            return
        for i in range(self.set_apps_list.count()):
            existing = self.set_apps_list.item(i)
            if existing and existing.text().strip().lower() == name.lower():
                existing.setCheckState(Qt.CheckState.Checked)
                self.set_custom_app_edit.clear()
                return
        item = QListWidgetItem(name)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked)
        self.set_apps_list.addItem(item)
        self.set_custom_app_edit.clear()

    def _save_settings(self) -> None:
        roots = [r.strip() for r in self.set_roots_edit.text().split(",") if r.strip()]
        self.config.watched_roots = roots
        self.config.idle_threshold_seconds = self.set_idle_spin.value()
        self.config.keyboard_consent_granted = self.consent_chk.isChecked()
        self.config.auto_start_monitoring_on_launch = self.set_auto_start_mon_chk.isChecked()
        selected_apps: list[str] = []
        for i in range(self.set_apps_list.count()):
            item = self.set_apps_list.item(i)
            if item and item.checkState() == Qt.CheckState.Checked:
                selected_apps.append(item.text().strip())
        self.config.content_tracking_apps = selected_apps
        self.config.content_tracking_consent_granted = False
        resolved_roots = [Path(r).resolve() for r in roots]
        self.text_recorder.authorized_roots = resolved_roots
        self.monitor.text_recorder.authorized_roots = resolved_roots
        WindowsStartupManager().set_startup_enabled(self.set_startup_chk.isChecked())
        self.config.save(AppConfig.resolve_user_config_path())
        QMessageBox.information(self, "Settings Saved", "Configuration saved successfully.")

    def _backup_db(self) -> None:
        dest, _ = QFileDialog.getSaveFileName(self, "Backup SQLite Database", "gdfo_backup.db", "SQLite DB (*.db)")
        if dest:
            self.db.backup_to(dest)
            QMessageBox.information(self, "Backup Complete", f"Database backed up to {dest}")

    def _restore_db(self) -> None:
        src, _ = QFileDialog.getOpenFileName(self, "Restore SQLite Database", "", "SQLite DB (*.db)")
        if src:
            self.db.restore_from(src)
            self.refresh_all_views()
            QMessageBox.information(self, "Restore Complete", f"Database restored from {src}")

    # -------------------- LIVE REFRESH --------------------
    def _refresh_live_views(self) -> None:
        ctx = self.monitor.session_manager.current_session
        state = ctx.state.value if ctx else "IDLE"
        if state == "ACTIVE" and self.monitor.keyboard.is_running and not self.monitor.keyboard.is_paused:
            status_txt = "MONITORING: ACTIVE (FULL KEYBOARD)"
            status_css = "padding: 4px 10px; border-radius: 4px; background-color: #102A1D; color: #86EFAC; font-weight: bold;"
            tray_tip = "GDFO — MONITORING ACTIVE (Full Keyboard Metadata)"
        elif state == "PAUSED":
            status_txt = "MONITORING: PAUSED"
            status_css = "padding: 4px 10px; border-radius: 4px; background-color: #2A2410; color: #FDE047; font-weight: bold;"
            tray_tip = "GDFO — MONITORING PAUSED"
        else:
            status_txt = f"MONITORING: {state}"
            status_css = "padding: 4px 10px; border-radius: 4px; background-color: #1E242E; color: #F87171; font-weight: bold;"
            tray_tip = f"GDFO — {state}"
        if self.session_status_lbl.text() != status_txt:
            self.session_status_lbl.setText(status_txt)
            self.session_status_lbl.setStyleSheet(status_css)
            self.tray_icon.setToolTip(tray_tip)
        self.start_btn.setEnabled(ctx is None)
        self.stop_btn.setEnabled(ctx is not None)

        metrics = self.monitor.keyboard.get_live_metrics()
        heatmap = self.monitor.keyboard.get_live_heatmap_snapshot()
        if self.monitor.keyboard.is_running and not self.monitor.keyboard.is_paused:
            banner_txt = "SYSTEM-WIDE KEYBOARD TRACKING ACTIVE"
            banner_css = "padding: 8px; background-color: #102A1D; border: 1px solid #16A34A; border-radius: 4px; font-weight: bold; color: #86EFAC;"
        elif self.monitor.keyboard.is_paused:
            banner_txt = "SYSTEM-WIDE KEYBOARD TRACKING PAUSED"
            banner_css = "padding: 8px; background-color: #2A2410; border: 1px solid #CA8A04; border-radius: 4px; font-weight: bold; color: #FDE047;"
        else:
            banner_txt = "SYSTEM-WIDE KEYBOARD TRACKING STOPPED"
            banner_css = "padding: 8px; background-color: #2A1215; border: 1px solid #B91C1C; border-radius: 4px; font-weight: bold; color: #FCA5A5;"
        if self.kb_banner.text() != banner_txt:
            self.kb_banner.setText(banner_txt)
            self.kb_banner.setStyleSheet(banner_css)

        start_ist = getattr(ctx, "start_ist", "") if ctx else ""
        self.kb_start_lbl.setText(f"Session Start: {start_ist or '-'}")
        idle_sec = self.os_adapter.get_idle_seconds() or 0.0
        self.kb_idle_lbl.setText(f"Idle Duration: {idle_sec:.1f}s")
        self.kb_total_lbl.setText(f"System-Wide Total Keys: {metrics.get('total_keys', 0)}")
        self.kb_speed_lbl.setText(f"Activity Speed: {float(metrics.get('keys_per_minute', 0.0)):.1f} keys/min")
        self.kb_active_lbl.setText(f"Active Typing: {float(metrics.get('active_typing_seconds', 0.0)):.1f}s")
        self.kb_health_lbl.setText(f"Collector Health: {metrics.get('collector_health', 'STOPPED')}")
        self.kb_repeat_lbl.setText(f"Repeat Events: {metrics.get('repeat_events', 0)}")
        self.kb_last_lbl.setText(f"Last Activity: {metrics.get('last_activity_ist') or '-'}")
        mods: dict[str, int] = dict(metrics.get("modifier_counts") or {})  # type: ignore[arg-type]
        self.kb_mod_lbl.setText(f"Modifiers: CTRL={mods.get('CTRL', 0)}, ALT={mods.get('ALT', 0)}, SHIFT={mods.get('SHIFT', 0)}")
        shortcuts: dict[str, int] = dict(metrics.get("shortcut_counts") or {})  # type: ignore[arg-type]
        sc_txt = ", ".join(f"{k}:{v}" for k, v in sorted(shortcuts.items())) or "None"
        self.kb_shortcuts_lbl.setText(f"Shortcuts: {sc_txt}")

        for k, card in self._kb_heatmap_cards.items():
            cnt = heatmap.get(k, 0)
            card.setText(f"{k}\n{cnt}")

        tab_idx = self.stack.currentIndex()
        try:
            if tab_idx == 3:
                self._apply_kb_filters()
            elif tab_idx == 0:
                _, unflushed_keys = self.monitor.keyboard.get_unflushed_heatmap_snapshot()
                sess_cnt_row = self.db.fetch_one("SELECT COUNT(*) AS c FROM sessions")
                key_row = self.db.fetch_one("SELECT COALESCE(SUM(total_keys), 0) AS s FROM keyboard_stats")
                app_cnt_row = self.db.fetch_one("SELECT COUNT(*) AS c FROM application_usage")
                file_cnt_row = self.db.fetch_one("SELECT COUNT(*) AS c FROM file_changes")
                events = self.db.fetch_all("SELECT * FROM events ORDER BY utc_timestamp DESC LIMIT 30")
                self.ov_sessions.setText(f"Sessions: {int(sess_cnt_row['c']) if sess_cnt_row else 0}")
                self.ov_keys.setText(f"Total Key Presses: {(int(key_row['s']) if key_row else 0) + unflushed_keys}")
                self.ov_apps.setText(f"App Intervals: {int(app_cnt_row['c']) if app_cnt_row else 0}")
                self.ov_files.setText(f"File Events: {int(file_cnt_row['c']) if file_cnt_row else 0}")
                _populate_table(
                    self.ov_events_tbl,
                    [[e["ist_timestamp"], e["event_source"], e["event_type"], e["confidence_status"], e["summary"]] for e in events],
                )
            elif tab_idx == 1:
                events = self.db.fetch_all("SELECT * FROM events ORDER BY utc_timestamp DESC LIMIT 50")
                _populate_table(
                    self.lm_events_tbl,
                    [[e["utc_timestamp"], e["ist_timestamp"], e["event_source"], e["event_type"], e["confidence_status"], e["summary"]] for e in events],
                )
            elif tab_idx == 2:
                sessions = self.db.fetch_all("SELECT * FROM sessions ORDER BY start_utc DESC LIMIT 100")
                _populate_table(
                    self.sess_tbl,
                    [[s["session_id"], s["state"], s["start_ist"], s["stop_ist"] or "-", f"{s['active_duration_seconds']:.1f}", f"{s['idle_duration_seconds']:.1f}"] for s in sessions],
                )
            elif tab_idx == 4:
                app_rows = self.db.fetch_all("SELECT * FROM application_usage ORDER BY start_utc DESC LIMIT 100")
                _populate_table(
                    self.app_tbl,
                    [[a["app_name"], str(a.get("pid") or "-"), a["start_utc"], a["end_utc"] or "-", f"{a['duration_seconds']:.1f}", a["confidence_status"]] for a in app_rows],
                )
        except Exception:
            logger.exception("Could not refresh live view for page index %s", tab_idx)

        app_counts: dict[str, int] = dict(metrics.get("app_counts") or {})  # type: ignore[arg-type]
        if app_counts:
            app_summary = " | ".join(
                f"{a}: {c}" for a, c in sorted(app_counts.items(), key=lambda x: x[1], reverse=True)
            )
            self.kb_app_lbl.setText(f"App Activity (Live): {app_summary}")
        else:
            self.kb_app_lbl.setText("App Activity: None")
        live_rows: list[list[str]] = list(metrics.get("app_live_rows") or [])  # type: ignore[arg-type]
        if self.monitor.keyboard.is_running and live_rows:
            _populate_table(self.kb_tbl, live_rows)
        current_app = max(app_counts, key=lambda a: app_counts[a]) if app_counts else "-"
        self.lm_health_lbl.setText(
            f"Collector Health: {metrics.get('collector_health', 'STOPPED')} | Active App: {current_app} | Watched Roots: {len(self.config.watched_roots)}"
        )

    def _on_kb_layout_changed(self, idx: int) -> None:
        self.full_keyboard.set_iso_105(idx == 1)

    def _on_keyboard_key_selected(self, key_id: str) -> None:
        self._selected_kb_key = key_id
        self._update_key_detail_panel()

    def _update_key_detail_panel(self) -> None:
        key_id = self._selected_kb_key
        fa = self._last_kb_analytics
        if not key_id or fa is None:
            return
        cnt = fa.per_key_counts.get(key_id, 0)
        if key_id == "FN" and not self.monitor.keyboard.fn_detectable and cnt == 0:
            self.kb_detail_lbl.setText(
                "Physical Fn key: PRESENT — NOT DETECTABLE\n"
                "Reason: Hardware firmware does not expose Fn events to Windows."
            )
            return
        pct = (cnt / fa.total_keys * 100.0) if fa.total_keys > 0 else 0.0
        first_ist = fa.key_first_ist.get(key_id, "-")
        last_ist = fa.key_last_ist.get(key_id, "-")
        app_dist = ", ".join(f"{a}:{c}" for a, c in sorted(fa.key_app_dist.get(key_id, {}).items(), key=lambda x: x[1], reverse=True)) or "None"
        sess_dist = ", ".join(f"{s}:{c}" for s, c in sorted(fa.key_session_dist.get(key_id, {}).items(), key=lambda x: x[1], reverse=True)) or "None"
        self.kb_detail_lbl.setText(
            f"Key: {key_id} | Count: {cnt} ({pct:.2f}%) | First: {first_ist} | Last: {last_ist}\n"
            f"Apps: {app_dist} | Sessions: {sess_dist}"
        )

    def _apply_kb_filters(self) -> None:
        ctx = self.monitor.session_manager.current_session
        sid = ctx.session_id if (self.kb_scope_combo.currentText() == "Current Session" and ctx is not None) else None
        date_val = None if self.kb_date_combo.currentText() == "All Dates" else self.kb_date_combo.currentText()
        app_val = None if self.kb_app_combo.currentText() == "All Applications" else self.kb_app_combo.currentText()

        fa = query_filtered_keyboard_analytics(self.db, session_id=sid, date_ist=date_val, app_name=app_val)
        if date_val is None and app_val is None and self.monitor.keyboard.is_running:
            unflushed_map, _ = self.monitor.keyboard.get_unflushed_heatmap_snapshot()
            for k_id, cnt in unflushed_map.items():
                if cnt > 0:
                    fa.per_key_counts[k_id] = fa.per_key_counts.get(k_id, 0) + cnt
            fa.group_counts = {
                "FUNCTION": 0,
                "MAIN_TYPING": 0,
                "NAVIGATION": 0,
                "ARROWS": 0,
                "NUMPAD": 0,
                "MODIFIER": 0,
                "UNKNOWN": 0,
            }
            for k_id, cnt in fa.per_key_counts.items():
                if cnt > 0:
                    grp = key_group_for_id(k_id)
                    fa.group_counts[grp] = fa.group_counts.get(grp, 0) + cnt
            fa.total_keys = sum(fa.per_key_counts.values())
            fa.distinct_keys = sum(1 for v in fa.per_key_counts.values() if v > 0)
        self._last_kb_analytics = fa
        self.full_keyboard.set_fn_detectable(self.monitor.keyboard.fn_detectable)
        self.full_keyboard.update_counts(fa.per_key_counts)
        g = fa.group_counts
        self.kb_group_lbl.setText(
            f"Groups: Function={g['FUNCTION']} | Main={g['MAIN_TYPING']} | Nav={g['NAVIGATION']} | "
            f"Arrows={g['ARROWS']} | Numpad={g['NUMPAD']} | Modifiers={g['MODIFIER']} | Distinct={fa.distinct_keys}"
        )
        fn_cnt = fa.per_key_counts.get("FN", 0)
        f1_12_cnt = sum(fa.per_key_counts.get(f"F{i}", 0) for i in range(1, 13))
        fn_status_lines, fn_active_rows = format_function_layer_display(
            fn_count=fn_cnt,
            f1_12_count=f1_12_cnt,
            fn_combos=fa.fn_combos,
            fn_combo_last_ist=fa.fn_combo_last_ist,
            fn_detectable=self.monitor.keyboard.fn_detectable,
        )
        self.fn_summary_lbl.setText(" | ".join(fn_status_lines))
        if fn_active_rows:
            fn_rows = [[combo, f"{c_val} events", last_ist] for combo, c_val, last_ist in fn_active_rows]
            self.fn_layer_tbl.setHorizontalHeaderLabels(["Fn Combination", "Events", "Last Used (IST)"])
            self.fn_layer_tbl.setColumnCount(3)
            _populate_table(self.fn_layer_tbl, fn_rows)
            self.fn_layer_tbl.setVisible(True)
        else:
            _populate_table(self.fn_layer_tbl, [])
            self.fn_layer_tbl.setVisible(False)
        self._update_key_detail_panel()

    def refresh_all_views(self) -> None:
        try:
            sessions = self.db.fetch_all("SELECT * FROM sessions ORDER BY start_utc DESC LIMIT 100")
            kb_rows = self.db.fetch_all("SELECT * FROM keyboard_stats ORDER BY window_start_utc DESC LIMIT 100")
            app_rows = self.db.fetch_all("SELECT * FROM application_usage ORDER BY start_utc DESC LIMIT 100")
            file_rows = self.db.fetch_all("SELECT * FROM file_changes ORDER BY utc_timestamp DESC LIMIT 100")
            rep_rows = self.db.fetch_all("SELECT * FROM reports ORDER BY generated_at_utc DESC LIMIT 50")
            events = self.db.fetch_all("SELECT * FROM events ORDER BY utc_timestamp DESC LIMIT 100")
        except Exception:
            logger.exception("Could not load database rows while refreshing application views")
            return

        total_keys = sum(int(k["total_keys"]) for k in kb_rows)
        self.ov_sessions.setText(f"Sessions: {len(sessions)}")
        self.ov_keys.setText(f"Total Key Presses: {total_keys}")
        self.ov_apps.setText(f"App Intervals: {len(app_rows)}")
        self.ov_files.setText(f"File Events: {len(file_rows)}")
        self.ov_report.setText(f"Latest Report: {rep_rows[0]['generated_at_ist'] if rep_rows else 'None'}")

        _populate_table(
            self.ov_events_tbl,
            [[e["ist_timestamp"], e["event_source"], e["event_type"], e["confidence_status"], e["summary"]] for e in events[:30]],
        )
        _populate_table(
            self.lm_events_tbl,
            [[e["utc_timestamp"], e["ist_timestamp"], e["event_source"], e["event_type"], e["confidence_status"], e["summary"]] for e in events[:50]],
        )
        _populate_table(
            self.sess_tbl,
            [[s["session_id"], s["state"], s["start_ist"], s["stop_ist"] or "-", f"{s['active_duration_seconds']:.1f}", f"{s['idle_duration_seconds']:.1f}"] for s in sessions],
        )
        _populate_table(
            self.kb_tbl,
            [[k["app_name"], k["window_ist"], str(k["total_keys"]), f"{k['keys_per_minute']:.1f}", f"{k['avg_hold_ms']:.1f}", k["shortcut_counts_json"]] for k in kb_rows],
        )
        # Refresh filter options without resetting selection
        cur_date = self.kb_date_combo.currentText()
        dates = sorted({str(r["window_ist"])[:10] for r in kb_rows if r.get("window_ist")})
        self.kb_date_combo.blockSignals(True)
        self.kb_date_combo.clear()
        self.kb_date_combo.addItem("All Dates")
        self.kb_date_combo.addItems(dates)
        idx_d = self.kb_date_combo.findText(cur_date)
        if idx_d >= 0:
            self.kb_date_combo.setCurrentIndex(idx_d)
        self.kb_date_combo.blockSignals(False)

        cur_app = self.kb_app_combo.currentText()
        apps = sorted({str(r["app_name"]) for r in kb_rows if r.get("app_name")})
        self.kb_app_combo.blockSignals(True)
        self.kb_app_combo.clear()
        self.kb_app_combo.addItem("All Applications")
        self.kb_app_combo.addItems(apps)
        idx_a = self.kb_app_combo.findText(cur_app)
        if idx_a >= 0:
            self.kb_app_combo.setCurrentIndex(idx_a)
        self.kb_app_combo.blockSignals(False)

        self._apply_kb_filters()
        _populate_table(
            self.app_tbl,
            [[a["app_name"], str(a.get("pid") or "-"), a["start_utc"], a["end_utc"] or "-", f"{a['duration_seconds']:.1f}", a["confidence_status"]] for a in app_rows],
        )
        self._rep_rows_cache = list(rep_rows)
        _populate_table(
            self.rep_tbl,
            [[r["report_id"], r["generated_at_ist"], f"v{r.get('report_version', 1)}", str(r["page_count"]), r["pdf_path"], r["pdf_sha256"][:16]] for r in rep_rows],
        )
        self.rep_kpi_total.setText(f"{len(rep_rows)} Dossier{'s' if len(rep_rows) != 1 else ''}")
        if rep_rows:
            latest = rep_rows[0]
            self.rep_kpi_version.setText(f"v{latest.get('report_version', 1)} • {latest.get('page_count', 0)} Pages")
            self.rep_kpi_time.setText(str(latest.get("generated_at_ist") or "-"))
            if self.rep_kpi_health.text() == "IDLE":
                self.rep_kpi_health.setText("SHA-256 Verified")
            if self.rep_tbl.currentRow() < 0:
                self.rep_tbl.selectRow(0)
        else:
            self.rep_kpi_version.setText("None")
            self.rep_kpi_time.setText("-")

    def _quit_application(self) -> None:
        self._quitting = True
        self.close()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if not self._quitting and self.monitor.session_manager.current_session is not None:
            self.hide()
            event.ignore()
            return
        self.monitor.stop_monitoring()
        self._stop_keypen_script()
        event.accept()
