"""Session manager lifecycle and crash recovery tests."""

from __future__ import annotations

import time

from gdfo.core.models import SessionState
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.session_manager import SessionManager


def test_stop_session_survives_session_row_removed_from_database(tmp_path, caplog):
    db = ForensicsDatabase(tmp_path / "missing_session.db")
    mgr = SessionManager(db)
    sid = mgr.start_session(project_id=None)
    db.execute("DELETE FROM sessions WHERE session_id = ?", (sid,))

    assert mgr.stop_session() == sid
    assert mgr.current_session is None
    assert db.fetch_one(
        "SELECT event_id FROM events WHERE session_id = ? AND event_type = 'SESSION_STOP'",
        (sid,),
    ) is None
    assert "session row" in caplog.text.lower()


def test_session_lifecycle_and_crash_recovery(tmp_path):
    db = ForensicsDatabase(tmp_path / "sess.db")
    mgr = SessionManager(db)

    sid = mgr.start_session(project_id=None)
    time.sleep(0.05)
    assert mgr.pause_session() is True
    time.sleep(0.05)
    assert mgr.resume_session() is True
    mgr.record_idle_interval(12.5)
    stopped_id = mgr.stop_session()
    assert stopped_id == sid

    row = db.fetch_one("SELECT * FROM sessions WHERE session_id = ?", (sid,))
    assert row["state"] == SessionState.STOPPED.value
    assert row["active_duration_seconds"] > 0.0
    assert row["paused_duration_seconds"] > 0.0
    assert row["idle_duration_seconds"] == 12.5
    assert "IST" in row["start_ist"]

    # Simulate crash recovery on an unclosed session
    crashed_sid = mgr.start_session(project_id=None)
    mgr2 = SessionManager(db)
    recovered = mgr2.recover_interrupted_sessions()
    assert crashed_sid in recovered

    crashed_row = db.fetch_one("SELECT * FROM sessions WHERE session_id = ?", (crashed_sid,))
    assert crashed_row["state"] == SessionState.INTERRUPTED.value
    assert crashed_row["timestamp_uncertain"] == 1
    assert crashed_row["stop_utc"] is None

    # Clear history removes sessions and events cleanly
    deleted = db.clear_history()
    assert deleted >= 2
    assert db.fetch_all("SELECT * FROM sessions") == []
    assert db.fetch_all("SELECT * FROM events") == []
    db.close()
