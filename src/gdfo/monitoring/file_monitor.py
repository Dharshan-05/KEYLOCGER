"""Watchdog-based live file monitoring and file-change investigator."""

from __future__ import annotations

import hashlib
import time
import uuid
from pathlib import Path
from typing import Callable

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from gdfo.core.models import ConfidenceStatus
from gdfo.core.time_utils import now_bundle
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.document_recorder import ProjectDocumentRecorder
from gdfo.monitoring.text_recorder import AuthorizedTextRecorder

IGNORED_PARTS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        "Library",
        "Temp",
        "Logs",
        "DEVELOPMENT_REPORT",
        ".gdfo",
    }
)

SOURCE_EXTS = frozenset({".py", ".cs", ".gd", ".cpp", ".h", ".hpp", ".js", ".ts", ".jsx", ".tsx", ".shader", ".hlsl"})
SCENE_EXTS = frozenset({".unity", ".tscn", ".tres", ".umap", ".uasset", ".prefab"})
ASSET_EXTS = frozenset({".png", ".jpg", ".jpeg", ".wav", ".ogg", ".mp3", ".fbx", ".obj", ".glb", ".gltf", ".ttf"})
CONFIG_EXTS = frozenset({".json", ".toml", ".yaml", ".yml", ".ini", ".godot", ".uproject", ".csproj", ".sln"})
DOC_EXTS = frozenset({".md", ".txt", ".rst"})


def classify_file_category(path: Path) -> str:
    """Classify a file into a forensic development category."""
    ext = path.suffix.lower()
    if ext in SOURCE_EXTS:
        return "SOURCE_CODE"
    if ext in SCENE_EXTS:
        return "SCENE"
    if ext in ASSET_EXTS:
        return "GAME_ASSET"
    if ext in CONFIG_EXTS:
        return "CONFIG"
    if ext in DOC_EXTS:
        return "DOC"
    if ext in {".exe", ".dll", ".apk", ".wasm", ".pck"}:
        return "BUILD_ARTIFACT"
    return "OTHER"


def _compute_file_hash(path: Path) -> tuple[int | None, str | None]:
    """Compute file size and SHA-256 hash safely without executing anything."""
    try:
        if not path.is_file():
            return None, None
        size = path.stat().st_size
        if size > 25 * 1024 * 1024:
            return size, None
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return size, h.hexdigest()
    except OSError:
        return None, None


