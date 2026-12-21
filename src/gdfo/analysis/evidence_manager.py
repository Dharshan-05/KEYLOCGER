"""Evidence source tracking and confidence classification manager."""

from __future__ import annotations

import json
import uuid
from typing import Any

from gdfo.core.models import ConfidenceStatus
from gdfo.core.time_utils import now_bundle
from gdfo.db.database import ForensicsDatabase


class EvidenceConfidenceManager:
    """Tracks evidence sources and computes confidence distributions."""

    def __init__(self, db: ForensicsDatabase) -> None:
        self.db = db

    def register_evidence(
        self,
        project_id: str,
        source_type: str,
        source_path_or_ref: str,
        confidence: ConfidenceStatus,
        details: dict[str, Any] | None = None,
        is_demo: bool = False,
    ) -> str:
        """Persist an evidence source record and return its evidence_id."""
        evidence_id = f"EVD-{uuid.uuid4().hex[:12].upper()}"
        ts = now_bundle(include_monotonic=False)
        self.db.execute(
            """
            INSERT INTO evidence_sources (
                evidence_id, project_id, source_type, source_path_or_ref,
                confidence_status, collected_at_utc, details_json, is_demo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                evidence_id,
                project_id,
                source_type,
                source_path_or_ref,
                confidence.value,
                ts.utc_timestamp,
                json.dumps(details or {}, ensure_ascii=False),
                int(is_demo),
            ),
        )
        return evidence_id

    def get_confidence_summary(self, project_id: str | None = None) -> dict[str, int]:
        """Return counts of events by ConfidenceStatus globally or for a scope."""
        summary = {status.value: 0 for status in ConfidenceStatus}
        if project_id:
            rows = self.db.fetch_all(
                "SELECT confidence_status, COUNT(*) AS cnt FROM events WHERE project_id = ? GROUP BY confidence_status",
                (project_id,),
            )
        else:
            rows = self.db.fetch_all(
                "SELECT confidence_status, COUNT(*) AS cnt FROM events GROUP BY confidence_status"
            )
        for row in rows:
            status = row["confidence_status"]
            if status in summary:
                summary[status] = int(row["cnt"])
        return summary
