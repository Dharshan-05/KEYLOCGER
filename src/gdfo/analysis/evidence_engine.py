"""Central evidence-processing engine with deduplication, attribution, and clock-skew checks."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Callable

from gdfo.core.models import ConfidenceStatus
from gdfo.core.time_utils import detect_clock_adjustment, now_bundle
from gdfo.db.database import ForensicsDatabase


class EvidenceEngine:
    """Validates, deduplicates, attributes, and persists forensic events."""

    def __init__(
        self,
        db: ForensicsDatabase,
        on_event_persisted: Callable[[str | None, str, str], None] | None = None,
    ) -> None:
        self.db = db
        self.on_event_persisted = on_event_persisted
        self._last_utc: str | None = None
        self._last_mono_ns: int | None = None

    def attribute_project(
        self,
        file_path: Path | str | None = None,
        window_title: str = "",
    ) -> tuple[str | None, str]:
        """Return global scope attribution without requiring game project registration."""
        return "GLOBAL", "ASSIGNED"

    def record_event(
        self,
        project_id: str | None,
        session_id: str | None,
        event_source: str,
        event_type: str,
        confidence: ConfidenceStatus,
        summary: str,
        payload: dict[str, Any] | None = None,
        evidence_id: str | None = None,
        dedup_key: str | None = None,
        attribution_status: str | None = None,
        event_utc: str | None = None,
        event_local: str | None = None,
        event_ist: str | None = None,
        is_demo: bool = False,
    ) -> str | None:
        """Persist a validated forensic event; returns None if deduplicated."""
        coll = now_bundle(include_monotonic=True)
        skew_detected = False
        if self._last_utc is not None and self._last_mono_ns is not None and coll.monotonic_ns is not None:
            skew_detected, _ = detect_clock_adjustment(
                self._last_utc, self._last_mono_ns, coll.utc_timestamp, coll.monotonic_ns
            )
        self._last_utc = coll.utc_timestamp
        self._last_mono_ns = coll.monotonic_ns

        attr_status = attribution_status or ("ASSIGNED" if project_id else "UNASSIGNED")
        event_id = f"EVT-{uuid.uuid4().hex[:12].upper()}"
        enriched_payload = dict(payload or {})

        effective_utc = event_utc or coll.utc_timestamp
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO events (
                    event_id, project_id, session_id, utc_timestamp, local_timestamp,
                    ist_timestamp, event_source, event_type, confidence_status,
                    summary, payload_json, evidence_id, is_demo,
                    dedup_key, attribution_status, collection_utc, monotonic_ns, clock_skew_detected
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    project_id,
                    session_id,
                    effective_utc,
                    event_local or coll.local_timestamp,
                    event_ist or coll.ist_timestamp,
                    event_source,
                    event_type,
                    confidence.value,
                    summary,
                    json.dumps(enriched_payload, ensure_ascii=False),
                    evidence_id,
                    int(is_demo),
                    dedup_key,
                    attr_status,
                    coll.utc_timestamp,
                    coll.monotonic_ns,
                    int(skew_detected),
                ),
            )
            if cur.rowcount == 0:
                return None

        if project_id and attr_status == "ASSIGNED":
            try:
                self.db.update_project_sync_config(
                    project_id,
                    coll.utc_timestamp,
                    last_evidence_utc=effective_utc,
                )
            except Exception:
                pass
        if self.on_event_persisted is not None:
            try:
                self.on_event_persisted(project_id, event_type, effective_utc)
            except Exception:
                pass
        return event_id
