"""One UTC parsing rule for the UI helpers.

The database columns are named ``*_utc``, so a timestamp without an offset is
read as UTC. Reading it as naive instead raises a naive-vs-aware ``TypeError``
in the middle of a render.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def as_utc(value: Any) -> datetime | None:
    """Aware UTC datetime from an ISO string, datetime or pandas Timestamp."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        moment = value
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if moment.tzinfo is None or moment.utcoffset() is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)