class _ProjectFileHandler(FileSystemEventHandler):
    """Handles Watchdog events for a single registered game project."""

    def __init__(
        self,
        db: ForensicsDatabase,
        project_id: str,
        project_root: Path,
        get_session_id: Callable[[], str | None],
        on_change_callback: Callable[[str, str], None] | None = None,
        get_active_app: Callable[[], str] | None = None,
        is_content_tracking_allowed: Callable[[str], bool] | None = None,
        text_recorder: AuthorizedTextRecorder | None = None,
    ) -> None:
        super().__init__()
        self.db = db
        self.project_id = project_id
        self.project_root = project_root.resolve()
        self.get_session_id = get_session_id
        self.on_change_callback = on_change_callback
        self.get_active_app = get_active_app
        self.is_content_tracking_allowed = is_content_tracking_allowed
        self.text_recorder = text_recorder
        self.document_recorder = ProjectDocumentRecorder(db)
        self._last_event_mono: dict[tuple[str, str], float] = {}
        self._last_hashes: dict[str, str] = {}

    def _should_ignore(self, path_str: str) -> bool:
        p = Path(path_str)
        name_l = p.name.lower()
        if name_l.startswith("~$") or p.suffix.lower() in {".tmp", ".swp", ".bak", ".pyc"}:
            return True
        try:
            rel = p.resolve().relative_to(self.project_root)
            parts = set(rel.parts)
        except ValueError:
            parts = set(p.parts)
        return bool(parts & IGNORED_PARTS)

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory and not self._should_ignore(event.src_path):
            self._record("CREATED", Path(event.src_path))

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory and not self._should_ignore(event.src_path):
            self._record("MODIFIED", Path(event.src_path))

    def on_deleted(self, event: FileSystemEvent) -> None:
        if not event.is_directory and not self._should_ignore(event.src_path):
            self._record("DELETED", Path(event.src_path))

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory and not self._should_ignore(event.dest_path):
            self._record("RENAMED", Path(event.dest_path), old_path=Path(event.src_path))

    def _record(self, change_type: str, path: Path, old_path: Path | None = None) -> None:
        norm_p = str(path.resolve()) if path.exists() else str(path)
        now_m = time.monotonic()
        dedup_key = (change_type, norm_p)
        if now_m - self._last_event_mono.get(dedup_key, 0.0) < 0.5:
            return
        self._last_event_mono[dedup_key] = now_m

        ts = now_bundle(include_monotonic=False)
        change_id = f"FCH-{uuid.uuid4().hex[:12].upper()}"
        category = classify_file_category(path)
        size_bytes, sha256 = (None, None) if change_type == "DELETED" else _compute_file_hash(path)

        if change_type == "MODIFIED" and sha256 is not None:
            if self._last_hashes.get(norm_p) == sha256:
                # Unchanged file content: do not count as modified
                return
            self._last_hashes[norm_p] = sha256
        elif change_type == "CREATED" and sha256 is not None:
            self._last_hashes[norm_p] = sha256
        elif change_type == "DELETED":
            self._last_hashes.pop(norm_p, None)

        session_id = self.get_session_id()

        self.db.execute(
            """
            INSERT INTO file_changes (
                change_id, project_id, session_id, utc_timestamp, ist_timestamp,
                change_type, file_path, old_path, file_category, size_bytes,
                sha256, confidence_status, is_demo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                change_id,
                self.project_id,
                session_id,
                ts.utc_timestamp,
                ts.ist_timestamp,
                change_type,
                str(path),
                str(old_path) if old_path else None,
                category,
                size_bytes,
                sha256,
                ConfidenceStatus.VERIFIED.value,
            ),
        )
        self.db.insert_event(
            event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
            project_id=self.project_id,
            session_id=session_id,
            utc_timestamp=ts.utc_timestamp,
            local_timestamp=ts.local_timestamp,
            ist_timestamp=ts.ist_timestamp,
            event_source="FileMonitor",
            event_type=f"FILE_{change_type}",
            confidence_status=ConfidenceStatus.VERIFIED.value,
            summary=f"{change_type} {category}: {path.name}",
            payload={"file_path": str(path), "category": category, "sha256": sha256},
        )
        if change_type in ("CREATED", "MODIFIED"):
            active_app = self.get_active_app() if self.get_active_app else "Unknown"
            content_allowed = (
                True
                if self.is_content_tracking_allowed is None
                else bool(self.is_content_tracking_allowed(active_app))
            )
            if content_allowed:
                prev_row = self.db.fetch_one(
                    """
                    SELECT content_text FROM document_snapshots
                    WHERE project_id = ? AND file_path = ?
                    ORDER BY version DESC LIMIT 1
                    """,
                    (self.project_id, norm_p),
                )
                prev_text = str(prev_row["content_text"]) if prev_row else ""
                snap = self.document_recorder.record_file_snapshot(
                    project_id=self.project_id,
                    file_path=path,
                    session_id=session_id,
                    change_type=change_type,
                )
                if snap is not None and self.text_recorder is not None:
                    snap_row = self.db.fetch_one(
                        "SELECT content_text FROM document_snapshots WHERE snapshot_id = ?",
                        (snap.snapshot_id,),
                    )
                    if snap_row is not None:
                        new_text = str(snap_row["content_text"])
                        self.text_recorder.record_document_diff(
                            project_id=self.project_id,
                            file_path=path,
                            before_text=prev_text,
                            after_text=new_text,
                            editor_name=active_app or "WatchedFolder",
                            session_id=session_id,
                            is_unsaved=False,
                        )
        if self.on_change_callback:
            self.on_change_callback(self.project_id, str(path))


class LiveFileMonitor:
    """Manages Watchdog observers across multiple game projects."""

    def __init__(
        self,
        db: ForensicsDatabase,
        get_session_id: Callable[[], str | None],
        on_change_callback: Callable[[str, str], None] | None = None,
        get_active_app: Callable[[], str] | None = None,
        is_content_tracking_allowed: Callable[[str], bool] | None = None,
        text_recorder: AuthorizedTextRecorder | None = None,
    ) -> None:
        self.db = db
        self.get_session_id = get_session_id
        self.on_change_callback = on_change_callback
        self.get_active_app = get_active_app
        self.is_content_tracking_allowed = is_content_tracking_allowed
        self.text_recorder = text_recorder
        self._observer: Observer | None = None
        self._watched_projects: dict[str, Path] = {}

    def watch_project(self, project_id: str, root_path: Path | str) -> None:
        """Register a project directory to be watched when running."""
        self._watched_projects[project_id] = Path(root_path).resolve()

    def start(self) -> None:
        """Start the Watchdog observer thread."""
        if self._observer is not None:
            return
        observer = Observer()
        for pid, root in self._watched_projects.items():
            if root.exists() and root.is_dir():
                handler = _ProjectFileHandler(
                    db=self.db,
                    project_id=pid,
                    project_root=root,
                    get_session_id=self.get_session_id,
                    on_change_callback=self.on_change_callback,
                    get_active_app=self.get_active_app,
                    is_content_tracking_allowed=self.is_content_tracking_allowed,
                    text_recorder=self.text_recorder,
                )
                observer.schedule(handler, str(root), recursive=True)
        observer.start()
        self._observer = observer

    def stop(self) -> None:
        """Stop the Watchdog observer cleanly."""
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=3.0)
            self._observer = None

    @property
    def is_running(self) -> bool:
        return self._observer is not None and self._observer.is_alive()
