"""Shared normalized forensic report data model, duration math, and reconciliation."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from gdfo.core.time_utils import parse_iso_utc


class EvidenceAvailability(str, Enum):
    """Distinguishes true verified zero from missing/disabled integrations."""

    EVIDENCE_AVAILABLE = "EVIDENCE AVAILABLE"
    VERIFIED_ZERO = "VERIFIED ZERO"
    NO_EVENTS_DETECTED = "NO EVENTS DETECTED"
    INTEGRATION_NOT_ENABLED = "INTEGRATION NOT ENABLED"
    DATA_NOT_AVAILABLE = "DATA NOT AVAILABLE"
    COLLECTION_INTERRUPTED = "COLLECTION INTERRUPTED"


def compute_effective_session_duration(session_row: dict[str, Any], reference_utc: str) -> tuple[float, str]:
    """Return (active_seconds, duration_label) handling ACTIVE sessions across midnight."""
    state = session_row.get("state", "STOPPED")
    stored = float(session_row.get("active_duration_seconds") or 0.0)
    paused = float(session_row.get("paused_duration_seconds") or 0.0)

    if state == "ACTIVE" and session_row.get("start_utc"):
        start_dt = parse_iso_utc(session_row["start_utc"])
        ref_dt = parse_iso_utc(reference_utc)
        elapsed = max(0.0, (ref_dt - start_dt).total_seconds() - paused)
        return round(max(stored, elapsed), 1), "ACTIVE / PROVISIONAL"

    if state == "INTERRUPTED":
        return round(stored, 1), "INTERRUPTED / UNCERTAIN"

    return round(stored, 1), "COMPLETED"


@dataclass(slots=True)
class ReconciliationCheckResult:
    """Result of validating report totals against SQLite."""

    passed: bool
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def validate_reconciliation(
    total_key_presses: int,
    per_key_counts: dict[str, int],
    app_kb_totals: dict[str, int],
    kb_rows: list[dict[str, Any]],
    section_numbers: list[int],
    expected_sections: list[int] | None = None,
) -> ReconciliationCheckResult:
    """Validate per-key sums, app-level keyboard totals, and unique sequential sections."""
    warnings: list[str] = []
    errors: list[str] = []

    heatmap_sum = sum(per_key_counts.values())
    if total_key_presses != heatmap_sum:
        errors.append(
            f"Per-key sum mismatch: total_key_presses={total_key_presses} != sum(per_key_counts)={heatmap_sum}"
        )

    app_sum = sum(app_kb_totals.values())
    if total_key_presses != app_sum:
        errors.append(
            f"App keyboard sum mismatch: total_key_presses={total_key_presses} != sum(app_kb_totals)={app_sum}"
        )

    exp = expected_sections if expected_sections is not None else list(range(2, 15))
    if section_numbers != exp:
        errors.append(f"Section numbering invalid: expected {exp}, got {section_numbers}")

    return ReconciliationCheckResult(
        passed=len(errors) == 0,
        warnings=warnings,
        errors=errors,
    )


def classify_section_status(
    count: int,
    has_interrupted_session: bool = False,
    integration_enabled: bool = True,
    historical_only: bool = False,
) -> EvidenceAvailability:
    """Classify section evidence availability without conflating missing integrations with zero."""
    if count > 0:
        return EvidenceAvailability.EVIDENCE_AVAILABLE
    if has_interrupted_session:
        return EvidenceAvailability.COLLECTION_INTERRUPTED
    if not integration_enabled:
        return EvidenceAvailability.INTEGRATION_NOT_ENABLED
    if historical_only:
        return EvidenceAvailability.DATA_NOT_AVAILABLE
    return EvidenceAvailability.NO_EVENTS_DETECTED
