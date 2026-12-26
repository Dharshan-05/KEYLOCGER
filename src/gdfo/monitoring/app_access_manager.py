"""Application Access Manager for GDFO v0.3.

Discovers Windows applications, validates executable identities, manages
explicit per-application, per-capability authorizations, and records
auditable permission/monitoring events.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import plistlib
import sqlite3
import sys
import threading
import uuid
from pathlib import Path
from typing import Any

import psutil

from gdfo.core.models import ConfidenceStatus
from gdfo.core.security import SecurityPrivacyManager
from gdfo.core.time_utils import now_bundle
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.software_catalog import SOFTWARE_CATALOG, lookup_software_catalog

PERMISSION_ACTIVITY = "ACTIVITY_MONITORING"
PERMISSION_KEYBOARD = "KEYBOARD_METADATA"
PERMISSION_EXACT_TEXT = "EXACT_DOCUMENT_TEXT"
PERMISSION_FILE = "FILE_ACTIVITY"

PERMISSION_TYPES: tuple[str, ...] = (
    PERMISSION_ACTIVITY,
    PERMISSION_KEYBOARD,
    PERMISSION_EXACT_TEXT,
    PERMISSION_FILE,
)

# Applications with explicit document/workspace integration support
EXACT_TEXT_SUPPORTED_EXES: frozenset[str] = frozenset(
    {
        "code.exe",
        "cursor.exe",
        "antigravity.exe",
        "antigravity-x64.exe",
        "antigravity ide.exe",
        "notepad.exe",
        "notepad++.exe",
        "devenv.exe",
        "pycharm64.exe",
        "idea64.exe",
        "sublime_text.exe",
        "gdfo.exe",
    }
)

MAX_EXE_HASH_BYTES = 256 * 1024 * 1024  # 256 MB cap for executable SHA-256

_SENSITIVE_APPS_WIN32: frozenset[str] = frozenset(
    {"1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe"}
)
_SENSITIVE_APPS_DARWIN: frozenset[str] = frozenset(
    {"1password", "1password 7", "1password 8", "bitwarden", "keepassxc"}
)
_SENSITIVE_APPS_LINUX: frozenset[str] = frozenset(
    {"1password", "bitwarden", "keepassxc", "keepass"}
)
_SENSITIVE_BUNDLE_PREFIXES_DARWIN: tuple[str, ...] = (
    "com.1password.",
    "com.bitwarden.",
    "org.keepassxc.",
)


def get_sensitive_apps_for_platform() -> frozenset[str]:
    """Return the sensitive-app exclusion set for the current platform."""
    if sys.platform == "win32":
        return _SENSITIVE_APPS_WIN32
    if sys.platform == "darwin":
        return _SENSITIVE_APPS_DARWIN
    return _SENSITIVE_APPS_LINUX


def is_sensitive_app(name: str, exe_path: str | None = None) -> bool:
    """Return True if the app name, executable basename, or macOS bundle ID is sensitive."""
    norm_name = (name or "").strip().lower()
    norm_path = (exe_path or "").strip().lower()
    base = Path(exe_path).name.strip().lower() if exe_path else ""

    if sys.platform == "win32":
        stripped_set = {s.removesuffix(".exe") for s in _SENSITIVE_APPS_WIN32}
        if norm_name in _SENSITIVE_APPS_WIN32 or base in _SENSITIVE_APPS_WIN32:
            return True
        if norm_name and norm_name.removesuffix(".exe") in stripped_set:
            return True
        if base and base.removesuffix(".exe") in stripped_set:
            return True
        return False

    if sys.platform == "darwin":
        if any(norm_name.startswith(p) or p in norm_path for p in _SENSITIVE_BUNDLE_PREFIXES_DARWIN):
            return True
        candidates = {c for c in (norm_name, base) if c}
        for c in list(candidates):
            if c.endswith(".app"):
                candidates.add(c[:-4])
        return any(c in _SENSITIVE_APPS_DARWIN for c in candidates)

    return norm_name in _SENSITIVE_APPS_LINUX or base in _SENSITIVE_APPS_LINUX


def _is_temp_or_uninstaller(
    name: str,
    path: str | None = None,
    *,
    check_temp_dir: bool = True,
) -> bool:
    """Return True for temporary, partial, or uninstaller artifacts excluded from discovery/reports."""
    base = (Path(name).name if name else "").strip().lower()
    if not base and path:
        base = Path(path).name.strip().lower()
    if base.startswith(("_unins", "unins", "~")) or base.endswith((".tmp", ".temp", ".part")):
        return True
    if check_temp_dir and path:
        norm_p = str(path).replace("/", "\\").lower()
        for env_var in ("TEMP", "TMP"):
            temp_dir = (os.environ.get(env_var) or "").replace("/", "\\").lower().rstrip("\\")
            if temp_dir and (norm_p == temp_dir or norm_p.startswith(temp_dir + "\\")):
                return True
        if "\\windows\\temp\\" in norm_p or norm_p.endswith("\\windows\\temp"):
            return True
    return False
logger = logging.getLogger(__name__)


def compute_executable_identity(exe_path: Path | str) -> str:
    """Compute SHA-256 hash of an executable file safely; returns '' if unreadable."""
    try:
        p = Path(exe_path)
        if not p.is_file() or p.stat().st_size > MAX_EXE_HASH_BYTES:
            return ""
        h = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def get_windows_publisher(exe_path: Path | str) -> str:
    """Read CompanyName/Publisher from Windows PE version info if available."""
    if sys.platform != "win32":
        return "UNKNOWN"
    try:
        import ctypes

        p = str(Path(exe_path))
        if not Path(p).is_file():
            return "UNKNOWN"
        version = ctypes.windll.version
        size = version.GetFileVersionInfoSizeW(p, None)
        if not size:
            return "UNKNOWN"
        buf = ctypes.create_string_buffer(size)
        if not version.GetFileVersionInfoW(p, None, size, buf):
            return "UNKNOWN"

        # Query translation table first
        lang_ptr = ctypes.c_void_p()
        lang_len = ctypes.c_uint()
        subblocks: list[str] = []
        if version.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(lang_ptr), ctypes.byref(lang_len)):
            if lang_len.value >= 4 and lang_ptr.value:
                arr = (ctypes.c_uint16 * 2).from_address(lang_ptr.value)
                subblocks.append(f"\\StringFileInfo\\{arr[0]:04x}{arr[1]:04x}\\CompanyName")
        subblocks.extend(
            [
                "\\StringFileInfo\\040904b0\\CompanyName",
                "\\StringFileInfo\\040904e4\\CompanyName",
            ]
        )
        for sub in subblocks:
            val_ptr = ctypes.c_void_p()
            val_len = ctypes.c_uint()
            if version.VerQueryValueW(buf, sub, ctypes.byref(val_ptr), ctypes.byref(val_len)):
                if val_ptr.value and val_len.value > 0:
                    text = ctypes.wstring_at(val_ptr.value).strip()
                    if text:
                        return text
    except Exception:
        return "UNKNOWN"
    return "UNKNOWN"


def _find_macos_app_bundle(exe_path: Path) -> Path | None:
    """Locate the enclosing .app bundle directory for a macOS binary path."""
    if exe_path.suffix == ".app":
        return exe_path
    for parent in exe_path.parents:
        if parent.suffix == ".app":
            return parent
    return None


def get_executable_identity(
    path_or_pid: Path | str | int,
    *,
    pid: int | None = None,
) -> dict[str, Any]:
    """Return OS-aware executable identity metadata without failing on missing files."""
    exe_path = ""
    eff_pid = pid
    if isinstance(path_or_pid, int) and not isinstance(path_or_pid, bool):
        eff_pid = path_or_pid
        try:
            exe_path = psutil.Process(eff_pid).exe() or ""
        except Exception:
            exe_path = ""
    elif path_or_pid:
        exe_path = str(path_or_pid)

    sha256 = compute_executable_identity(exe_path) if exe_path else ""

    if sys.platform == "win32":
        publisher = get_windows_publisher(exe_path) if exe_path else "UNKNOWN"
        app_name = Path(exe_path).stem if exe_path else ""
        return {
            "app_name": app_name,
            "executable_path": exe_path,
            "sha256": sha256,
            "publisher": publisher,
            "file_version": "",
            "product_name": "",
            "company_name": publisher,
            "bundle_id": "",
        }

    if sys.platform == "darwin":
        bundle_id = ""
        app_name = Path(exe_path).name if exe_path else ""
        if exe_path:
            bundle = _find_macos_app_bundle(Path(exe_path))
            if bundle is not None:
                info_plist = bundle / "Contents" / "Info.plist"
                try:
                    with info_plist.open("rb") as fh:
                        plist_data = plistlib.load(fh)
                    if isinstance(plist_data, dict):
                        bundle_id = str(plist_data.get("CFBundleIdentifier") or "")
                        bundle_name = str(plist_data.get("CFBundleName") or "")
                        if bundle_name:
                            app_name = bundle_name
                except (OSError, plistlib.InvalidFileException, ValueError):
                    pass
        return {
            "app_name": app_name,
            "executable_path": exe_path,
            "sha256": sha256,
            "publisher": "UNKNOWN",
            "file_version": "",
            "product_name": app_name,
            "company_name": "UNKNOWN",
            "bundle_id": bundle_id,
        }

    # Linux / other POSIX
    comm_name = ""
    if eff_pid is not None and eff_pid > 0:
        try:
            comm_name = Path(f"/proc/{eff_pid}/comm").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            pass
        if not exe_path:
            try:
                exe_path = os.readlink(f"/proc/{eff_pid}/exe")
                sha256 = compute_executable_identity(exe_path) if exe_path else ""
            except OSError:
                pass
    app_name = comm_name or (Path(exe_path).name if exe_path else "")
    return {
        "app_name": app_name,
        "executable_path": exe_path,
        "sha256": sha256,
        "publisher": "UNKNOWN",
        "file_version": "",
        "product_name": app_name,
        "company_name": "UNKNOWN",
        "bundle_id": "",
    }


def detect_integration_capabilities(exe_name: str, exe_path: str = "") -> dict[str, Any]:
    """Return supported monitoring capabilities and exact-text integration status."""
    low = exe_name.strip().lower()
    exact_supported = low in EXACT_TEXT_SUPPORTED_EXES
    cat = lookup_software_catalog(exe_name)
    return {
        PERMISSION_ACTIVITY: True,
        PERMISSION_KEYBOARD: True,
        PERMISSION_FILE: True,
        PERMISSION_EXACT_TEXT: exact_supported,
        "category": cat.category if cat else "Other",
        "exact_text_reason": (
            "Supported via authorized workspace/document integration."
            if exact_supported
            else "Exact Text Recording: Integration unavailable."
        ),
    }


def _canonical_exe_path(exe_path: str | Path, exe_name: str) -> str:
    if exe_path:
        try:
            return str(Path(exe_path).resolve())
        except OSError:
            return str(exe_path)
    return f"unresolved://{exe_name.strip().lower()}"


class ApplicationAccessManager:
    """Manages application discovery, identity validation, and explicit per-capability authorization."""

    def __init__(
        self,
        db: ForensicsDatabase,
        security: SecurityPrivacyManager | None = None,
    ) -> None:
        self.db = db
        self.security = security or SecurityPrivacyManager()
        self._lock = threading.Lock()

    def _is_excluded(self, exe_name: str, exe_path: str | None = None) -> bool:
        low = exe_name.strip().lower()
        if low in {e.strip().lower() for e in self.security.excluded_apps}:
            return True
        if sys.platform != "win32":
            return is_sensitive_app(exe_name, exe_path)
        return False

    def _ensure_default_permissions(self, application_id: str) -> None:
        for perm in PERMISSION_TYPES:
            existing = self.db.fetch_one(
                "SELECT authorization_id FROM application_authorizations WHERE application_id = ? AND permission_type = ?",
                (application_id, perm),
            )
            if existing is None:
                self.db.execute(
                    """
                    INSERT INTO application_authorizations (
                        authorization_id, application_id, permission_type,
                        enabled, authorized_at, revoked_at, configuration_version
                    ) VALUES (?, ?, ?, 0, NULL, NULL, 1)
                    """,
                    (f"AUTH-{uuid.uuid4().hex[:12].upper()}", application_id, perm),
                )

    def _upsert_discovered_app(
        self,
        app_name: str,
        exe_name: str,
        exe_path: str,
        is_running: bool = False,
        pid: int | None = None,
        publisher: str | None = None,
        file_identity: str | None = None,
        *,
        skip_temp_dir: bool = True,
    ) -> dict[str, Any] | None:
        if not exe_name or self._is_excluded(exe_name, exe_path):
            return None
        if _is_temp_or_uninstaller(exe_name, exe_path, check_temp_dir=skip_temp_dir):
            return None
        canon_path = _canonical_exe_path(exe_path, exe_name)
        ts = now_bundle(include_monotonic=False).utc_timestamp
        caps = detect_integration_capabilities(exe_name, canon_path)
        cat = lookup_software_catalog(exe_name)
        resolved_name = (
            cat.display_name
            if cat and app_name.strip().lower() in {exe_name.strip().lower(), Path(exe_name).stem.lower()}
            else app_name
        )

        with self._lock:
            row = self.db.fetch_one(
                "SELECT * FROM application_registry WHERE LOWER(executable_path) = LOWER(?)",
                (canon_path,),
            )
            if row is not None:
                app_id = str(row["application_id"])
                pub = publisher or str(row["publisher"] or "UNKNOWN")
                if pub == "UNKNOWN" and exe_path and sys.platform == "win32":
                    pub = get_windows_publisher(exe_path)
                fid = file_identity or str(row["file_identity"] or "")
                if not fid and exe_path:
                    fid = compute_executable_identity(exe_path)
                self.db.execute(
                    """
                    UPDATE application_registry
                    SET is_running = ?, last_pid = ?, publisher = ?, file_identity = ?,
                        integration_capabilities_json = ?, last_seen_at = ?
                    WHERE application_id = ?
                    """,
                    (
                        1 if is_running else 0,
                        pid,
                        pub,
                        fid,
                        json.dumps(caps),
                        ts,
                        app_id,
                    ),
                )
                self._ensure_default_permissions(app_id)
                return self.get_application(app_id)

            app_id = f"APPREG-{uuid.uuid4().hex[:12].upper()}"
            if publisher:
                pub = publisher
            elif exe_path and sys.platform == "win32":
                pub = get_windows_publisher(exe_path)
            else:
                pub = "UNKNOWN"
            fid = file_identity if file_identity is not None else (compute_executable_identity(exe_path) if exe_path else "")

            self.db.execute(
                """
                INSERT OR IGNORE INTO application_registry (
                    application_id, application_name, executable_name, executable_path,
                    publisher, file_identity, is_running, last_pid,
                    integration_capabilities_json, status, discovered_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'DISCOVERED', ?, ?)
                """,
                (
                    app_id,
                    resolved_name,
                    exe_name,
                    canon_path,
                    pub,
                    fid,
                    1 if is_running else 0,
                    pid,
                    json.dumps(caps),
                    ts,
                    ts,
                ),
            )
            self._ensure_default_permissions(app_id)
            return self.get_application(app_id)

    def _scan_installed_start_menu_exes(self, limit: int = 200) -> list[tuple[str, str]]:
        """Discover installed desktop apps from common Windows program folders safely."""
        found: list[tuple[str, str]] = []
        if sys.platform != "win32":
            return found
        roots = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
            Path(os.environ.get("ProgramFiles", "C:/Program Files")),
            Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")),
        ]
        for root in roots:
            if not root.exists():
                continue
            try:
                for sub in root.iterdir():
                    if len(found) >= limit:
                        return found
                    if sub.is_dir():
                        for exe in sub.glob("*.exe"):
                            if "unins" in exe.name.lower() or "setup" in exe.name.lower():
                                continue
                            found.append((exe.stem, str(exe)))
                            if len(found) >= limit:
                                return found
            except OSError:
                continue
        return found

    def discover_applications(
        self,
        include_running: bool = True,
        include_installed: bool = True,
    ) -> list[dict[str, Any]]:
        """Discover running, previously observed, and installed applications (never auto-authorizes)."""
        self.db.execute("UPDATE application_registry SET is_running = 0, last_pid = NULL")

        if include_running:
            try:
                for proc in psutil.process_iter(["pid", "name", "exe"]):
                    info = proc.info
                    pname = str(info.get("name") or "").strip()
                    pexe = str(info.get("exe") or "").strip()
                    pid = info.get("pid")
                    if not pname:
                        continue
                    self._upsert_discovered_app(
                        app_name=Path(pname).stem,
                        exe_name=pname,
                        exe_path=pexe,
                        is_running=True,
                        pid=int(pid) if pid is not None else None,
                    )
            except Exception:
                pass

        # Also include previously observed apps from application_usage
        try:
            obs_rows = self.db.fetch_all(
                "SELECT DISTINCT app_name, COALESCE(exe_path, '') AS exe_path FROM application_usage WHERE app_name IS NOT NULL"
            )
            for r in obs_rows:
                aname = str(r["app_name"]).strip()
                aexe = str(r["exe_path"] or "").strip()
                if aname:
                    self._upsert_discovered_app(
                        app_name=Path(aname).stem,
                        exe_name=aname,
                        exe_path=aexe,
                        is_running=False,
                        pid=None,
                    )
        except Exception:
            pass

        if include_installed:
            for stem, pexe in self._scan_installed_start_menu_exes():
                self._upsert_discovered_app(
                    app_name=stem,
                    exe_name=Path(pexe).name,
                    exe_path=pexe,
                    is_running=False,
                    pid=None,
                )

        return self.list_applications()

    def register_manual_executable(self, exe_path: Path | str) -> dict[str, Any]:
        """Validate and register an executable path manually, preventing duplicates."""
        p = Path(exe_path)
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"Executable does not exist: {exe_path}")
        resolved = p.resolve()
        if self._is_excluded(resolved.name):
            raise ValueError(f"Executable is excluded by privacy policy: {resolved.name}")
        app = self._upsert_discovered_app(
            app_name=resolved.stem,
            exe_name=resolved.name,
            exe_path=str(resolved),
            is_running=False,
            pid=None,
            skip_temp_dir=False,
        )
        if app is None:
            raise ValueError(f"Could not register executable: {resolved}")
        return app

    def remove_application(self, application_id: str) -> None:
        """Remove an application entry and its authorization records."""
        self.db.execute("DELETE FROM application_registry WHERE application_id = ?", (application_id,))

    def get_application(self, application_id: str) -> dict[str, Any] | None:
        row = self.db.fetch_one(
            "SELECT * FROM application_registry WHERE application_id = ?",
            (application_id,),
        )
        if row is None:
            return None
        return self._hydrate_app(row)

    def _hydrate_app(self, row: dict[str, Any]) -> dict[str, Any]:
        app_id = str(row["application_id"])
        perm_rows = self.db.fetch_all(
            "SELECT * FROM application_authorizations WHERE application_id = ?",
            (app_id,),
        )
        perms: dict[str, bool] = {p: False for p in PERMISSION_TYPES}
        perm_meta: dict[str, dict[str, Any]] = {}
        for pr in perm_rows:
            pt = str(pr["permission_type"])
            perms[pt] = bool(pr["enabled"])
            perm_meta[pt] = {
                "enabled": bool(pr["enabled"]),
                "authorized_at": pr["authorized_at"],
                "revoked_at": pr["revoked_at"],
                "configuration_version": int(pr["configuration_version"]),
            }
        try:
            caps = json.loads(str(row.get("integration_capabilities_json") or "{}"))
        except json.JSONDecodeError:
            caps = detect_integration_capabilities(str(row["executable_name"]), str(row["executable_path"]))

        out = dict(row)
        out["permissions"] = perms
        out["permission_details"] = perm_meta
        out["capabilities"] = caps
        return out

    def list_applications(self) -> list[dict[str, Any]]:
        rows = self.db.fetch_all(
            "SELECT * FROM application_registry ORDER BY is_running DESC, LOWER(application_name) ASC"
        )
        return [
            self._hydrate_app(r)
            for r in rows
            if not _is_temp_or_uninstaller(
                str(r.get("executable_name") or ""),
                str(r.get("executable_path") or ""),
                check_temp_dir=False,
            )
        ]

    def set_permissions(
        self,
        application_id: str,
        permissions: dict[str, bool],
    ) -> dict[str, Any]:
        """Explicitly set per-capability permissions for an application with audit logging."""
        app = self.get_application(application_id)
        if app is None:
            raise ValueError(f"Unknown application_id: {application_id}")

        caps = app["capabilities"]
        ts = now_bundle(include_monotonic=False)
        self._ensure_default_permissions(application_id)

        for perm in PERMISSION_TYPES:
            if perm not in permissions:
                continue
            desired = bool(permissions[perm])
            if perm == PERMISSION_EXACT_TEXT and desired and not bool(caps.get(PERMISSION_EXACT_TEXT, False)):
                desired = False

            cur = self.db.fetch_one(
                "SELECT enabled, configuration_version FROM application_authorizations WHERE application_id = ? AND permission_type = ?",
                (application_id, perm),
            )
            cur_ver = int(cur["configuration_version"]) if cur else 0
            new_ver = cur_ver + 1
            auth_ts = ts.utc_timestamp if desired else None
            rev_ts = None if desired else ts.utc_timestamp
            self.db.execute(
                """
                UPDATE application_authorizations
                SET enabled = ?, authorized_at = COALESCE(?, authorized_at),
                    revoked_at = ?, configuration_version = ?
                WHERE application_id = ? AND permission_type = ?
                """,
                (1 if desired else 0, auth_ts, rev_ts, new_ver, application_id, perm),
            )

        updated = self.get_application(application_id)
        assert updated is not None
        any_enabled = any(updated["permissions"].values())
        new_status = "AUTHORIZED" if any_enabled else "REVOKED"
        self.db.execute(
            "UPDATE application_registry SET status = ? WHERE application_id = ?",
            (new_status, application_id),
        )
        self.record_app_event(
            application_id=application_id,
            event_type="PERMISSION_AUTHORIZED" if any_enabled else "PERMISSION_REVOKED",
            metadata={"permissions": updated["permissions"], "status": new_status},
        )
        self.db.insert_event(
            event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
            project_id="GLOBAL",
            session_id=None,
            utc_timestamp=ts.utc_timestamp,
            local_timestamp=ts.local_timestamp,
            ist_timestamp=ts.ist_timestamp,
            event_source="AppAccessManager",
            event_type="APP_PERMISSION_UPDATED",
            confidence_status=ConfidenceStatus.VERIFIED.value,
            summary=f"{updated['executable_name']}: status={new_status}",
            payload={"application_id": application_id, "permissions": updated["permissions"]},
        )
        return self.get_application(application_id) or updated

    def pause_application(self, application_id: str) -> None:
        self.db.execute(
            "UPDATE application_registry SET status = 'PAUSED' WHERE application_id = ?",
            (application_id,),
        )
        self.record_app_event(application_id, "APP_MONITORING_PAUSED")

    def resume_application(self, application_id: str) -> None:
        app = self.get_application(application_id)
        if app is None:
            return
        new_status = "AUTHORIZED" if any(app["permissions"].values()) else "DISCOVERED"
        self.db.execute(
            "UPDATE application_registry SET status = ? WHERE application_id = ?",
            (new_status, application_id),
        )
        self.record_app_event(application_id, "APP_MONITORING_RESUMED")

    def revoke_application(self, application_id: str) -> dict[str, Any]:
        return self.set_permissions(application_id, {p: False for p in PERMISSION_TYPES})

    def authorize_all_applications(self, include_exact_text: bool = True) -> int:
        """Explicitly authorize all discovered non-excluded applications for supported capabilities."""
        count = 0
        for app in self.list_applications():
            exe_name = str(app.get("executable_name") or "")
            if not exe_name or self._is_excluded(exe_name):
                continue
            caps = app.get("capabilities") or {}
            perms = {
                PERMISSION_ACTIVITY: True,
                PERMISSION_KEYBOARD: True,
                PERMISSION_FILE: True,
                PERMISSION_EXACT_TEXT: bool(include_exact_text and caps.get(PERMISSION_EXACT_TEXT, False)),
            }
            self.set_permissions(str(app["application_id"]), perms)
            count += 1
        return count

    def authorize_catalog_apps(self) -> int:
        """Auto-authorize all discovered non-excluded apps from the 24-category master catalog."""
        return self.authorize_selected_apps(list(SOFTWARE_CATALOG.keys()))

    def revoke_all_applications(self) -> int:
        """Revoke all currently authorized or paused applications."""
        count = 0
        for app in self.list_applications():
            if app["status"] != "REVOKED":
                self.revoke_application(str(app["application_id"]))
                count += 1
        return count

    def authorize_selected_apps(self, exe_names: list[str]) -> int:
        """Auto-authorize discovered apps matching exe_names (respects explicit REVOKED/PAUSED)."""
        targets = {n.strip().lower() for n in exe_names if n.strip()}
        if not targets:
            return 0
        count = 0
        for app in self.list_applications():
            exe_name = str(app.get("executable_name") or "")
            if not exe_name or self._is_excluded(exe_name):
                continue
            if exe_name.strip().lower() not in targets:
                continue
            if app.get("status") != "DISCOVERED":
                continue
            caps = app.get("capabilities") or {}
            perms = {
                PERMISSION_ACTIVITY: True,
                PERMISSION_KEYBOARD: True,
                PERMISSION_FILE: True,
                PERMISSION_EXACT_TEXT: bool(caps.get(PERMISSION_EXACT_TEXT, False)),
            }
            self.set_permissions(str(app["application_id"]), perms)
            count += 1
        return count

    def authorize_catalog_apps(self) -> int:
        """Auto-authorize all discovered non-excluded apps from the 24-category master catalog."""
        return self.authorize_selected_apps(list(SOFTWARE_CATALOG.keys()))

    def record_app_event(
        self,
        application_id: str,
        event_type: str,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        ev_id = f"APPEVT-{uuid.uuid4().hex[:12].upper()}"
        ts = now_bundle(include_monotonic=False).utc_timestamp
        if (
            self.db.fetch_one(
                "SELECT 1 FROM application_registry WHERE application_id = ?",
                (application_id,),
            )
            is None
        ):
            logger.debug(
                "Skipping application event %s: application_id %s not in registry",
                event_type,
                application_id,
            )
            return ""
        eff_session_id = session_id
        if eff_session_id is not None and (
            self.db.fetch_one(
                "SELECT 1 FROM sessions WHERE session_id = ?",
                (eff_session_id,),
            )
            is None
        ):
            eff_session_id = None
        try:
            self.db.execute(
                """
                INSERT INTO application_monitoring_events (
                    event_id, application_id, session_id, event_type, timestamp, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ev_id, application_id, eff_session_id, event_type, ts, json.dumps(metadata or {})),
            )
        except sqlite3.IntegrityError as exc:
            logger.debug(
                "Could not record application event %s for %s: %s",
                event_type,
                application_id,
                exc,
            )
            return ""
        return ev_id

    def _find_app_by_name_or_path(self, app_name: str, exe_path: str = "") -> dict[str, Any] | None:
        if exe_path:
            canon = _canonical_exe_path(exe_path, app_name)
            row = self.db.fetch_one(
                "SELECT * FROM application_registry WHERE LOWER(executable_path) = LOWER(?)",
                (canon,),
            )
            # Never fall back to executable_name when exe_path is known:
            # prevents transferring authorization to a different binary with the same filename.
            return self._hydrate_app(row) if row is not None else None
        row = self.db.fetch_one(
            "SELECT * FROM application_registry WHERE LOWER(executable_name) = LOWER(?) AND executable_path LIKE 'unresolved://%' LIMIT 1",
            (app_name.strip(),),
        )
        return self._hydrate_app(row) if row is not None else None

    def verify_executable_identity(self, application_id: str, exe_path: str | Path) -> bool:
        """Verify on-disk executable SHA-256 matches stored file_identity; revokes on mismatch."""
        app = self.get_application(application_id)
        if app is None:
            return False
        stored_id = str(app.get("file_identity") or "")
        if not stored_id or not exe_path:
            return bool(stored_id)
        actual_id = compute_executable_identity(exe_path)
        if actual_id != stored_id:
            ts = now_bundle(include_monotonic=False)
            self.db.execute(
                "UPDATE application_registry SET status = 'REVOKED' WHERE application_id = ?",
                (application_id,),
            )
            self.db.execute(
                "UPDATE application_authorizations SET enabled = 0, revoked_at = ? WHERE application_id = ?",
                (ts.utc_timestamp, application_id),
            )
            self.record_app_event(
                application_id,
                "IDENTITY_MISMATCH_REVOKED",
                metadata={"expected_sha256": stored_id, "actual_sha256": actual_id, "exe_path": str(exe_path)},
            )
            self.db.insert_event(
                event_id=f"EVT-{uuid.uuid4().hex[:12].upper()}",
                project_id="GLOBAL",
                session_id=None,
                utc_timestamp=ts.utc_timestamp,
                local_timestamp=ts.local_timestamp,
                ist_timestamp=ts.ist_timestamp,
                event_source="AppAccessManager",
                event_type="IDENTITY_MISMATCH_REVOKED",
                confidence_status=ConfidenceStatus.VERIFIED.value,
                summary=f"Revoked {app['executable_name']} due to executable identity mismatch.",
                payload={"application_id": application_id},
            )
            return False
        return True

    def is_permission_enabled(self, app_name: str, permission_type: str, exe_path: str = "") -> bool | None:
        """Return True/False if registered & configured, or None if not registered/still DISCOVERED."""
        app = self._find_app_by_name_or_path(app_name, exe_path)
        if app is None:
            return None
        status = str(app["status"])
        if status == "DISCOVERED":
            return None
        if status in ("PAUSED", "REVOKED"):
            return False
        if exe_path and not self.verify_executable_identity(str(app["application_id"]), exe_path):
            return False
        return bool(app["permissions"].get(permission_type, False))

    def touch_application_activity(
        self,
        app_name: str,
        exe_path: str = "",
        pid: int | None = None,
        session_id: str | None = None,
    ) -> str | None:
        """Update last_seen_at / last_monitored_at for an observed foreground app."""
        app = self._find_app_by_name_or_path(app_name, exe_path)
        if app is None or self.db.fetch_one(
            "SELECT 1 FROM application_registry WHERE application_id = ?",
            (str(app["application_id"]),),
        ) is None:
            app = self._upsert_discovered_app(
                app_name=Path(app_name).stem,
                exe_name=Path(app_name).name or app_name,
                exe_path=exe_path,
                is_running=True,
                pid=pid,
                skip_temp_dir=(app is None),
            )
        if app is None:
            return None
        app_id = str(app["application_id"])
        ts = now_bundle(include_monotonic=False).utc_timestamp
        identity_ok = True
        if exe_path and app["status"] in ("AUTHORIZED", "MONITORING"):
            identity_ok = self.verify_executable_identity(app_id, exe_path)
        if identity_ok and app["status"] in ("AUTHORIZED", "MONITORING") and app["permissions"].get(PERMISSION_ACTIVITY):
            self.db.execute(
                "UPDATE application_registry SET last_seen_at = ?, last_monitored_at = ?, is_running = 1, last_pid = ? WHERE application_id = ?",
                (ts, ts, pid, app_id),
            )
            self.record_app_event(app_id, "APP_ACTIVITY_OBSERVED", session_id=session_id, metadata={"pid": pid})
        else:
            self.db.execute(
                "UPDATE application_registry SET last_seen_at = ?, is_running = 1, last_pid = ? WHERE application_id = ?",
                (ts, pid, app_id),
            )
        return app_id

    def get_authorization_history(self, application_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        if application_id:
            return self.db.fetch_all(
                """
                SELECT e.*, r.application_name, r.executable_name
                FROM application_monitoring_events e
                JOIN application_registry r ON r.application_id = e.application_id
                WHERE e.application_id = ?
                ORDER BY e.timestamp DESC LIMIT ?
                """,
                (application_id, limit),
            )
        return self.db.fetch_all(
            """
            SELECT e.*, r.application_name, r.executable_name
            FROM application_monitoring_events e
            JOIN application_registry r ON r.application_id = e.application_id
            ORDER BY e.timestamp DESC LIMIT ?
            """,
            (limit,),
        )
