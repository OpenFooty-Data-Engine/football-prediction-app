"""Fixture calendar builders: day, week and month grids from catalogue rows.

Pure grouping and time-zone conversion. A fixture is placed by its kick-off
instant, so a reader in another time zone sees the date they would actually
watch. A row without a kick-off is never placed on a day: it is reported as
undated, because inventing a date to fill a cell would be a fabricated fact.
"""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterable, Mapping
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from utc_time import as_utc

UTC_LABEL = "UTC"
TIMEZONES: tuple[str, ...] = (
    "UTC",
    "Europe/London",
    "Europe/Madrid",
    "Europe/Berlin",
    "America/New_York",
    "America/Sao_Paulo",
    "Asia/Tokyo",
    "Australia/Sydney",
)

WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def zone(name: str) -> timezone | ZoneInfo:
    """A time zone by IANA name, falling back to UTC for an unknown name."""
    label = str(name or UTC_LABEL)
    if label == UTC_LABEL:
        return timezone.utc
    try:
        return ZoneInfo(label)
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def to_local(value: Any, tz_name: str = UTC_LABEL) -> datetime | None:
    """A UTC kick-off in the reader's zone, or ``None`` when it is not a time."""
    moment = as_utc(value)
    if moment is None:
        return None
    return moment.astimezone(zone(tz_name))


def local_label(value: Any, tz_name: str = UTC_LABEL) -> str:
    moment = to_local(value, tz_name)
    if moment is None:
        return "kick-off unknown"
    suffix = "UTC" if tz_name == UTC_LABEL else tz_name
    return f"{moment:%Y-%m-%d %H:%M} {suffix}"


def fixture_day(row: Mapping[str, Any], tz_name: str = UTC_LABEL) -> date | None:
    moment = to_local(row.get("kickoff_utc"), tz_name)
    return moment.date() if moment else None


def day_groups(
    rows: Iterable[Any], *, tz_name: str = UTC_LABEL
) -> "OrderedDict[date, list[Mapping[str, Any]]]":
    """Rows grouped by local kick-off date, earliest first."""
    grouped: dict[date, list[Mapping[str, Any]]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        day = fixture_day(row, tz_name)
        if day is None:
            continue
        grouped.setdefault(day, []).append(row)
    ordered = OrderedDict()
    for day in sorted(grouped):
        ordered[day] = sorted(
            grouped[day], key=lambda item: as_utc(item.get("kickoff_utc")) or datetime.max.replace(tzinfo=timezone.utc)
        )
    return ordered


def undated_rows(rows: Iterable[Any]) -> list[Mapping[str, Any]]:
    return [row for row in rows if isinstance(row, Mapping) and as_utc(row.get("kickoff_utc")) is None]


def day_cells(
    rows: Iterable[Any],
    *,
    start: date,
    days: int,
    tz_name: str = UTC_LABEL,
) -> list[dict[str, Any]]:
    """One cell per day in the window, including empty days."""
    materialized = [row for row in rows if isinstance(row, Mapping)]
    groups = day_groups(materialized, tz_name=tz_name)
    cells = []
    for offset in range(max(1, int(days))):
        day = start + timedelta(days=offset)
        fixtures = groups.get(day, [])
        cells.append(
            {
                "date": day,
                "label": day.strftime("%a %d %b"),
                "weekday": WEEKDAY_LABELS[day.weekday()],
                "fixtures": fixtures,
                "count": len(fixtures),
                "ready": sum(
                    1 for row in fixtures if row.get("core_input_status") == "core_inputs_present"
                ),
            }
        )
    return cells


def month_weeks(
    rows: Iterable[Any], *, year: int, month: int, tz_name: str = UTC_LABEL
) -> list[list[dict[str, Any]]]:
    """A Monday-first month grid; cells outside the month are marked ``in_month``."""
    first = date(year, month, 1)
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    grid_start = first - timedelta(days=first.weekday())
    total_days = (next_month - grid_start).days
    # Pad the final week so every row is seven cells wide; a short last row
    # shifts the weekday columns on a phone.
    total_days += (-total_days) % 7
    cells = day_cells(rows, start=grid_start, days=total_days, tz_name=tz_name)
    for cell in cells:
        cell["in_month"] = cell["date"].month == month
    weeks: list[list[dict[str, Any]]] = []
    for index in range(0, len(cells), 7):
        weeks.append(cells[index : index + 7])
    return weeks


def month_bounds(year: int, month: int) -> tuple[date, date]:
    first = date(year, month, 1)
    if month == 12:
        following = date(year + 1, 1, 1)
    else:
        following = date(year, month + 1, 1)
    return first, following - timedelta(days=1)


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def default_start(rows: Iterable[Any], *, tz_name: str = UTC_LABEL, now: datetime | None = None) -> date:
    """The first day to show: today, or the earliest kick-off when nothing is today."""
    reference = (now or datetime.now(timezone.utc)).astimezone(zone(tz_name)).date()
    days = list(day_groups(rows, tz_name=tz_name))
    if not days:
        return reference
    if reference in days:
        return reference
    future = [day for day in days if day >= reference]
    return future[0] if future else days[-1]


def day_summary(cell: Mapping[str, Any]) -> str:
    """A one-line description of a calendar cell, honest about an empty day."""
    count = int(cell.get("count") or 0)
    if count == 0:
        return "No fixture with a kick-off on this day"
    ready = int(cell.get("ready") or 0)
    return f"{count} fixture{'s' if count != 1 else ''} · {ready} with core inputs present"


def kickoff_time(value: Any, tz_name: str = UTC_LABEL) -> time | None:
    moment = to_local(value, tz_name)
    return moment.timetz() if moment else None
