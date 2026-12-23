"""Viewer-side filtering and sorting for the read-only fixture catalogue.

The engine decides which fixtures exist and which are selectable. These helpers
only decide what the viewer shows, so they never change selectability and never
raise on a malformed row.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Iterable, Mapping

from ui_shared import status_label
from utc_time import as_utc

ALL_COMPETITIONS = "All competitions"
ALL_STATUSES = "All statuses"
ALL_PERIODS = "All fixtures"
PERIOD_UPCOMING = "Upcoming"
PERIOD_COMPLETED = "Completed"
PERIODS = (ALL_PERIODS, PERIOD_UPCOMING, PERIOD_COMPLETED)

SORT_KICKOFF_EARLIEST = "Kickoff, earliest first"
SORT_KICKOFF_LATEST = "Kickoff, latest first"
SORT_TEAM = "Team name"
SORT_COMPETITION = "Competition"

SORT_OPTIONS = (
    SORT_KICKOFF_EARLIEST,
    SORT_KICKOFF_LATEST,
    SORT_TEAM,
    SORT_COMPETITION,
)
DEFAULT_SORT = SORT_KICKOFF_EARLIEST


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _teams(row: Mapping[str, Any]) -> str:
    return f"{_text(row.get('home_team'))} {_text(row.get('away_team'))}".strip()


def _kickoff(row: Mapping[str, Any]) -> datetime | None:
    """Parsed kickoff: text order is not instant order across UTC spellings."""
    return as_utc(row.get("kickoff_utc"))


def _kickoff_key(row: Mapping[str, Any]) -> datetime:
    return _kickoff(row) or datetime.max.replace(tzinfo=UTC)


def competition_options(rows: Iterable[Any]) -> list[str]:
    """Sorted competition names present in the rows, blanks excluded."""
    names = {
        _text(row.get("competition_name"))
        for row in rows
        if isinstance(row, Mapping)
    }
    names.discard("")
    return sorted(names)


def catalogue_counts(rows: Iterable[Any]) -> tuple[int, int]:
    """Return ``(total, selectable)`` for the rows the engine returned."""
    materialized = [row for row in rows if isinstance(row, Mapping)]
    selectable = sum(1 for row in materialized if row.get("selection_ready") is True)
    return len(materialized), selectable


def filter_rows(
    rows: Iterable[Any],
    *,
    competition: str | None = None,
    team: str | None = None,
    period: str | None = None,
    selectable_only: bool = False,
    readiness: str | None = None,
    now: datetime | None = None,
) -> list[Mapping[str, Any]]:
    """Apply the viewer filters; an empty filter value matches everything.

    ``readiness`` matches the readable phrase the reader picked, so a filter and
    the table it filters never disagree about how a stored code is spelled.
    """
    wanted_competition = _text(competition)
    wanted_readiness = _text(readiness)
    if wanted_competition == ALL_COMPETITIONS:
        wanted_competition = ""
    if wanted_readiness == ALL_STATUSES:
        wanted_readiness = ""
    needle = _text(team).strip().casefold()
    moment = now or datetime.now(UTC)
    visible: list[Mapping[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if wanted_competition and _text(row.get("competition_name")) != wanted_competition:
            continue
        if needle and needle not in _teams(row).casefold():
            continue
        if selectable_only and row.get("selection_ready") is not True:
            continue
        if wanted_readiness and status_label(row.get("core_input_status")) != wanted_readiness:
            continue
        if period == PERIOD_COMPLETED:
            if row.get("lifecycle_status") != "completed":
                continue
        elif period == PERIOD_UPCOMING:
            kickoff = _kickoff(row)
            if kickoff is None or kickoff < moment:
                continue
        visible.append(row)
    return visible


def upcoming_count(rows: Iterable[Any], *, now: datetime | None = None) -> int:
    """How many rows kick off in the future, ignoring every other filter."""
    moment = now or datetime.now(UTC)
    total = 0
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        kickoff = _kickoff(row)
        if kickoff is not None and kickoff >= moment:
            total += 1
    return total


def sort_rows(rows: Iterable[Any], option: str) -> list[Mapping[str, Any]]:
    """Sort without mutating the caller's list; rows without a kickoff go last."""
    materialized = [row for row in rows if isinstance(row, Mapping)]
    dated = [row for row in materialized if _kickoff(row)]
    undated = [row for row in materialized if not _kickoff(row)]
    if option == SORT_KICKOFF_LATEST:
        return sorted(dated, key=_kickoff, reverse=True) + undated
    if option == SORT_KICKOFF_EARLIEST:
        return sorted(dated, key=_kickoff) + undated
    if option == SORT_TEAM:
        return sorted(materialized, key=lambda row: (_teams(row).casefold(), _kickoff_key(row)))
    if option == SORT_COMPETITION:
        return sorted(
            materialized,
            key=lambda row: (
                _text(row.get("competition_name")),
                _kickoff_key(row),
                _teams(row).casefold(),
            ),
        )
    return sorted(dated, key=_kickoff) + undated
