"""One definition of "upcoming": a kick-off between now and seven days from now.

Every surface that shows or counts upcoming fixtures calls this module, so the
Dashboard tile, the Upcoming Fixtures filter, the Data page and the legacy
picker agree. Both ends of the window are inclusive. A missing offset is read
as UTC through ``utc_time.as_utc``; a missing or unparseable kick-off is
``undated`` and never treated as "now".
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Iterable, Mapping

from utc_time import as_utc

UPCOMING_WINDOW_DAYS = 7


def upcoming_bounds(now: datetime | None = None) -> tuple[datetime, datetime]:
    """The inclusive window: ``now`` to ``now + 7 days``."""
    moment = as_utc(now) or datetime.now(UTC)
    return moment, moment + timedelta(days=UPCOMING_WINDOW_DAYS)


def is_upcoming(row: Any, *, now: datetime | None = None) -> bool:
    """True when ``row``'s kick-off falls inside the inclusive seven-day window."""
    if not isinstance(row, Mapping):
        return False
    kickoff = as_utc(row.get("kickoff_utc"))
    if kickoff is None:
        return False
    start, end = upcoming_bounds(now)
    return start <= kickoff <= end


def split_by_kickoff(
    rows: Iterable[Any] | None, *, now: datetime | None = None
) -> dict[str, list[Mapping[str, Any]]]:
    """Partition rows by kick-off into the window, later, past and undated.

    Non-mapping entries are ignored, matching the viewer filters. The four
    parts cover every mapping row exactly once, so their lengths add up to the
    number of mapping rows.
    """
    start, end = upcoming_bounds(now)
    parts: dict[str, list[Mapping[str, Any]]] = {
        "upcoming": [],
        "later": [],
        "past": [],
        "undated": [],
    }
    for row in rows or []:
        if not isinstance(row, Mapping):
            continue
        kickoff = as_utc(row.get("kickoff_utc"))
        if kickoff is None:
            parts["undated"].append(row)
        elif kickoff < start:
            parts["past"].append(row)
        elif kickoff <= end:
            parts["upcoming"].append(row)
        else:
            parts["later"].append(row)
    return parts
