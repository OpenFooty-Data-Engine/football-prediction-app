"""Viewer-side filtering and sorting for the read-only fixture catalogue.

The engine decides which fixtures exist and which are selectable. These helpers
only decide what the viewer shows, so they never change selectability and never
raise on a malformed row.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

ALL_COMPETITIONS = "All competitions"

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


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _kickoff(row: Mapping[str, Any]) -> str:
    kickoff = row.get("kickoff")
    if isinstance(kickoff, Mapping):
        return _text(kickoff.get("kickoff_at_utc"))
    return ""


def _teams(row: Mapping[str, Any]) -> str:
    home = _text(row.get("home_team_name"))
    away = _text(row.get("away_team_name"))
    return f"{home} {away}".strip()


def competition_options(rows: Iterable[Any]) -> list[str]:
    """Sorted competition identifiers present in the rows, blanks excluded."""
    identifiers = {
        _text(row.get("competition_id"))
        for row in rows
        if isinstance(row, Mapping)
    }
    identifiers.discard("")
    return sorted(identifiers)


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
    selectable_only: bool = False,
) -> list[Mapping[str, Any]]:
    """Apply the viewer filters; an empty filter value matches everything."""
    wanted_competition = _text(competition)
    needle = _text(team).strip().casefold()
    visible: list[Mapping[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if wanted_competition and _text(row.get("competition_id")) != wanted_competition:
            continue
        if needle and needle not in _teams(row).casefold():
            continue
        if selectable_only and row.get("selection_ready") is not True:
            continue
        visible.append(row)
    return visible


def sort_rows(rows: Iterable[Any], option: str) -> list[Mapping[str, Any]]:
    """Sort without mutating the caller's list; rows without a kickoff go last."""
    materialized = [row for row in rows if isinstance(row, Mapping)]
    if option == SORT_KICKOFF_LATEST:
        dated = sorted(
            (row for row in materialized if _kickoff(row)),
            key=_kickoff,
            reverse=True,
        )
        return dated + [row for row in materialized if not _kickoff(row)]
    if option == SORT_TEAM:
        return sorted(
            materialized,
            key=lambda row: (_teams(row).casefold(), _kickoff(row)),
        )
    if option == SORT_COMPETITION:
        return sorted(
            materialized,
            key=lambda row: (
                _text(row.get("competition_id")),
                _kickoff(row),
                _teams(row).casefold(),
            ),
        )
    return sorted(materialized, key=lambda row: (_kickoff(row) == "", _kickoff(row)))
