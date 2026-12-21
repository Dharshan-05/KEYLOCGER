"""Live global monitor coordinating sessions, files, apps, and keyboard analytics."""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import Callable

from gdfo.adapters.base import BaseOSAdapter
from gdfo.analysis.evidence_engine import EvidenceEngine
from gdfo.core.config import AppConfig
from gdfo.core.models import ConfidenceStatus
from gdfo.core.security import SecurityPrivacyManager
from gdfo.core.time_utils import now_bundle
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.file_monitor import LiveFileMonitor
from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector
from gdfo.monitoring.session_manager import SessionManager
from gdfo.monitoring.text_recorder import AuthorizedTextRecorder


class LiveDevelopmentMonitor:
    """Coordinates live monitoring subsystems with explicit start/pause/resume/stop."""

    def __init__(
        self,
        db: ForensicsDatabase,
        config: AppConfig,
        os_adapter: BaseOSAdapter,
        security: SecurityPrivacyManager,
        on_project_activity: Callable[[str, str], None] | None = None,
    ) -> None:
        self.db = db
        self.config = config
        self.os_adapter = os_adapter
        self.security = security
        self.on_project_activity = on_project_activity
        self.evidence_engine = EvidenceEngine(
            db,
            on_event_persisted=self._on_evidence_persisted,
        )
        self.session_manager = SessionManager(db)
        self.file_monitor = LiveFileMonitor(
            db=db,
            get_session_id=lambda: (
                self.session_manager.current_session.session_id
                if self.session_manager.current_session
                else None
            ),
            on_change_callback=self._on_file_change,
        )
        self.keyboard = KeyboardAnalyticsCollector(
            db=db,
            security=security,
            os_adapter=os_adapter,
            fn_vk_code=config.fn_vk_code,
        )
        self.text_recorder = AuthorizedTextRecorder(db=db, security=security)
        self._poll_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._last_app_name: str | None = None
        self._last_app_usage_id: str | None = None
        self._last_app_pid: int | None = None
        self._last_app_exe: str = ""
        self._last_app_project_id: str | None = None
        self._last_app_attr_status: str = "UNASSIGNED"
        self._last_app_start_utc: str | None = None
        self._last_app_start_mono: float = 0.0
        self._last_kb_flush_mono: float = 0.0
        self._last_editor_poll_mono: float = 0.0

    def _notify_activity(self, project_id: str | None, reason: str) -> None:
        if self.on_project_activity is not None:
            try:
                self.on_project_activity(project_id or "GLOBAL", reason)
            except Exception:
                pass

    def _on_evidence_persisted(self, project_id: str | None, event_type: str, _utc: str) -> None:
        self._notify_activity(project_id, event_type)

    def _on_file_change(self, project_id: str, change_type: str) -> None:
        self._notify_activity(project_id, f"FILE_{change_type}")

    def start_monitoring(self, project_id: str | None = "GLOBAL") -> str:
        """Start a live monitoring session, file watcher, app poller, and instant keyboard tracking."""
        if self.session_manager.current_session is not None:
            return self.session_manager.current_session.session_id

        scope_id = project_id or "GLOBAL"
        self.file_monitor._watched_projects.clear()
        for root_str in self.config.watched_roots:
            root_path = Path(root_str)
            if root_path.exists() and root_path.is_dir():
                self.file_monitor.watch_project(scope_id, root_path)

        session_id = self.session_manager.start_session(scope_id)
        ts = now_bundle(include_monotonic=False)
        self.db.insert_event(
            event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
            project_id=project_id,
            session_id=session_id,
            utc_timestamp=ts.utc_timestamp,
            local_timestamp=ts.local_timestamp,
            ist_timestamp=ts.ist_timestamp,
            event_source="LiveMonitor",
            event_type="MONITORING_START",
            confidence_status=ConfidenceStatus.VERIFIED.value,
            summary=f"Monitoring activated for session {session_id}.",
            payload={"project_id": project_id},
        )
        self.file_monitor.start()

        if self.security.has_keyboard_consent():
            self.config.keyboard_enabled = True
            self.keyboard._active_session_id = session_id
            ok, msg = self.keyboard.start()
            self.db.insert_event(
                event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
                project_id=project_id,
                session_id=session_id,
                utc_timestamp=ts.utc_timestamp,
                local_timestamp=ts.local_timestamp,
                ist_timestamp=ts.ist_timestamp,
                event_source="KeyboardAnalytics",
                event_type="KEYBOARD_TRACKING_STARTED" if ok else "KEYBOARD_TRACKING_UNAVAILABLE",
                confidence_status=ConfidenceStatus.VERIFIED.value if ok else ConfidenceStatus.UNKNOWN.value,
                summary=msg,
                payload={"tracking_active": ok},
            )

        self._last_kb_flush_mono = time.monotonic()
        self._last_editor_poll_mono = time.monotonic()
        self._stop_event.clear()
        self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._poll_thread.start()
        return session_id

    def pause_monitoring(self) -> bool:
        self.keyboard.pause()
        ok = self.session_manager.pause_session()
        if ok and self.session_manager.current_session is not None:
            ctx = self.session_manager.current_session
            ts = now_bundle(include_monotonic=False)
            self.db.insert_event(
                event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
                project_id=ctx.project_id,
                session_id=ctx.session_id,
                utc_timestamp=ts.utc_timestamp,
                local_timestamp=ts.local_timestamp,
                ist_timestamp=ts.ist_timestamp,
                event_source="KeyboardAnalytics",
                event_type="KEYBOARD_TRACKING_PAUSED",
                confidence_status=ConfidenceStatus.VERIFIED.value,
                summary="Keyboard tracking paused.",
            )
        return ok

    def resume_monitoring(self) -> bool:
        self.keyboard.resume()
        ok = self.session_manager.resume_session()
        if ok and self.session_manager.current_session is not None:
            ctx = self.session_manager.current_session
            ts = now_bundle(include_monotonic=False)
            self.db.insert_event(
                event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
                project_id=ctx.project_id,
                session_id=ctx.session_id,
                utc_timestamp=ts.utc_timestamp,
                local_timestamp=ts.local_timestamp,
                ist_timestamp=ts.ist_timestamp,
                event_source="KeyboardAnalytics",
                event_type="KEYBOARD_TRACKING_RESUMED",
                confidence_status=ConfidenceStatus.VERIFIED.value,
                summary="Keyboard tracking resumed.",
            )
        return ok

    def stop_monitoring(self) -> str | None:
        self._stop_event.set()
        if self._poll_thread is not None:
            self._poll_thread.join(timeout=2.0)
            self._poll_thread = None

        self._flush_active_app()
        ctx = self.session_manager.current_session
        self.keyboard.stop(
            project_id=ctx.project_id if ctx else None,
            session_id=ctx.session_id if ctx else None,
        )
        self.file_monitor.stop()
        stopped_id = self.session_manager.stop_session()
        if ctx and ctx.project_id:
            self._notify_activity(ctx.project_id, "SESSION_STOP")
        return stopped_id

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            ctx = self.session_manager.current_session
            if ctx is not None and ctx.state.value == "ACTIVE":
                win = self.os_adapter.get_active_window()
                if win is not None:
                    self._track_app_switch(
                        win.process_name,
                        win.window_title_redacted,
                        win.pid,
                        win.exe_path,
                        ctx.session_id,
                    )
                idle_sec = self.os_adapter.get_idle_seconds()
                if idle_sec is not None and idle_sec >= self.config.idle_threshold_seconds:
                    self.session_manager.record_idle_interval(idle_sec)
                if (
                    self.keyboard.is_running
                    and not self.keyboard.is_paused
                    and time.monotonic() - self._last_kb_flush_mono >= min(15, self.config.keyboard_aggregate_interval_seconds)
                ):
                    self.keyboard.flush(project_id=ctx.project_id, session_id=ctx.session_id)
                    self._last_kb_flush_mono = time.monotonic()
                if time.monotonic() - self._last_editor_poll_mono >= 5.0:
                    self.text_recorder.ingest_editor_stream(ctx.project_id or "GLOBAL")
                    self._last_editor_poll_mono = time.monotonic()
            self._stop_event.wait(3.0)

    def _track_app_switch(
        self,
        app_name: str,
        title_redacted: str,
        pid: int,
        exe_path: str,
        session_id: str | None,
    ) -> None:
        if self._last_app_name == app_name and self._last_app_usage_id:
            # Update active interval duration in-place (no duplicate rows)
            duration = max(0.0, time.monotonic() - self._last_app_start_mono)
            ts_now = now_bundle(include_monotonic=False)
            self.db.execute(
                "UPDATE application_usage SET end_utc = ?, duration_seconds = ? WHERE usage_id = ?",
                (ts_now.utc_timestamp, round(duration, 2), self._last_app_usage_id),
            )
            return

        self._flush_active_app()
        ts = now_bundle(include_monotonic=False)
        attr_pid, attr_status = self.evidence_engine.attribute_project(window_title=title_redacted)
        self._last_app_name = app_name
        self._last_app_usage_id = f"APP-{uuid.uuid4().hex[:12].upper()}"
        self._last_app_pid = pid
        self._last_app_exe = exe_path
        self._last_app_project_id = attr_pid
        self._last_app_attr_status = attr_status
        self._last_app_start_utc = ts.utc_timestamp
        self._last_app_start_mono = time.monotonic()

        self.db.execute(
            """
            INSERT INTO application_usage (
                usage_id, project_id, session_id, app_name, window_title_redacted,
                start_utc, end_utc, duration_seconds, confidence_status, is_demo,
                pid, exe_path, attribution_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0.0, ?, 0, ?, ?, ?)
            """,
            (
                self._last_app_usage_id,
                attr_pid,
                session_id,
                app_name,
                title_redacted[:64],
                ts.utc_timestamp,
                ts.utc_timestamp,
                ConfidenceStatus.VERIFIED.value,
                pid,
                exe_path,
                attr_status,
            ),
        )

        self.evidence_engine.record_event(
            project_id=attr_pid,
            session_id=session_id,
            event_source="AppMonitor",
            event_type="APP_FOCUSED",
            confidence=ConfidenceStatus.VERIFIED,
            summary=f"Focused {app_name} (attribution={attr_status})",
            payload={"app_name": app_name, "pid": pid, "exe_path": exe_path},
            attribution_status=attr_status,
        )

    def _flush_active_app(self) -> None:
        if not self._last_app_name or not self._last_app_start_utc or not self._last_app_usage_id:
            return
        duration = max(0.0, time.monotonic() - self._last_app_start_mono)
        ts = now_bundle(include_monotonic=False)
        self.db.execute(
            "UPDATE application_usage SET end_utc = ?, duration_seconds = ? WHERE usage_id = ?",
            (ts.utc_timestamp, round(duration, 2), self._last_app_usage_id),
        )
        self._last_app_name = None
        self._last_app_usage_id = None
        self._last_app_pid = None
        self._last_app_exe = ""
        self._last_app_project_id = None
        self._last_app_attr_status = "UNASSIGNED"
        self._last_app_start_utc = None
