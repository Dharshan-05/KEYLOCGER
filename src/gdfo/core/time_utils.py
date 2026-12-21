"""UTC, local, Asia/Kolkata timestamping and monotonic duration utilities."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from gdfo.core.models import TimestampBundle

IST_ZONE = ZoneInfo("Asia/Kolkata")


def now_bundle(include_monotonic: bool = True) -> TimestampBundle:
    """Capture a synchronized UTC, local, and Asia/Kolkata timestamp bundle."""
    utc_dt = datetime.now(timezone.utc)
    local_dt = utc_dt.astimezone()
    ist_dt = utc_dt.astimezone(IST_ZONE)
    return TimestampBundle(
        utc_timestamp=utc_dt.isoformat(),
        local_timestamp=local_dt.isoformat(),
        ist_timestamp=ist_dt.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + " IST",
        monotonic_ns=time.monotonic_ns() if include_monotonic else None,
    )


def format_utc_to_bundle(utc_dt: datetime) -> TimestampBundle:
    """Convert an existing UTC datetime into a TimestampBundle without monotonic time."""
    if utc_dt.tzinfo is None:
        utc_dt = utc_dt.replace(tzinfo=timezone.utc)
    else:
        utc_dt = utc_dt.astimezone(timezone.utc)
    local_dt = utc_dt.astimezone()
    ist_dt = utc_dt.astimezone(IST_ZONE)
    return TimestampBundle(
        utc_timestamp=utc_dt.isoformat(),
        local_timestamp=local_dt.isoformat(),
        ist_timestamp=ist_dt.strftime("%Y-%m-%d %H:%M:%S") + " IST",
        monotonic_ns=None,
    )


def parse_iso_utc(value: str) -> datetime:
    """Parse an ISO-8601 timestamp string into a UTC-aware datetime."""
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def detect_clock_adjustment(
    prev_utc_iso: str,
    prev_monotonic_ns: int,
    curr_utc_iso: str,
    curr_monotonic_ns: int,
    threshold_seconds: float = 5.0,
) -> tuple[bool, float]:
    """Compare wall-clock delta against monotonic delta to detect system clock jumps."""
    wall_delta = (parse_iso_utc(curr_utc_iso) - parse_iso_utc(prev_utc_iso)).total_seconds()
    mono_delta = (curr_monotonic_ns - prev_monotonic_ns) / 1e9
    skew = wall_delta - mono_delta
    return abs(skew) > threshold_seconds, round(skew, 3)
