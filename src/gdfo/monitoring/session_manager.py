"""Development session manager with monotonic durations and crash recovery."""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass

from gdfo.core.models import ConfidenceStatus, SessionState
from gdfo.core.time_utils import now_bundle
from gdfo.db.database import ForensicsDatabase

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ActiveSessionContext:
    """In-memory monotonic timing state for an active session."""

    session_id: str
    project_id: str | None
    state: SessionState
    last_transition_monotonic_ns: int
    active_seconds: float = 0.0
    paused_seconds: float = 0.0
    idle_seconds: float = 0.0
    start_ist: str = ""


class SessionManager:
    """Tracks consented development sessions, pauses, resumes, idle intervals, and crash recovery."""

    def __init__(self, db: ForensicsDatabase) -> None:
        self.db = db
        self._active: ActiveSessionContext | None = None
        self._idle_active: bool = False
        self._idle_started_mono: float | None = None
        self._idle_recorded_seconds: float = 0.0
        self._active_segment_start_mono: float | None = None

    @property
    def current_session(self) -> ActiveSessionContext | None:
        return self._active

    def recover_interrupted_sessions(self) -> list[str]:
        """Mark any unclosed sessions from previous runs as INTERRUPTED with uncertain stop time."""
        rows = self.db.fetch_all(
            "SELECT session_id, project_id, state FROM sessions WHERE state IN ('ACTIVE', 'PAUSED')"
        )
        recovered_ids: list[str] = []
        ts = now_bundle(include_monotonic=False)
        for row in rows:
            sid = row["session_id"]
            pid = row["project_id"]
            self.db.execute(
                """
                UPDATE sessions
                SET state = 'INTERRUPTED',
                    timestamp_uncertain = 1,
                    recovery_note = 'Session interrupted by unexpected shutdown; exact stop time unknown.'
                WHERE session_id = ?
                """,
                (sid,),
            )
            self.db.insert_event(
                event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
                project_id=pid,
                session_id=sid,
                utc_timestamp=ts.utc_timestamp,
                local_timestamp=ts.local_timestamp,
                ist_timestamp=ts.ist_timestamp,
                event_source="SessionManager",
                event_type="SESSION_RECOVERED",
                confidence_status=ConfidenceStatus.UNKNOWN.value,
                summary=f"Recovered interrupted session {sid}; exact stop timestamp is unknown.",
                payload={"previous_state": row["state"], "timestamp_uncertain": True},
            )
            recovered_ids.append(sid)
        return recovered_ids

    def start_session(self, project_id: str | None, is_demo: bool = False) -> str:
        """Start a new development monitoring session."""
        if self._active is not None:
            self.stop_session()

        session_id = f"SES-{uuid.uuid4().hex[:10].upper()}"
        ts = now_bundle(include_monotonic=True)
        mono = ts.monotonic_ns or time.monotonic_ns()

        self.db.execute(
            """
            INSERT INTO sessions (
                session_id, project_id, state, start_utc, start_local, start_ist,
                start_monotonic_ns, is_demo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                project_id,
                SessionState.ACTIVE.value,
                ts.utc_timestamp,
                ts.local_timestamp,
                ts.ist_timestamp,
                mono,
                int(is_demo),
            ),
        )
        if self.db.fetch_one("SELECT 1 FROM sessions WHERE session_id = ?", (session_id,)) is None:
            raise RuntimeError(f"Session {session_id} was not persisted before its start event.")
        try:
            self.db.insert_event(
                event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
                project_id=project_id,
                session_id=session_id,
                utc_timestamp=ts.utc_timestamp,
                local_timestamp=ts.local_timestamp,
                ist_timestamp=ts.ist_timestamp,
                event_source="SessionManager",
                event_type="SESSION_START",
                confidence_status=ConfidenceStatus.VERIFIED.value,
                summary=f"Started development session {session_id}.",
                payload={"project_id": project_id},
                is_demo=is_demo,
            )
        except Exception:
            logger.exception("Could not record SESSION_START event for persisted session %s", session_id)
        self._active = ActiveSessionContext(
            session_id=session_id,
            project_id=project_id,
            state=SessionState.ACTIVE,
            last_transition_monotonic_ns=mono,
            start_ist=ts.ist_timestamp,
        )
        self._idle_active = False
        self._idle_started_mono = None
        self._idle_recorded_seconds = 0.0
        self._active_segment_start_mono = time.monotonic()
        return session_id

    def pause_session(self) -> bool:
        """Pause the active session and accumulate monotonic active duration."""
        if self._active is None or self._active.state != SessionState.ACTIVE:
            return False

        self._finalize_idle()
        ts = now_bundle(include_monotonic=True)
        mono = ts.monotonic_ns or time.monotonic_ns()
        elapsed = max(0.0, (mono - self._active.last_transition_monotonic_ns) / 1e9)
        self._active.active_seconds += elapsed
        self._active.last_transition_monotonic_ns = mono
        self._active.state = SessionState.PAUSED
        self._active_segment_start_mono = None

        self.db.execute(
            "UPDATE sessions SET state = 'PAUSED', active_duration_seconds = ? WHERE session_id = ?",
            (self._active.active_seconds, self._active.session_id),
        )
        self.db.insert_event(
            event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
            project_id=self._active.project_id,
            session_id=self._active.session_id,
            utc_timestamp=ts.utc_timestamp,
            local_timestamp=ts.local_timestamp,
            ist_timestamp=ts.ist_timestamp,
            event_source="SessionManager",
            event_type="SESSION_PAUSE",
            confidence_status=ConfidenceStatus.VERIFIED.value,
            summary=f"Paused session {self._active.session_id} after {elapsed:.1f}s active.",
            payload={"elapsed_active_seconds": elapsed},
        )
        return True

    def resume_session(self) -> bool:
        """Resume a paused session and accumulate monotonic paused duration."""
        if self._active is None or self._active.state != SessionState.PAUSED:
            return False

        ts = now_bundle(include_monotonic=True)
        mono = ts.monotonic_ns or time.monotonic_ns()
        elapsed = max(0.0, (mono - self._active.last_transition_monotonic_ns) / 1e9)
        self._active.paused_seconds += elapsed
        self._active.last_transition_monotonic_ns = mono
        self._active.state = SessionState.ACTIVE
        self._active_segment_start_mono = time.monotonic()

        self.db.execute(
            "UPDATE sessions SET state = 'ACTIVE', paused_duration_seconds = ? WHERE session_id = ?",
            (self._active.paused_seconds, self._active.session_id),
        )
        self.db.insert_event(
            event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
            project_id=self._active.project_id,
            session_id=self._active.session_id,
            utc_timestamp=ts.utc_timestamp,
            local_timestamp=ts.local_timestamp,
            ist_timestamp=ts.ist_timestamp,
            event_source="SessionManager",
            event_type="SESSION_RESUME",
            confidence_status=ConfidenceStatus.VERIFIED.value,
            summary=f"Resumed session {self._active.session_id} after {elapsed:.1f}s paused.",
            payload={"elapsed_paused_seconds": elapsed},
        )
        return True

    def _clamp_idle_to_active_mono(self, now: float) -> None:
        if (
            self._active is not None
            and self._active_segment_start_mono is not None
            and now >= self._active_segment_start_mono
        ):
            max_active = self._active.active_seconds + max(0.0, now - self._active_segment_start_mono)
            if self._active.idle_seconds > max_active:
                self._active.idle_seconds = max_active

    def _finalize_idle(self, now_mono: float | None = None) -> None:
        """Finalize an active continuous idle interval without emitting a duplicate event."""
        if not self._idle_active or self._active is None:
            return
        now = time.monotonic() if now_mono is None else now_mono
        if self._idle_started_mono is not None:
            elapsed_idle = max(0.0, now - self._idle_started_mono)
            delta = max(0.0, elapsed_idle - self._idle_recorded_seconds)
            self._idle_recorded_seconds = elapsed_idle
            if delta > 0:
                self._active.idle_seconds += delta
                self._clamp_idle_to_active_mono(now)
                self.db.execute(
                    "UPDATE sessions SET idle_duration_seconds = ? WHERE session_id = ?",
                    (self._active.idle_seconds, self._active.session_id),
                )
        self._idle_active = False
        self._idle_started_mono = None
        self._idle_recorded_seconds = 0.0

    def update_idle_state(
        self,
        idle_seconds: float,
        threshold_seconds: float,
        now_mono: float | None = None,
    ) -> None:
        """Track continuous OS idle intervals, emitting at most one IDLE_INTERVAL event per period."""
        if self._active is None or self._active.state != SessionState.ACTIVE:
            return
        now = time.monotonic() if now_mono is None else now_mono
        if idle_seconds >= threshold_seconds:
            if not self._idle_active:
                self._idle_active = True
                self._idle_started_mono = now
                self._idle_recorded_seconds = 0.0
                ts = now_bundle(include_monotonic=False)
                self.db.insert_event(
                    event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
                    project_id=self._active.project_id,
                    session_id=self._active.session_id,
                    utc_timestamp=ts.utc_timestamp,
                    local_timestamp=ts.local_timestamp,
                    ist_timestamp=ts.ist_timestamp,
                    event_source="SessionManager",
                    event_type="IDLE_INTERVAL",
                    confidence_status=ConfidenceStatus.VERIFIED.value,
                    summary=f"Idle threshold reached ({threshold_seconds:.0f}s); idle period started.",
                    payload={
                        "threshold_seconds": threshold_seconds,
                        "observed_os_idle_seconds": idle_seconds,
                        "state": "STARTED",
                    },
                )
            else:
                base = self._idle_started_mono if self._idle_started_mono is not None else now
                elapsed_idle = max(0.0, now - base)
                delta = max(0.0, elapsed_idle - self._idle_recorded_seconds)
                self._idle_recorded_seconds = elapsed_idle
                if delta > 0:
                    self._active.idle_seconds += delta
                    self._clamp_idle_to_active_mono(now)
                    self.db.execute(
                        "UPDATE sessions SET idle_duration_seconds = ? WHERE session_id = ?",
                        (self._active.idle_seconds, self._active.session_id),
                    )
        elif self._idle_active:
            self._finalize_idle(now_mono=now)

    def record_idle_interval(self, idle_seconds: float) -> None:
        """Record an OS-detected idle interval on the active session."""
        if self._active is None or idle_seconds <= 0:
            return
        self._active.idle_seconds += idle_seconds
        ts = now_bundle(include_monotonic=False)
        self.db.execute(
            "UPDATE sessions SET idle_duration_seconds = ? WHERE session_id = ?",
            (self._active.idle_seconds, self._active.session_id),
        )
        self.db.insert_event(
            event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
            project_id=self._active.project_id,
            session_id=self._active.session_id,
            utc_timestamp=ts.utc_timestamp,
            local_timestamp=ts.local_timestamp,
            ist_timestamp=ts.ist_timestamp,
            event_source="SessionManager",
            event_type="IDLE_INTERVAL",
            confidence_status=ConfidenceStatus.VERIFIED.value,
            summary=f"Detected {idle_seconds:.1f}s idle interval.",
            payload={"idle_seconds": idle_seconds},
        )

    def stop_session(self) -> str | None:
        """Stop the current session and finalize monotonic durations."""
        if self._active is None:
            return None

        self._finalize_idle()
        ts = now_bundle(include_monotonic=True)
        mono = ts.monotonic_ns or time.monotonic_ns()
        elapsed = max(0.0, (mono - self._active.last_transition_monotonic_ns) / 1e9)
        if self._active.state == SessionState.ACTIVE:
            self._active.active_seconds += elapsed
        elif self._active.state == SessionState.PAUSED:
            self._active.paused_seconds += elapsed

        sid = self._active.session_id
        pid = self._active.project_id

        try:
            session_row = self.db.fetch_one(
                "SELECT session_id FROM sessions WHERE session_id = ?",
                (sid,),
            )
            if session_row is None:
                logger.warning("Skipping SESSION_STOP event because session row %s no longer exists", sid)
            else:
                self.db.execute(
                    """
                    UPDATE sessions
                    SET state = 'STOPPED',
                        stop_utc = ?,
                        stop_local = ?,
                        stop_ist = ?,
                        stop_monotonic_ns = ?,
                        active_duration_seconds = ?,
                        paused_duration_seconds = ?,
                        idle_duration_seconds = ?
                    WHERE session_id = ?
                    """,
                    (
                        ts.utc_timestamp,
                        ts.local_timestamp,
                        ts.ist_timestamp,
                        mono,
                        self._active.active_seconds,
                        self._active.paused_seconds,
                        self._active.idle_seconds,
                        sid,
                    ),
                )
                self.db.insert_event(
                    event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
                    project_id=pid,
                    session_id=sid,
                    utc_timestamp=ts.utc_timestamp,
                    local_timestamp=ts.local_timestamp,
                    ist_timestamp=ts.ist_timestamp,
                    event_source="SessionManager",
                    event_type="SESSION_STOP",
                    confidence_status=ConfidenceStatus.VERIFIED.value,
                    summary=(
                        f"Stopped session {sid} (active={self._active.active_seconds:.1f}s, "
                        f"paused={self._active.paused_seconds:.1f}s)."
                    ),
                    payload={
                        "active_seconds": self._active.active_seconds,
                        "paused_seconds": self._active.paused_seconds,
                        "idle_seconds": self._active.idle_seconds,
                    },
                )
        except Exception:
            logger.exception("Could not persist stop state for session %s", sid)
        finally:
            self._active = None
            self._idle_active = False
            self._idle_started_mono = None
            self._idle_recorded_seconds = 0.0
            self._active_segment_start_mono = None
        return sid
