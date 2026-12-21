"""Project-scoped live document content recorder and explicit GDFO Activity Notes."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path

from gdfo.analysis.evidence_engine import EvidenceEngine
from gdfo.core.models import ConfidenceStatus
from gdfo.core.security import SecurityPrivacyManager
from gdfo.core.time_utils import now_bundle
from gdfo.db.database import ForensicsDatabase

RECORDABLE_TEXT_EXTS = frozenset(
    {
        ".py",
        ".cs",
        ".gd",
        ".cpp",
        ".c",
        ".h",
        ".hpp",
        ".js",
        ".ts",
        ".jsx",
        ".tsx",
        ".md",
        ".txt",
        ".json",
        ".toml",
        ".yaml",
        ".yml",
        ".ini",
        ".cfg",
        ".shader",
        ".hlsl",
        ".godot",
        ".uproject",
    }
)
MAX_RECORDABLE_BYTES = 512 * 1024  # 512 KB cap per text document snapshot


@dataclass(slots=True)
class DocumentSnapshotRecord:
    """Recorded document snapshot metadata."""

    snapshot_id: str
    project_id: str
    file_path: str
    version: int
    sha256: str
    first_observed_utc: str
    last_modified_utc: str
    ist_timestamp: str


class ProjectDocumentRecorder:
    """Records saved authorized project document contents and explicit Activity Notes."""

    def __init__(self, db: ForensicsDatabase, security: SecurityPrivacyManager | None = None) -> None:
        self.db = db
        self.security = security or SecurityPrivacyManager()
        self.evidence_engine = EvidenceEngine(db)

    @staticmethod
    def is_recordable_document(path: Path) -> bool:
        name_l = path.name.lower()
        if name_l.startswith(".env") or "secret" in name_l or "credential" in name_l:
            return False
        return path.suffix.lower() in RECORDABLE_TEXT_EXTS

    def record_file_snapshot(
        self,
        project_id: str,
        file_path: Path,
        session_id: str | None = None,
        change_type: str = "MODIFIED",
    ) -> DocumentSnapshotRecord | None:
        """Capture UTF-8 content of a saved project file; skips unchanged hashes and secrets."""
        resolved = file_path.resolve()
        if not resolved.is_file() or not self.is_recordable_document(resolved):
            return None

        try:
            if resolved.stat().st_size > MAX_RECORDABLE_BYTES:
                return None
            content_text = resolved.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

        # Never store files containing detected secrets/tokens
        if self.security.scan_text_for_secrets(content_text, str(resolved)):
            return None

        sha = hashlib.sha256(content_text.encode("utf-8")).hexdigest()
        norm_path = str(resolved)

        latest = self.db.fetch_one(
            """
            SELECT version, sha256, first_observed_utc
            FROM document_snapshots
            WHERE project_id = ? AND file_path = ?
            ORDER BY version DESC LIMIT 1
            """,
            (project_id, norm_path),
        )
        if latest and latest["sha256"] == sha:
            # Avoid duplicate snapshots when content is unchanged
            return None

        version = int(latest["version"]) + 1 if latest else 1
        ts = now_bundle(include_monotonic=False)
        first_utc = latest["first_observed_utc"] if latest else ts.utc_timestamp
        snap_id = f"DOC-{uuid.uuid4().hex[:12].upper()}"
        ct = change_type if change_type in ("CREATED", "MODIFIED") else "MODIFIED"

        self.db.execute(
            """
            INSERT INTO document_snapshots (
                snapshot_id, project_id, session_id, file_path, change_type,
                version, sha256, content_text, first_observed_utc,
                last_modified_utc, ist_timestamp, is_note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                snap_id,
                project_id,
                session_id,
                norm_path,
                ct,
                version,
                sha,
                content_text,
                first_utc,
                ts.utc_timestamp,
                ts.ist_timestamp,
            ),
        )
        self.evidence_engine.record_event(
            project_id=project_id,
            session_id=session_id,
            event_source="DocumentRecorder",
            event_type="DOCUMENT_SNAPSHOT",
            confidence=ConfidenceStatus.VERIFIED,
            summary=f"Captured {resolved.name} v{version} ({len(content_text)} chars)",
            payload={"snapshot_id": snap_id, "file_path": norm_path, "version": version, "sha256": sha},
            dedup_key=f"DOCSNAP:{project_id}:{norm_path}:v{version}:{sha[:12]}",
            attribution_status="ASSIGNED",
        )
        return DocumentSnapshotRecord(
            snapshot_id=snap_id,
            project_id=project_id,
            file_path=norm_path,
            version=version,
            sha256=sha,
            first_observed_utc=first_utc,
            last_modified_utc=ts.utc_timestamp,
            ist_timestamp=ts.ist_timestamp,
        )

    def record_activity_note(
        self,
        project_id: str,
        note_text: str,
        note_title: str = "ActivityNote",
        session_id: str | None = None,
    ) -> DocumentSnapshotRecord | None:
        """Record an explicit GDFO Activity Note entered by the user."""
        cleaned = note_text.strip()
        if not cleaned:
            return None
        if self.security.scan_text_for_secrets(cleaned, "<activity_note>"):
            raise PermissionError("Activity Note contains a detected secret/token and was blocked.")

        sha = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
        ts = now_bundle(include_monotonic=False)
        snap_id = f"NOTE-{uuid.uuid4().hex[:12].upper()}"
        label = f"gdfo://notes/{note_title}"

        latest = self.db.fetch_one(
            "SELECT MAX(version) AS mv, MIN(first_observed_utc) AS fo FROM document_snapshots WHERE project_id = ? AND file_path = ?",
            (project_id, label),
        )
        version = (int(latest["mv"]) + 1) if (latest and latest["mv"] is not None) else 1
        first_utc = latest["fo"] if (latest and latest["fo"]) else ts.utc_timestamp

        self.db.execute(
            """
            INSERT INTO document_snapshots (
                snapshot_id, project_id, session_id, file_path, change_type,
                version, sha256, content_text, first_observed_utc,
                last_modified_utc, ist_timestamp, is_note
            ) VALUES (?, ?, ?, ?, 'NOTE', ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                snap_id,
                project_id,
                session_id,
                label,
                version,
                sha,
                cleaned,
                first_utc,
                ts.utc_timestamp,
                ts.ist_timestamp,
            ),
        )
        self.evidence_engine.record_event(
            project_id=project_id,
            session_id=session_id,
            event_source="ActivityNotes",
            event_type="ACTIVITY_NOTE_RECORDED",
            confidence=ConfidenceStatus.VERIFIED,
            summary=f"Recorded Activity Note '{note_title}' v{version}",
            payload={"snapshot_id": snap_id, "version": version, "sha256": sha},
            dedup_key=f"NOTE:{snap_id}",
            attribution_status="ASSIGNED",
        )
        return DocumentSnapshotRecord(
            snapshot_id=snap_id,
            project_id=project_id,
            file_path=label,
            version=version,
            sha256=sha,
            first_observed_utc=first_utc,
            last_modified_utc=ts.utc_timestamp,
            ist_timestamp=ts.ist_timestamp,
        )
