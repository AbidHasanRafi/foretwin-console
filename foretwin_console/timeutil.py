"""All times are timezone-aware UTC; naive datetimes are rejected."""

from __future__ import annotations

from datetime import UTC, datetime


def ensure_utc(dt: datetime) -> datetime:
    """Return ``dt`` converted to UTC. Naive datetimes raise ``ValueError``."""
    if dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None:
        raise ValueError(f"naive datetime is not allowed: {dt.isoformat()}")
    return dt.astimezone(UTC)
