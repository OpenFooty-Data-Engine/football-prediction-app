"""Pure formatting helpers for the Prediction Lab page.

They live here so they can be tested without a Streamlit runtime; the page
keeps only layout.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from prediction_lab_data import latest_record
from ui_shared import display_frame
from utc_time import as_utc

DASH = "—"


def safe_error(error: Exception) -> str:
    """The exception class only.

    Database and file errors carry connection strings, absolute paths and SQL
    text in their message; the class name is what a reader can act on.
    """
    return type(error).__name__


def kickoff_summary(value: Any, now: datetime | None = None) -> str:
    """The kick-off tile: a countdown before the match, the instant after it.

    ``days_until`` answers "how long", so a started match collapsed to the single
    word "started" and the tile carried no time at all.
    """
    kickoff = as_utc(value)
    if kickoff is None:
        return "unknown"
    if kickoff <= (now or datetime.now(UTC)):
        return f"{kickoff:%Y-%m-%d %H:%M} UTC"
    return days_until(value, now)


def days_until(value: Any, now: datetime | None = None) -> str:
    kickoff = as_utc(value)
    if kickoff is None:
        return "unknown"
    hours = (kickoff - (now or datetime.now(UTC))).total_seconds() / 3600
    if hours < 0:
        return "started"
    if hours < 48:
        return f"{hours:.0f} hours"
    return f"{hours / 24:.1f} days"


def fixture_label(records, fixture_id: str) -> str:
    record = latest_record(records, fixture_id) or {}
    home = record.get("home_team") or record.get("home_team_name")
    away = record.get("away_team") or record.get("away_team_name")
    if home and away:
        return f"{home} vs {away}"
    kickoff = (record.get("kickoff_at_utc") or "")[:10]
    return f"{fixture_id[:8]} · {kickoff}" if kickoff else fixture_id[:8]


def percent(value: float | None) -> str:
    return DASH if value is None else f"{value * 100:.1f}%"


def metric(value, suffix: str = "") -> str:
    return DASH if value is None else f"{value}{suffix}"


def pp_delta(value: float | None) -> str:
    """A probability change in percentage points, unit included.

    The same table shows probabilities as percentages, so a bare "+1.2" next to
    them read as a ratio.
    """
    return DASH if value is None else f"{value * 100:+.1f} pp"


def fixed(value, digits: int, suffix: str = "") -> str:
    return DASH if value is None else f"{value:.{digits}f}{suffix}"
