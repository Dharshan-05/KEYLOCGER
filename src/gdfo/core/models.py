"""Domain models and enumerations for GDFO — Global Digital Forensics & Observation."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ConfidenceStatus(str, Enum):
    """Evidence confidence classification."""

    VERIFIED = "VERIFIED"
    CORROBORATED = "CORROBORATED"
    INFERRED = "INFERRED"
    UNKNOWN = "UNKNOWN"


class SessionState(str, Enum):
    """Live monitoring session states."""

    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    STOPPED = "STOPPED"
    INTERRUPTED = "INTERRUPTED"


class HealthStatus(str, Enum):
    """Honest status indicator for reporting and monitoring health."""

    HEALTHY = "HEALTHY"
    PENDING = "PENDING"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    UNKNOWN = "UNKNOWN"


@dataclass(slots=True)
class TimestampBundle:
    """Synchronized timestamp bundle for every forensic event."""

    utc_timestamp: str
    local_timestamp: str
    ist_timestamp: str
    monotonic_ns: int | None = None


@dataclass(slots=True)
class ForensicEvent:
    """Canonical forensic event record."""

    event_id: str
    project_id: str | None
    session_id: str | None
    utc_timestamp: str
    local_timestamp: str
    ist_timestamp: str
    event_source: str
    event_type: str
    confidence_status: ConfidenceStatus
    summary: str
    payload: dict[str, Any] = field(default_factory=dict)
    evidence_id: str | None = None
    is_demo: bool = False
