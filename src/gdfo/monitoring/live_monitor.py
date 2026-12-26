"""Live global monitor coordinating sessions, files, apps, and keyboard analytics."""

from __future__ import annotations

import logging
import sqlite3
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
from gdfo.monitoring.app_access_manager import (
    ApplicationAccessManager,
    PERMISSION_EXACT_TEXT,
    PERMISSION_FILE,
    PERMISSION_KEYBOARD,
)
from gdfo.monitoring.file_monitor import LiveFileMonitor
from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector
from gdfo.monitoring.session_manager import SessionManager
from gdfo.monitoring.text_recorder import AuthorizedTextRecorder

logger = logging.getLogger(__name__)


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
        self.text_recorder = AuthorizedTextRecorder(
            db=db,
            security=security,
            authorized_roots=config.watched_roots,
        )
        self.app_access = ApplicationAccessManager(db=db, security=security)
        self._current_foreground_app: str = "Unknown"
        self._current_foreground_exe: str = ""
        self.file_monitor = LiveFileMonitor(
            db=db,
            get_session_id=lambda: (
                self.session_manager.current_session.session_id
                if self.session_manager.current_session
                else None
            ),
            on_change_callback=self._on_file_change,
            get_active_app=self.get_current_foreground_app,
            is_content_tracking_allowed=lambda _app: False,
            text_recorder=None,
        )
        self.keyboard = KeyboardAnalyticsCollector(
            db=db,
            security=security,
            os_adapter=os_adapter,
            fn_vk_code=config.fn_vk_code,
            app_filter=self.is_keyboard_tracking_allowed,
            listener_backend=config.keyboard_listener_backend,
        )
        self._poll_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._stop_lock = threading.Lock()
        self._stop_complete = True
        self._shutting_down = False
        self._health_status = "OK"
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

    def get_current_foreground_app(self) -> str:
        """Return the latest observed foreground application name."""
        win = self.os_adapter.get_active_window()
        if win is not None and win.process_name:
            self._current_foreground_app = win.process_name
            self._current_foreground_exe = win.exe_path
        return self._current_foreground_app

    def is_keyboard_tracking_allowed(self, app_name: str, exe_path: str = "") -> bool:
        """Return True if keyboard metadata tracking is authorized globally or for this app."""
        if not self.security.has_keyboard_consent():
            return False
        if self.security.is_app_excluded(app_name):
            return False
        if self.config.global_keyboard_monitoring_enabled:
            return True
        explicit = self.app_access.is_permission_enabled(app_name, PERMISSION_KEYBOARD, exe_path)
        return bool(explicit) if explicit is not None else False

    def _has_any_keyboard_target(self) -> bool:
        if self.config.global_keyboard_monitoring_enabled:
            return True
        return any(
            a["status"] in ("AUTHORIZED", "MONITORING") and a["permissions"].get(PERMISSION_KEYBOARD)
            for a in self.app_access.list_applications()
        )

    def is_content_tracking_allowed(self, app_name: str) -> bool:
        """Return True only when user content consent is granted and app_name is authorized."""
        if not app_name:
            return False
        low = app_name.strip().lower()
        excluded = {a.strip().lower() for a in (list(self.security.excluded_apps) + list(self.config.excluded_apps))}
        if low in excluded:
            return False
        # Check per-app Access Manager permission first if explicitly configured
        explicit = self.app_access.is_permission_enabled(app_name, PERMISSION_EXACT_TEXT, self._current_foreground_exe)
        if explicit is not None:
            return bool(explicit) and bool(self.config.content_tracking_consent_granted)
        if not self.config.content_tracking_consent_granted:
            return False
        allowed = {a.strip().lower() for a in self.config.content_tracking_apps if a.strip()}
        return low in allowed

    def start_monitoring(self, project_id: str | None = "GLOBAL") -> str:
        """Start a live monitoring session, file watcher, app poller, and instant keyboard tracking."""
        if self.session_manager.current_session is not None:
            return self.session_manager.current_session.session_id

        scope_id = project_id or "GLOBAL"
        if self.config.auto_authorize_selected_apps:
            self.app_access.discover_applications(include_running=True, include_installed=False)
            if self.config.auto_track_apps:
                self.app_access.authorize_selected_apps(self.config.auto_track_apps)
            self.app_access.authorize_catalog_apps()
        self.text_recorder.authorized_roots = [
            Path(r).resolve() for r in self.config.watched_roots if Path(r).exists()
        ]
        self.file_monitor._watched_projects.clear()
        for root_str in self.config.watched_roots:
            root_path = Path(root_str)
            if root_path.exists() and root_path.is_dir():
                self.file_monitor.watch_project(scope_id, root_path)

        session_id = self.session_manager.start_session(scope_id)
        self._stop_complete = False
        self._shutting_down = False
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

        if self.security.has_keyboard_consent() and self._has_any_keyboard_target():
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
        ok = self.session_manager.resume_session()
        if ok and self.session_manager.current_session is not None:
            ctx = self.session_manager.current_session
            ts = now_bundle(include_monotonic=False)
            if self.security.has_keyboard_consent() and self._has_any_keyboard_target():
                self.keyboard.resume()
                ev_type = "KEYBOARD_TRACKING_RESUMED"
                summary = "Keyboard tracking resumed."
            else:
                ev_type = "KEYBOARD_TRACKING_CONSENT_REQUIRED"
                summary = "Session resumed without keyboard tracking (user authorization required)."
            self.db.insert_event(
                event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
                project_id=ctx.project_id,
                session_id=ctx.session_id,
                utc_timestamp=ts.utc_timestamp,
                local_timestamp=ts.local_timestamp,
                ist_timestamp=ts.ist_timestamp,
                event_source="KeyboardAnalytics",
                event_type=ev_type,
                confidence_status=ConfidenceStatus.VERIFIED.value,
                summary=summary,
            )
        return ok

    def stop_monitoring(self) -> str | None:
        with self._stop_lock:
            if self._stop_complete and self.session_manager.current_session is None:
                return None
            self._shutting_down = True
            self._stop_event.set()
            if self._poll_thread is not None:
                try:
                    if self._poll_thread is not threading.current_thread():
                        self._poll_thread.join(timeout=2.0)
                except Exception:
                    logger.exception("Error while joining live-monitor poll thread")
                finally:
                    self._poll_thread = None

            try:
                self._flush_active_app()
            except Exception:
                logger.exception("Could not flush the active application interval")
            ctx = self.session_manager.current_session
            try:
                self.keyboard.stop(
                    project_id=ctx.project_id if ctx else None,
                    session_id=ctx.session_id if ctx else None,
                )
            except Exception:
                logger.exception("Could not stop keyboard monitoring cleanly")
            try:
                self.file_monitor.stop()
            except Exception:
                logger.exception("Could not stop file monitoring cleanly")
            try:
                stopped_id = self.session_manager.stop_session()
            except Exception:
                logger.exception("Could not stop the active session cleanly")
                stopped_id = None
            finally:
                self._stop_complete = True
            if ctx and ctx.project_id:
                self._notify_activity(ctx.project_id, "SESSION_STOP")
            return stopped_id

    def get_health(self) -> str:
        """Return overall monitor thread health: OK, DEGRADED, or FAILED."""
        kb_health = self.keyboard.get_health() if hasattr(self.keyboard, "get_health") else "OK"
        if "FAILED" in (self._health_status, kb_health):
            return "FAILED"
        if "DEGRADED" in (self._health_status, kb_health):
            return "DEGRADED"
        return "OK"

    def _poll_loop(self) -> None:
        consecutive_errors = 0
        try:
            while not self._stop_event.is_set() and not self._shutting_down:
                try:
                    ctx = self.session_manager.current_session
                    if ctx is not None and ctx.state.value == "ACTIVE" and not self._shutting_down:
                        win = self.os_adapter.get_active_window()
                        if win is not None and not self._shutting_down:
                            self._track_app_switch(
                                win.process_name,
                                win.window_title_redacted,
                                win.pid,
                                win.exe_path,
                                ctx.session_id,
                            )
                        if self._shutting_down:
                            break
                        idle_sec = self.os_adapter.get_idle_seconds()
                        if idle_sec is not None:
                            self.session_manager.update_idle_state(
                                idle_sec,
                                self.config.idle_threshold_seconds,
                            )
                        if (
                            not self._shutting_down
                            and self.keyboard.is_running
                            and not self.keyboard.is_paused
                            and time.monotonic() - self._last_kb_flush_mono >= min(5, self.config.keyboard_aggregate_interval_seconds)
                        ):
                            self.keyboard.flush(project_id=ctx.project_id, session_id=ctx.session_id)
                            self._last_kb_flush_mono = time.monotonic()
                    consecutive_errors = 0
                    if self._health_status == "DEGRADED":
                        self._health_status = "OK"
                except sqlite3.IntegrityError as exc:
                    if self._shutting_down or self._stop_event.is_set():
                        logger.debug("Skipping poll iteration DB write during shutdown: %s", exc)
                    else:
                        consecutive_errors += 1
                        self._health_status = "DEGRADED" if consecutive_errors < 5 else "FAILED"
                        logger.exception("Live-monitor polling iteration failed; monitoring will continue")
                except Exception:
                    consecutive_errors += 1
                    self._health_status = "DEGRADED" if consecutive_errors < 5 else "FAILED"
                    logger.exception("Live-monitor polling iteration failed; monitoring will continue")
                self._stop_event.wait(1.0)
        except Exception:
            self._health_status = "FAILED"
            logger.exception("Live-monitor poll loop exited unexpectedly")

    def _track_app_switch(
        self,
        app_name: str,
        title_redacted: str,
        pid: int,
        exe_path: str,
        session_id: str | None,
    ) -> None:
        if self._shutting_down or self._stop_event.is_set():
            return
        if self._last_app_name == app_name and self._last_app_usage_id:
            # Update active interval duration in-place (no duplicate rows)
            duration = max(0.0, time.monotonic() - self._last_app_start_mono)
            ts_now = now_bundle(include_monotonic=False)
            try:
                self.db.execute(
                    "UPDATE application_usage SET end_utc = ?, duration_seconds = ? WHERE usage_id = ?",
                    (ts_now.utc_timestamp, round(duration, 2), self._last_app_usage_id),
                )
            except sqlite3.IntegrityError as exc:
                logger.debug("Skipped active app duration update during shutdown: %s", exc)
            return

        self._flush_active_app()
        ts = now_bundle(include_monotonic=False)
        attr_pid, attr_status = self.evidence_engine.attribute_project(window_title=title_redacted)
        self._current_foreground_app = app_name
        self._current_foreground_exe = exe_path
        self._last_app_name = app_name
        try:
            self.app_access.touch_application_activity(app_name, exe_path=exe_path, pid=pid, session_id=session_id)
        except sqlite3.IntegrityError as exc:
            logger.debug("Skipped app activity touch during shutdown: %s", exc)
        if self._shutting_down or self._stop_event.is_set():
            return
        self._last_app_usage_id = f"APP-{uuid.uuid4().hex[:12].upper()}"
        self._last_app_pid = pid
        self._last_app_exe = exe_path
        self._last_app_project_id = attr_pid
        self._last_app_attr_status = attr_status
        self._last_app_start_utc = ts.utc_timestamp
        self._last_app_start_mono = time.monotonic()

        eff_session_id = session_id
        if eff_session_id is not None and (
            self.db.fetch_one("SELECT 1 FROM sessions WHERE session_id = ?", (eff_session_id,))
            is None
        ):
            eff_session_id = None

        insert_sql = """
            INSERT INTO application_usage (
                usage_id, project_id, session_id, app_name, window_title_redacted,
                start_utc, end_utc, duration_seconds, confidence_status, is_demo,
                pid, exe_path, attribution_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0.0, ?, 0, ?, ?, ?)
        """
        insert_params = (
            self._last_app_usage_id,
            attr_pid,
            eff_session_id,
            app_name,
            title_redacted[:64],
            ts.utc_timestamp,
            ts.utc_timestamp,
            ConfidenceStatus.VERIFIED.value,
            pid,
            exe_path,
            attr_status,
        )
        try:
            self.db.execute(insert_sql, insert_params)
        except sqlite3.IntegrityError as exc:
            logger.debug("FK IntegrityError in _track_app_switch for %s: %s", app_name, exc)
            if not self._shutting_down and not self._stop_event.is_set():
                try:
                    self.app_access.touch_application_activity(
                        app_name, exe_path=exe_path, pid=pid, session_id=eff_session_id
                    )
                except sqlite3.IntegrityError:
                    pass
            return

        try:
            self.evidence_engine.record_event(
                project_id=attr_pid,
                session_id=eff_session_id,
                event_source="AppMonitor",
                event_type="APP_FOCUSED",
                confidence=ConfidenceStatus.VERIFIED,
                summary=f"Focused {app_name} (attribution={attr_status})",
                payload={"app_name": app_name, "pid": pid, "exe_path": exe_path},
                attribution_status=attr_status,
            )
        except sqlite3.IntegrityError as exc:
            logger.debug("Skipped APP_FOCUSED event during shutdown: %s", exc)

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
