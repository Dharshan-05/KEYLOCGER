"""Authorized incremental text recording, exact diffing, and document reconstruction."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gdfo.analysis.evidence_engine import EvidenceEngine
from gdfo.core.models import ConfidenceStatus
from gdfo.core.security import SecurityPrivacyManager
from gdfo.core.time_utils import format_utc_to_bundle, now_bundle, parse_iso_utc
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.document_recorder import ProjectDocumentRecorder

VALID_TEXT_ACTIONS = frozenset(
    {"TEXT_INSERTED", "TEXT_DELETED", "TEXT_REPLACED", "MULTILINE_PASTE", "UNDO", "REDO", "DOCUMENT_SAVED"}
)


@dataclass(slots=True)
class TextChangeEvent:
    """Represents a single authorized incremental text change in a document."""

    text_event_id: str
    project_id: str
    file_path: str
    editor_name: str
    action: str
    offset_pos: int
    inserted_text: str
    deleted_text: str
    is_unsaved: bool
    utc_timestamp: str
    ist_timestamp: str
    sequence_no: int = 0
    before_text: str = ""
    after_text: str = ""
    cursor_pos: int = 0
    selection_start: int = 0
    selection_end: int = 0


def compute_text_diff(before_text: str, after_text: str) -> tuple[str, int, str, str]:
    """Compute exact (action, offset_pos, inserted_text, deleted_text) from before/after strings."""
    if before_text == after_text:
        return "DOCUMENT_SAVED", 0, "", ""

    prefix = 0
    max_pref = min(len(before_text), len(after_text))
    while prefix < max_pref and before_text[prefix] == after_text[prefix]:
        prefix += 1

    b_rem = len(before_text) - prefix
    a_rem = len(after_text) - prefix
    suffix = 0
    max_suf = min(b_rem, a_rem)
    while suffix < max_suf and before_text[len(before_text) - 1 - suffix] == after_text[len(after_text) - 1 - suffix]:
        suffix += 1

    deleted = before_text[prefix : len(before_text) - suffix] if suffix else before_text[prefix:]
    inserted = after_text[prefix : len(after_text) - suffix] if suffix else after_text[prefix:]

    if deleted and not inserted:
        action = "TEXT_DELETED"
    elif inserted and not deleted:
        action = "MULTILINE_PASTE" if ("\n" in inserted and len(inserted) > 1) else "TEXT_INSERTED"
    else:
        action = "TEXT_REPLACED"
    return action, prefix, inserted, deleted


class AuthorizedTextRecorder:
    """Captures exact words, sentences, code, and edits from GDFO editor & authorized integrations."""

    def __init__(
        self,
        db: ForensicsDatabase,
        security: SecurityPrivacyManager | None = None,
        authorized_roots: list[Path | str] | None = None,
    ) -> None:
        self.db = db
        self.security = security or SecurityPrivacyManager()
        self.authorized_roots: list[Path] = [Path(r).resolve() for r in (authorized_roots or [])]
        self.evidence_engine = EvidenceEngine(db)
        self._paused: bool = False

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    @property
    def is_paused(self) -> bool:
        return self._paused

    def _is_path_authorized(self, project_id: str, file_path: Path) -> tuple[bool, str]:
        resolved = file_path.resolve()
        if self.authorized_roots:
            in_root = any(resolved == root or root in resolved.parents for root in self.authorized_roots)
            if not in_root:
                return False, "File path is outside the authorized workspace."
        if not ProjectDocumentRecorder.is_recordable_document(resolved):
            return False, "File type or credential filename is excluded from text recording."
        return True, ""

    def _next_sequence_no(self, norm_path: str) -> int:
        row = self.db.fetch_one(
            "SELECT COALESCE(MAX(sequence_no), 0) AS max_seq FROM document_text_events WHERE file_path = ?",
            (norm_path,),
        )
        return int(row["max_seq"]) + 1 if row else 1

    def record_text_change(
        self,
        project_id: str,
        file_path: Path | str,
        action: str,
        inserted_text: str = "",
        deleted_text: str = "",
        offset_pos: int = 0,
        editor_name: str = "GDFOEditor",
        session_id: str | None = None,
        is_unsaved: bool = True,
        event_utc: str | None = None,
        dedup_key: str | None = None,
        before_text: str = "",
        after_text: str = "",
        cursor_pos: int = 0,
        selection_start: int = 0,
        selection_end: int = 0,
    ) -> TextChangeEvent | None:
        """Record an exact incremental text edit inside an authorized document."""
        if self._paused:
            return None
        if action not in VALID_TEXT_ACTIONS:
            raise ValueError(f"Unsupported text action: {action}")

        p = Path(file_path)
        ok, reason = self._is_path_authorized(project_id, p)
        if not ok:
            raise PermissionError(reason)

        # Scan text fields for secrets/tokens before storing
        if inserted_text and self.security.scan_text_for_secrets(inserted_text, str(p)):
            raise PermissionError("Inserted text contains a detected secret/token and was blocked.")
        if after_text and self.security.scan_text_for_secrets(after_text, str(p)):
            raise PermissionError("Document content contains a detected secret/token and was blocked.")
        if deleted_text and self.security.scan_text_for_secrets(deleted_text, str(p)):
            deleted_text = "[REDACTED_SECRET]"
        if before_text and self.security.scan_text_for_secrets(before_text, str(p)):
            before_text = "[REDACTED_SECRET]"

        if action != "DOCUMENT_SAVED" and not inserted_text and not deleted_text:
            return None

        if event_utc:
            bundle = format_utc_to_bundle(parse_iso_utc(event_utc))
        else:
            bundle = now_bundle(include_monotonic=False)

        norm_path = str(p.resolve())
        seq_no = self._next_sequence_no(norm_path)
        ev_id = f"TXT-{uuid.uuid4().hex[:12].upper()}"

        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO document_text_events (
                    text_event_id, project_id, session_id, file_path, editor_name,
                    action, offset_pos, inserted_text, deleted_text, is_unsaved,
                    utc_timestamp, ist_timestamp, dedup_key, confidence_status,
                    sequence_no, before_text, after_text, cursor_pos, selection_start, selection_end
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev_id,
                    project_id,
                    session_id,
                    norm_path,
                    editor_name,
                    action,
                    offset_pos,
                    inserted_text,
                    deleted_text,
                    int(is_unsaved),
                    bundle.utc_timestamp,
                    bundle.ist_timestamp,
                    dedup_key,
                    ConfidenceStatus.VERIFIED.value,
                    seq_no,
                    before_text,
                    after_text,
                    cursor_pos,
                    selection_start,
                    selection_end,
                ),
            )
            if cur.rowcount == 0:
                return None

        preview = (inserted_text or deleted_text or f"Saved {p.name}").replace("\n", "\\n")[:60]
        self.evidence_engine.record_event(
            project_id=project_id,
            session_id=session_id,
            event_source=f"Editor:{editor_name}",
            event_type=action,
            confidence=ConfidenceStatus.VERIFIED,
            summary=f"{action} in {p.name}: \"{preview}\"",
            payload={"text_event_id": ev_id, "file_path": norm_path, "is_unsaved": is_unsaved, "sequence_no": seq_no},
            dedup_key=f"TXTEV:{dedup_key or ev_id}",
            attribution_status="ASSIGNED",
            event_utc=bundle.utc_timestamp,
            event_local=bundle.local_timestamp,
            event_ist=bundle.ist_timestamp,
        )
        return TextChangeEvent(
            text_event_id=ev_id,
            project_id=project_id,
            file_path=norm_path,
            editor_name=editor_name,
            action=action,
            offset_pos=offset_pos,
            inserted_text=inserted_text,
            deleted_text=deleted_text,
            is_unsaved=is_unsaved,
            utc_timestamp=bundle.utc_timestamp,
            ist_timestamp=bundle.ist_timestamp,
            sequence_no=seq_no,
            before_text=before_text,
            after_text=after_text,
            cursor_pos=cursor_pos,
            selection_start=selection_start,
            selection_end=selection_end,
        )

    def record_document_diff(
        self,
        project_id: str,
        file_path: Path | str,
        before_text: str,
        after_text: str,
        editor_name: str = "GDFOEditor",
        session_id: str | None = None,
        is_unsaved: bool = True,
        cursor_pos: int = 0,
        selection_start: int = 0,
        selection_end: int = 0,
        action_override: str | None = None,
    ) -> TextChangeEvent | None:
        """Compute exact diff between before_text and after_text and persist full state."""
        action, offset_pos, inserted, deleted = compute_text_diff(before_text, after_text)
        if action_override in VALID_TEXT_ACTIONS:
            action = action_override
        return self.record_text_change(
            project_id=project_id,
            file_path=file_path,
            action=action,
            inserted_text=inserted,
            deleted_text=deleted,
            offset_pos=offset_pos,
            editor_name=editor_name,
            session_id=session_id,
            is_unsaved=is_unsaved,
            before_text=before_text,
            after_text=after_text,
            cursor_pos=cursor_pos,
            selection_start=selection_start,
            selection_end=selection_end,
        )

    def list_recorded_documents(self) -> list[str]:
        """Return distinct document paths with recorded exact text events."""
        rows = self.db.fetch_all(
            "SELECT DISTINCT file_path FROM document_text_events ORDER BY file_path ASC"
        )
        return [str(r["file_path"]) for r in rows]

    def get_document_events(
        self,
        file_path: str | None = None,
        session_id: str | None = None,
        search_query: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return chronologically ordered exact document text events."""
        clauses: list[str] = []
        params: list[Any] = []
        if file_path:
            clauses.append("file_path = ?")
            params.append(file_path)
        if session_id:
            clauses.append("session_id = ?")
            params.append(session_id)
        if search_query:
            q = f"%{search_query}%"
            clauses.append("(inserted_text LIKE ? OR deleted_text LIKE ? OR after_text LIKE ? OR before_text LIKE ?)")
            params.extend([q, q, q, q])
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return self.db.fetch_all(
            f"SELECT * FROM document_text_events {where_sql} ORDER BY sequence_no ASC, utc_timestamp ASC",
            tuple(params),
        )

    def reconstruct_document_state(
        self,
        file_path: str,
        up_to_sequence: int | None = None,
    ) -> tuple[str, bool, str]:
        """Reconstruct document text chronologically without inventing missing history."""
        events = self.get_document_events(file_path=file_path)
        if not events:
            return "", False, "No authorized document text events recorded for this document."

        filtered = [
            e for e in events
            if up_to_sequence is None or int(e.get("sequence_no") or 0) <= up_to_sequence
        ]
        if not filtered:
            return "", False, "No events at or before the selected sequence."

        # If exact after_text was captured on the target event, return it directly
        last_ev = filtered[-1]
        if last_ev.get("after_text"):
            return str(last_ev["after_text"]), True, "Exact reconstructed state (VERIFIED)."

        # Otherwise reconstruct incrementally from offset_pos when possible
        buf = str(filtered[0].get("before_text") or "")
        incomplete = False
        for ev in filtered:
            if ev.get("after_text"):
                buf = str(ev["after_text"])
                continue
            pos = int(ev.get("offset_pos") or 0)
            ins = str(ev.get("inserted_text") or "")
            del_t = str(ev.get("deleted_text") or "")
            if pos > len(buf):
                incomplete = True
                buf = buf + ins
            else:
                buf = buf[:pos] + ins + buf[pos + len(del_t) :]
        note = "Incomplete history: offset gaps detected; partial reconstruction." if incomplete else "Reconstructed from incremental offsets."
        return buf, not incomplete, note

    def export_document_history(self, file_path: str, dest_path: Path | str) -> Path:
        """Export chronological document events and reconstructed text to JSON."""
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        events = self.get_document_events(file_path=file_path)
        text, complete, note = self.reconstruct_document_state(file_path)
        dest.write_text(
            json.dumps(
                {
                    "file_path": file_path,
                    "reconstruction_complete": complete,
                    "note": note,
                    "current_reconstructed_text": text,
                    "events": events,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return dest

    def ingest_editor_stream(self, project_id: str = "GLOBAL", jsonl_path: Path | None = None) -> int:
        """Ingest incremental edits from an explicit JSONL stream."""
        if jsonl_path is None or not jsonl_path.exists():
            return 0
        stream_file = jsonl_path

        count = 0
        for idx, line in enumerate(stream_file.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
                ev = self.record_text_change(
                    project_id=project_id,
                    file_path=Path(str(item["file_path"])),
                    action=str(item.get("action", "TEXT_INSERTED")),
                    inserted_text=str(item.get("inserted_text", "")),
                    deleted_text=str(item.get("deleted_text", "")),
                    offset_pos=int(item.get("offset_pos", 0)),
                    editor_name=str(item.get("editor_name", "IDEExtension")),
                    session_id=item.get("session_id"),
                    is_unsaved=bool(item.get("is_unsaved", True)),
                    event_utc=item.get("utc_timestamp"),
                    dedup_key=f"STREAM:{stream_file.name}:{idx}:{item.get('utc_timestamp', '')}",
                )
                if ev is not None:
                    count += 1
            except Exception:
                continue
        return count
