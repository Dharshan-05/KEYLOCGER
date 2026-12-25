"""Application Access Manager UI page and authorization dialog for GDFO v0.3."""

from __future__ import annotations

from pathlib import Path
import threading
from typing import Any, Callable

from PySide6.QtCore import QFileInfo, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFileIconProvider,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gdfo.monitoring.app_access_manager import (
    ApplicationAccessManager,
    PERMISSION_ACTIVITY,
    PERMISSION_EXACT_TEXT,
    PERMISSION_FILE,
    PERMISSION_KEYBOARD,
)


class ApplicationAuthorizationDialog(QDialog):
    """Explicit per-application, per-capability authorization dialog."""

    def __init__(
        self,
        app_data: dict[str, Any],
        manager: ApplicationAccessManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.app_data = app_data
        self.manager = manager
        self.setWindowTitle(f"Authorize Application — {app_data['application_name']}")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        hdr = QLabel(f"{app_data['application_name']} ({app_data['executable_name']})")
        hdr.setStyleSheet("font-size: 15px; font-weight: bold; color: #FFFFFF;")
        layout.addWidget(hdr)

        meta = QLabel(
            f"Path: {app_data['executable_path']}\n"
            f"Publisher: {app_data.get('publisher', 'UNKNOWN')} | "
            f"Identity (SHA-256): {(app_data.get('file_identity') or 'N/A')[:24]}...\n"
            f"Status: {app_data['status']} | Running: {'Yes (PID ' + str(app_data['last_pid']) + ')' if app_data['is_running'] else 'No'}"
        )
        meta.setWordWrap(True)
        meta.setStyleSheet("color: #9CA3AF; padding: 6px; background-color: #14171D; border-radius: 4px;")
        layout.addWidget(meta)

        perms: dict[str, bool] = dict(app_data.get("permissions") or {})
        caps: dict[str, Any] = dict(app_data.get("capabilities") or {})

        self.chk_activity = QCheckBox("Application Activity Tracking (foreground duration && switching)")
        self.chk_activity.setChecked(bool(perms.get(PERMISSION_ACTIVITY, False)))
        layout.addWidget(self.chk_activity)

        self.chk_keyboard = QCheckBox(
            "Track Full Keyboard (all physical keys, F1-F12, numpad, nav, arrows, modifiers && shortcuts; no raw text)"
        )
        self.chk_keyboard.setChecked(bool(perms.get(PERMISSION_KEYBOARD, False)))
        layout.addWidget(self.chk_keyboard)

        exact_ok = bool(caps.get(PERMISSION_EXACT_TEXT, False))
        exact_label = (
            "Exact Document Text Integration (authorized editor/workspace integration)"
            if exact_ok
            else "Exact Text Recording: Integration unavailable."
        )
        self.chk_exact = QCheckBox(exact_label)
        self.chk_exact.setEnabled(exact_ok)
        self.chk_exact.setChecked(exact_ok and bool(perms.get(PERMISSION_EXACT_TEXT, False)))
        layout.addWidget(self.chk_exact)

        self.chk_file = QCheckBox("File Activity Monitoring (authorized workspace create/modify/delete)")
        self.chk_file.setChecked(bool(perms.get(PERMISSION_FILE, False)))
        layout.addWidget(self.chk_file)

        privacy_note = QLabel(
            "Privacy Guarantee: GDFO never captures unrestricted global keystrokes, passwords, "
            "clipboard contents, or screen-scraped text."
        )
        privacy_note.setWordWrap(True)
        privacy_note.setStyleSheet("color: #F87171; font-size: 11px; margin-top: 6px;")
        layout.addWidget(privacy_note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_permissions(self) -> dict[str, bool]:
        return {
            PERMISSION_ACTIVITY: self.chk_activity.isChecked(),
            PERMISSION_KEYBOARD: self.chk_keyboard.isChecked(),
            PERMISSION_EXACT_TEXT: self.chk_exact.isChecked() and self.chk_exact.isEnabled(),
            PERMISSION_FILE: self.chk_file.isChecked(),
        }


class ApplicationAccessManagerPage(QWidget):
    """Dedicated Application Access Manager dashboard page."""

    _discovery_finished = Signal()

    def __init__(
        self,
        manager: ApplicationAccessManager,
        on_view_history: Callable[[str], None] | None = None,
        on_permissions_changed: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self.on_view_history = on_view_history
        self.on_permissions_changed = on_permissions_changed
        self._icon_provider = QFileIconProvider()
        self._discovering = False
        self._pending_apps: list[dict[str, Any]] = []
        self._next_app_index = 0
        self._card_timer = QTimer(self)
        self._card_timer.setSingleShot(True)
        self._card_timer.timeout.connect(self._build_card_batch)
        self._discovery_finished.connect(self._on_discovery_finished)

        layout = QVBoxLayout(self)
        title = QLabel("Application Access Manager — Explicit Per-App Authorization")
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        layout.addWidget(title)

        sub = QLabel(
            "Discover installed and running Windows apps, verify executable identity, and "
            "explicitly authorize or revoke individual monitoring capabilities."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet("color: #9CA3AF;")
        layout.addWidget(sub)

        info_banner = QLabel(
            "Global system-wide keyboard tracking is active (aggregate metadata only). "
            "Per-app permissions below control application activity access, not global keyboard counts."
        )
        info_banner.setWordWrap(True)
        info_banner.setStyleSheet(
            "background-color: #1A1416; border: 1px solid #7F1D1D; border-left: 4px solid #B91C1C; "
            "border-radius: 6px; padding: 8px 12px; color: #FCA5A5; font-size: 9pt;"
        )
        layout.addWidget(info_banner)

        ctrl_vbox = QVBoxLayout()
        ctrl_vbox.setSpacing(6)

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search by application or executable name...")
        self.search_edit.textChanged.connect(self.refresh_cards)
        search_row.addWidget(self.search_edit, 3)

        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["All", "Running", "Authorized", "Paused", "Revoked", "Discovered"])
        self.filter_combo.currentIndexChanged.connect(self.refresh_cards)
        search_row.addWidget(self.filter_combo, 1)
        ctrl_vbox.addLayout(search_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.refresh_btn = QPushButton("Refresh Apps")
        self.refresh_btn.setObjectName("PrimaryBtn")
        self.refresh_btn.clicked.connect(self._discover_and_refresh)
        action_row.addWidget(self.refresh_btn)

        browse_btn = QPushButton("Browse Executable...")
        browse_btn.clicked.connect(self._browse_executable)
        action_row.addWidget(browse_btn)

        track_all_btn = QPushButton("Track All Applications")
        track_all_btn.setObjectName("PrimaryBtn")
        track_all_btn.clicked.connect(self._authorize_all_apps)
        action_row.addWidget(track_all_btn)

        revoke_all_btn = QPushButton("Revoke All")
        revoke_all_btn.clicked.connect(self._revoke_all_apps)
        action_row.addWidget(revoke_all_btn)
        action_row.addStretch(1)
        ctrl_vbox.addLayout(action_row)
        layout.addLayout(ctrl_vbox)

        self.summary_lbl = QLabel("Discovered: 0 | Authorized: 0 | Running: 0")
        self.summary_lbl.setWordWrap(True)
        self.summary_lbl.setStyleSheet("color: #CBD5E1; font-weight: bold;")
        layout.addWidget(self.summary_lbl)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.cards_container = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setSpacing(8)
        self.cards_layout.addStretch()
        self.scroll.setWidget(self.cards_container)
        layout.addWidget(self.scroll)

    def _discover_and_refresh(self) -> None:
        if self._discovering:
            return
        self._discovering = True
        self.refresh_btn.setEnabled(False)
        self.summary_lbl.setText("Discovering running & installed applications...")

        def _worker() -> None:
            try:
                self.manager.discover_applications(include_running=True, include_installed=True)
            finally:
                self._discovery_finished.emit()

        threading.Thread(target=_worker, daemon=True).start()

    def _on_discovery_finished(self) -> None:
        self._discovering = False
        self.refresh_btn.setEnabled(True)
        self.refresh_cards()

    def _browse_executable(self) -> None:
        exe_file, _ = QFileDialog.getOpenFileName(
            self, "Select Application Executable", "", "Executables (*.exe);;All Files (*.*)"
        )
        if not exe_file:
            return
        try:
            self.manager.register_manual_executable(exe_file)
            self.refresh_cards()
        except Exception as exc:
            QMessageBox.warning(self, "Executable Registration Failed", str(exc))

    def _status_badge_style(self, status: str) -> str:
        palette = {
            "AUTHORIZED": ("#102A1D", "#16A34A", "#86EFAC"),
            "MONITORING": ("#102A1D", "#22C55E", "#86EFAC"),
            "PAUSED": ("#2A2410", "#CA8A04", "#FDE047"),
            "REVOKED": ("#2A1215", "#B91C1C", "#FCA5A5"),
            "DISCOVERED": ("#1E242E", "#475569", "#CBD5E1"),
            "SELECTED": ("#172554", "#2563EB", "#93C5FD"),
        }
        bg, bd, fg = palette.get(status, ("#1E242E", "#475569", "#CBD5E1"))
        return f"padding: 2px 8px; background-color: {bg}; border: 1px solid {bd}; border-radius: 4px; color: {fg}; font-weight: bold; font-size: 11px;"

    def refresh_cards(self) -> None:
        apps = self.manager.list_applications()
        if not apps and not self._discovering:
            self._discover_and_refresh()
            return

        running_cnt = sum(1 for a in apps if a["is_running"])
        auth_cnt = sum(1 for a in apps if a["status"] in ("AUTHORIZED", "MONITORING"))
        self.summary_lbl.setText(f"Discovered: {len(apps)} | Authorized: {auth_cnt} | Running: {running_cnt}")

        q = self.search_edit.text().strip().lower()
        filt = self.filter_combo.currentText()

        self._card_timer.stop()
        self._pending_apps.clear()
        self._next_app_index = 0
        while self.cards_layout.count() > 0:
            item = self.cards_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        self._pending_apps = [
            app
            for app in apps
            if (not q or q in app["application_name"].lower() or q in app["executable_name"].lower())
            and (filt != "Running" or app["is_running"])
            and (filt != "Authorized" or app["status"] in ("AUTHORIZED", "MONITORING"))
            and (filt != "Paused" or app["status"] == "PAUSED")
            and (filt != "Revoked" or app["status"] == "REVOKED")
            and (filt != "Discovered" or app["status"] == "DISCOVERED")
        ]
        self._build_card_batch()

    def _build_card_batch(self) -> None:
        batch_end = min(self._next_app_index + 10, len(self._pending_apps))
        for app in self._pending_apps[self._next_app_index:batch_end]:
            self.cards_layout.addWidget(self._build_card(app))
        self._next_app_index = batch_end
        if self._next_app_index < len(self._pending_apps):
            self._card_timer.start(1)
        else:
            self.cards_layout.addStretch()

    def _build_card(self, app: dict[str, Any]) -> QFrame:
        card = QFrame()
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        card.setStyleSheet("QFrame { background-color: #14171D; border: 1px solid #2A313D; border-radius: 6px; padding: 8px; }")
        v = QVBoxLayout(card)
        v.setSpacing(6)

        top = QHBoxLayout()
        icon_lbl = QLabel()
        exe_p = str(app["executable_path"])
        if exe_p and Path(exe_p).exists():
            pm = self._icon_provider.icon(QFileInfo(exe_p)).pixmap(24, 24)
            icon_lbl.setPixmap(pm)
        top.addWidget(icon_lbl)

        name_lbl = QLabel(f"{app['application_name']}  ({app['executable_name']})")
        name_lbl.setWordWrap(True)
        name_lbl.setStyleSheet("font-weight: bold; font-size: 13px; color: #FFFFFF; border: none;")
        top.addWidget(name_lbl)

        run_lbl = QLabel(f"RUNNING (PID {app['last_pid']})" if app["is_running"] else "STOPPED")
        run_lbl.setStyleSheet(
            "color: #86EFAC; font-size: 11px; border: none;"
            if app["is_running"]
            else "color: #9CA3AF; font-size: 11px; border: none;"
        )
        top.addWidget(run_lbl)

        status_lbl = QLabel(str(app["status"]))
        status_lbl.setStyleSheet(self._status_badge_style(str(app["status"])))
        top.addWidget(status_lbl)
        top.addStretch()
        v.addLayout(top)

        id_lbl = QLabel(
            f"Path: {app['executable_path']} | Publisher: {app.get('publisher', 'UNKNOWN')} | "
            f"Last Monitored: {app.get('last_monitored_at') or 'Never'}"
        )
        id_lbl.setStyleSheet("color: #9CA3AF; font-size: 11px; border: none;")
        id_lbl.setWordWrap(True)
        v.addWidget(id_lbl)

        perms = app["permissions"]
        caps = app["capabilities"]
        exact_txt = (
            ("Available (Enabled)" if perms.get(PERMISSION_EXACT_TEXT) else "Available (Disabled)")
            if caps.get(PERMISSION_EXACT_TEXT)
            else "Integration Unavailable"
        )
        caps_lbl = QLabel(
            f"Application Activity Tracking: {'Enabled' if perms.get(PERMISSION_ACTIVITY) else 'Disabled'}  |  "
            f"Track Full Keyboard: {'Enabled' if perms.get(PERMISSION_KEYBOARD) else 'Disabled'}  |  "
            f"Exact Document Text Integration: {exact_txt}  |  "
            f"File Activity Monitoring: {'Enabled' if perms.get(PERMISSION_FILE) else 'Disabled'}"
        )
        caps_lbl.setStyleSheet("color: #E2E8F0; font-size: 11px; border: none;")
        caps_lbl.setWordWrap(True)
        v.addWidget(caps_lbl)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        auth_btn = QPushButton("Authorize / Edit")
        auth_btn.setObjectName("PrimaryBtn")
        auth_btn.clicked.connect(lambda _=False, aid=app["application_id"]: self._open_auth_dialog(aid))
        actions.addWidget(auth_btn)

        rev_btn = QPushButton("Revoke")
        rev_btn.clicked.connect(lambda _=False, aid=app["application_id"]: self._revoke_app(aid))
        actions.addWidget(rev_btn)

        det_btn = QPushButton("Details")
        det_btn.clicked.connect(lambda _=False, aid=app["application_id"]: self._open_details(aid))
        actions.addWidget(det_btn)

        hist_btn = QPushButton("History")
        hist_btn.clicked.connect(lambda _=False, exe=app["executable_name"]: self._view_history(exe))
        actions.addWidget(hist_btn)

        rem_btn = QPushButton("Remove")
        rem_btn.clicked.connect(lambda _=False, aid=app["application_id"]: self._remove_app(aid))
        actions.addWidget(rem_btn)
        actions.addStretch(1)
        v.addLayout(actions)
        return card

    def _authorize_all_apps(self) -> None:
        reply = QMessageBox.question(
            self,
            "Confirm Track All Applications",
            "Authorize all discovered applications for:\n"
            "• Application Activity Tracking\n"
            "• Track Full Keyboard (aggregate metadata only — no raw text)\n"
            "• File Activity Monitoring\n"
            "• Exact Document Text Integration (enabled ONLY for supported editors)\n\n"
            "Excluded password managers remain blocked.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        count = self.manager.authorize_all_applications(include_exact_text=True)
        self.refresh_cards()
        if self.on_permissions_changed:
            self.on_permissions_changed()
        QMessageBox.information(
            self,
            "Applications Authorized",
            f"Authorized {count} application(s) for supported monitoring capabilities.",
        )

    def _revoke_all_apps(self) -> None:
        count = self.manager.revoke_all_applications()
        self.refresh_cards()
        if self.on_permissions_changed:
            self.on_permissions_changed()
        QMessageBox.information(
            self,
            "Access Revoked",
            f"Revoked monitoring permissions for {count} application(s).",
        )

    def _open_auth_dialog(self, application_id: str) -> None:
        app = self.manager.get_application(application_id)
        if app is None:
            return
        dlg = ApplicationAuthorizationDialog(app, self.manager, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.manager.set_permissions(application_id, dlg.selected_permissions())
            self.refresh_cards()
            if self.on_permissions_changed:
                self.on_permissions_changed()

    def _revoke_app(self, application_id: str) -> None:
        self.manager.revoke_application(application_id)
        self.refresh_cards()
        if self.on_permissions_changed:
            self.on_permissions_changed()

    def _remove_app(self, application_id: str) -> None:
        self.manager.remove_application(application_id)
        self.refresh_cards()

    def _view_history(self, exe_name: str) -> None:
        if self.on_view_history:
            self.on_view_history(exe_name)

    def _open_details(self, application_id: str) -> None:
        app = self.manager.get_application(application_id)
        if app is None:
            return
        hist = self.manager.get_authorization_history(application_id, limit=30)
        kb_rows = self.manager.db.fetch_all(
            "SELECT total_keys, keys_per_minute, window_ist, shortcut_counts_json FROM keyboard_stats WHERE LOWER(app_name) = LOWER(?) ORDER BY window_start_utc DESC LIMIT 10",
            (app["executable_name"],),
        )
        total_app_keys = sum(int(r["total_keys"]) for r in kb_rows)
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Application Details — {app['application_name']}")
        dlg.setMinimumSize(560, 420)
        lay = QVBoxLayout(dlg)
        txt = QTextEdit()
        txt.setReadOnly(True)
        lines = [
            f"Application: {app['application_name']} ({app['executable_name']})",
            f"Path: {app['executable_path']}",
            f"Publisher: {app.get('publisher', 'UNKNOWN')}",
            f"SHA-256 Identity: {app.get('file_identity') or 'N/A'}",
            f"Status: {app['status']}",
            f"Discovered: {app['discovered_at']} | Last Seen: {app['last_seen_at']}",
            f"Recent Keyboard Activity (last 10 windows): {total_app_keys} keys",
            "",
            "Authorization Audit History:",
        ]
        for h in hist:
            lines.append(f"  [{h['timestamp']}] {h['event_type']} {h['metadata_json']}")
        txt.setPlainText("\n".join(lines))
        lay.addWidget(txt)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(dlg.reject)
        lay.addWidget(btns)
        dlg.exec()
