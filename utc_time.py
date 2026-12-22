"""The two UTC parsing rules: one lenient for display, one strict for contracts.

The database columns are named ``*_utc``, so a timestamp without an offset is
read as UTC. Reading it as naive instead raises a naive-vs-aware ``TypeError``
in the middle of a render.

This is the lenient half of a two-tier rule; ``tests/test_timestamp_policy.py``
pins both halves:

- Display code coerces: a missing offset means UTC, and an unparseable value
  becomes ``None`` so the page can show a dash instead of crashing.
- Contract code rejects: ``strict_utc`` below, plus
  ``prediction_stage_store.utc_moment``,
  ``prediction_evidence_consumer._utc`` and
  ``prediction_ledger_integrity_monitor._timestamp``, raise when the offset is
  missing, because a stored forecast whose zone is unknown must not be silently
  reinterpreted.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def utc_now_z() -> str:
    """The current UTC instant as a second-precision ``...Z`` string."""
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def require_aware_utc(value: Any, *, field: str) -> datetime:
    """Parse a timestamp that must carry an offset, preserving the instant.

    ``strict_utc`` is for values that are written back and must be UTC. Callers
    here only compare instants, so any explicit offset is accepted as-is and a
    missing one is an error rather than an assumption.
    """
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        raise StrictUtcError(field, StrictUtcError.MALFORMED) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise StrictUtcError(field, StrictUtcError.NOT_EXPLICIT)
    return parsed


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


class StrictUtcError(ValueError):
    """A timestamp that is not explicit ISO-8601 UTC.

    ``reason`` lets each caller keep its own error type and wording while the
    acceptance rule itself lives in one place.
    """

    NOT_EXPLICIT = "not_explicit"
    MALFORMED = "malformed"

    def __init__(self, field: str, reason: str) -> None:
        self.field = field
        self.reason = reason
        super().__init__(f"{field} is not an ISO-8601 UTC timestamp")


def strict_utc(value: Any, *, field: str) -> datetime:
    """Parse an explicit-UTC timestamp and reject everything else.

    The trailing ``Z`` gate is the whole point: ``fromisoformat`` accepts a
    naive string, and anything that later calls ``astimezone`` would then
    assume local time. An offset such as ``+05:00`` is rejected rather than
    rewritten, because reinterpreting a producer's instant moves it silently.

    A trailing ``Z`` makes the offset check redundant: ``fromisoformat`` on
    ``...+00:00`` always yields UTC, so no caller needs to re-verify it.
    """
    if not isinstance(value, str) or not value.endswith("Z"):
        raise StrictUtcError(field, StrictUtcError.NOT_EXPLICIT)
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        raise StrictUtcError(field, StrictUtcError.MALFORMED) from None
