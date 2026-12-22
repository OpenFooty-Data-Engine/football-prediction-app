"""Pure formatting helpers for the Prediction Lab page.

They live here so they can be tested without a Streamlit runtime; the page
keeps only layout.
"""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from numbers import Number
from typing import Any

import pandas as pd

from prediction_lab_data import latest_record
from utc_time import as_utc

DASH = "—"


def display_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Rows as an Arrow-safe frame for ``st.dataframe``.

    Every Lab table used to be ``st.table``, which renders static HTML and clips
    its columns on a phone. A dataframe scrolls, but it converts through Arrow,
    which refuses a column that mixes types — a mixed column would turn a display
    change into a page crash. Numbers stay numbers; anything else is shown as text.
    """
    frame = pd.DataFrame(rows)
    for name in frame.columns:
        column = frame[name]
        present = [value for value in column if value is not None]
        if any(isinstance(value, Decimal) for value in present):
            # Decimal plus ordinary numeric values can safely share a numeric
            # Arrow column. If any text is present, preserve it instead of
            # coercing it to NaN and silently losing information.
            if all(
                isinstance(value, (Number, Decimal)) and not isinstance(value, bool)
                for value in present
            ):
                frame[name] = pd.to_numeric(column, errors="coerce").astype("Float64")
            else:
                frame[name] = column.astype("string")
        elif pd.api.types.is_object_dtype(column) and len({type(value) for value in present}) > 1:
            frame[name] = column.astype("string")
    return frame


def safe_error(error: Exception) -> str:
    """The exception class only.

    Database and file errors carry connection strings, absolute paths and SQL
    text in their message; the class name is what a reader can act on.
    """
    return type(error).__name__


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
    return DASH if value is None else f"{value * 100:+.1f}"


def fixed(value, digits: int, suffix: str = "") -> str:
    return DASH if value is None else f"{value:.{digits}f}{suffix}"
