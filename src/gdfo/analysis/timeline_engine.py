"""Timeline reconstruction engine merging live and historical evidence."""

from __future__ import annotations

from dataclasses import dataclass

from gdfo.db.database import ForensicsDatabase


@dataclass(slots=True)
class TimelineEntry:
    """Single chronological entry in the reconstructed forensic timeline."""

    utc_timestamp: str
    ist_timestamp: str
    event_source: str
    event_type: str
    confidence_status: str
    summary: str
    evidence_id: str | None


class TimelineReconstructionEngine:
    """Reconstructs a unified, sorted forensic timeline from persisted events."""

    def __init__(self, db: ForensicsDatabase) -> None:
        self.db = db

    def build_timeline(self, project_id: str | None = None, limit: int = 500) -> list[TimelineEntry]:
        """Return chronologically ordered timeline entries globally or for a specific scope."""
        if project_id:
            rows = self.db.fetch_all(
                """
                SELECT utc_timestamp, ist_timestamp, event_source, event_type,
                       confidence_status, summary, evidence_id
                FROM events
                WHERE project_id = ?
                ORDER BY utc_timestamp ASC
                LIMIT ?
                """,
                (project_id, limit),
            )
        else:
            rows = self.db.fetch_all(
                """
                SELECT utc_timestamp, ist_timestamp, event_source, event_type,
                       confidence_status, summary, evidence_id
                FROM events
                ORDER BY utc_timestamp ASC
                LIMIT ?
                """,
                (limit,),
            )
        return [
            TimelineEntry(
                utc_timestamp=r["utc_timestamp"],
                ist_timestamp=r["ist_timestamp"],
                event_source=r["event_source"],
                event_type=r["event_type"],
                confidence_status=r["confidence_status"],
                summary=r["summary"],
                evidence_id=r["evidence_id"],
            )
            for r in rows
        ]
