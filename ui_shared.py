"""Controls and formatting shared by every page.

One implementation of the display decisions the homepage picker, the Data page
and the Prediction Lab all need: an Arrow-safe table for ``st.dataframe``, a
readable phrase for a stored status code, and a refresh button whose behaviour
and label do not depend on which page you are on.
"""
from __future__ import annotations

from decimal import Decimal
from numbers import Number
from typing import Any

import pandas as pd

from openfooty_neon_cache import clear_cache

REFRESHED_FLAG = "_openfooty_ui_refreshed"
REFRESHED_MESSAGE = "Refreshed"


def display_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Rows as an Arrow-safe frame for ``st.dataframe``.

    A NUMERIC column arrives from psycopg as ``Decimal``, and one column can mix
    ``Decimal``, ``None`` and text across rows. Handing that to Arrow raises a
    conversion error at render time, so every column is normalised once: numbers
    stay numbers, and anything else is shown as text rather than coerced to NaN.
    """
    frame = pd.DataFrame(rows)
    for name in frame.columns:
        column = frame[name]
        present = [value for value in column if value is not None]
        if any(isinstance(value, Decimal) for value in present):
            if all(
                isinstance(value, (Number, Decimal)) and not isinstance(value, bool)
                for value in present
            ):
                frame[name] = pd.to_numeric(column, errors="coerce").astype("Float64")
            else:
                frame[name] = column.astype("string")
        elif (
            pd.api.types.is_object_dtype(column)
            and len({type(value) for value in present}) > 1
        ):
            frame[name] = column.astype("string")
    return frame


def status_label(value: Any) -> str:
    """A stored status code as a short readable phrase.

    ``core_inputs_present`` is a code for the database, not a phrase for a
    reader; an unknown value passes through unchanged rather than disappearing.
    """
    text = str(value or "").strip()
    if not text:
        return "unknown"
    return text.replace("_", " ")


def refresh_button(
    st,
    *,
    key: str,
    label: str = "Refresh data",
    clear_keys: tuple[str, ...] = (),
    rerun: bool = False,
    help_text: str | None = None,
) -> bool:
    """Drop the cached reads (and any named widget state) and say so.

    ``clear_keys`` are the widget keys whose value must not survive the refresh:
    a stale competition or fixture selection would otherwise rebuild the view
    the reader just asked to discard.
    """
    if not st.button(label, key=key, help=help_text):
        return False
    clear_cache(st)
    for name in clear_keys:
        st.session_state.pop(name, None)
    st.session_state[REFRESHED_FLAG] = True
    if rerun:
        st.rerun()
    return True


def show_refresh_feedback(st) -> None:
    """Confirm the previous run's refresh, including across a ``st.rerun()``."""
    if st.session_state.pop(REFRESHED_FLAG, False):
        st.toast(REFRESHED_MESSAGE)


def clear_filters_button(st, *, key: str, clear_keys: tuple[str, ...]) -> None:
    """Reset the named filter widgets to their defaults."""
    if st.button("Clear filters", key=key):
        for name in clear_keys:
            st.session_state.pop(name, None)
        st.rerun()
