"""Live file monitoring tests using Watchdog."""

from __future__ import annotations

import time

from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.file_monitor import LiveFileMonitor


def test_live_file_monitor_records_changes(tmp_path):
    db = ForensicsDatabase(tmp_path / "fm.db")
    watch_dir = tmp_path / "WatchedFolder"
    watch_dir.mkdir()

    monitor = LiveFileMonitor(db, get_session_id=lambda: None)
    monitor.watch_project("GLOBAL", watch_dir)
    monitor.start()
    try:
        script = watch_dir / "notes.txt"
        script.write_text("initial line\n", encoding="utf-8")
        time.sleep(0.5)
        script.write_text("updated line\n", encoding="utf-8")
        time.sleep(0.6)
    finally:
        monitor.stop()

    rows = db.fetch_all("SELECT * FROM file_changes WHERE project_id = 'GLOBAL'")
    assert len(rows) >= 1
    assert any(r["file_path"].endswith("notes.txt") for r in rows)
    db.close()
