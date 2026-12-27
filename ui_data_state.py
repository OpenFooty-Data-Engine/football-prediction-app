"""One vocabulary for "why is this number not here?".

A missing figure, an unknown one, one the views do not expose, a verified zero,
two sources that disagree and evidence older than the freshness limit are six
different facts. Presenting all of them as "0" or a blank is the failure this
module exists to prevent. It holds labels and classifiers only; the page decides
what to show.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any

AVAILABLE = "available"
PARTIAL = "partial"
MISSING = "missing"
UNKNOWN = "unknown"
UNAVAILABLE = "unavailable"
VERIFIED_ZERO = "verified_zero"
CONFLICTING = "conflicting"
STALE = "stale"

# Aligned with the 36-hour collection window in openfooty_freshness_policy's
# default; a figure older than this is reported as stale, never silently used.
STALE_AFTER_HOURS = 36

STATES: tuple[str, ...] = (
    AVAILABLE,
    PARTIAL,
    MISSING,
    UNKNOWN,
    UNAVAILABLE,
    VERIFIED_ZERO,
    CONFLICTING,
    STALE,
)

STATE_LABELS: dict[str, str] = {
    AVAILABLE: "Available",
    PARTIAL: "Partial",
    MISSING: "Missing",
    UNKNOWN: "Unknown",
    UNAVAILABLE: "Not exposed",
    VERIFIED_ZERO: "Verified zero",
    CONFLICTING: "Conflicting",
    STALE: "Stale",
}

STATE_MEANINGS: dict[str, str] = {
    AVAILABLE: "The evidence is present and readable.",
    PARTIAL: "Some evidence is present; at least one required part is not.",
    MISSING: "The evidence should exist for this fixture but the views return none.",
    UNKNOWN: "The source could not be read, so the value is not known either way.",
    UNAVAILABLE: "The approved read-only views do not expose this measure at all.",
    VERIFIED_ZERO: "The source reports zero; this is a measurement, not a gap.",
    CONFLICTING: "Two evidence rows disagree, so neither is presented as the value.",
    STALE: "The evidence is older than the freshness limit and is labelled, not hidden.",
}

# Worst first: a summary reports the strongest caveat in a group of states.
_SEVERITY = {
    CONFLICTING: 7,
    UNKNOWN: 6,
    STALE: 5,
    MISSING: 4,
    UNAVAILABLE: 3,
    PARTIAL: 2,
    VERIFIED_ZERO: 1,
    AVAILABLE: 0,
}


def state_label(state: str) -> str:
    return STATE_LABELS.get(state, STATE_LABELS[UNKNOWN])


def legend_rows() -> list[dict[str, str]]:
    """The legend a page renders once, so a reader can decode every badge."""
    return [
        {"state": state, "label": STATE_LABELS[state], "meaning": STATE_MEANINGS[state]}
        for state in STATES
    ]


def worst(states: Iterable[str]) -> str:
    """The most serious state in a group; ``available`` for an empty group."""
    ranked = [state for state in states if state in _SEVERITY]
    if not ranked:
        return AVAILABLE
    return max(ranked, key=lambda state: _SEVERITY[state])


def classify_count(value: Any, *, known: bool = True) -> str:
    """Classify a count: unknown source, missing value, verified zero or a value."""
    if not known:
        return UNKNOWN
    if value is None or value == "":
        return MISSING
    try:
        number = int(value)
    except (TypeError, ValueError):
        return UNKNOWN
    return VERIFIED_ZERO if number == 0 else AVAILABLE


def classify_rows(rows: Any, *, known: bool = True, partial_below: int | None = None) -> str:
    """Classify a list of evidence rows."""
    if not known:
        return UNKNOWN
    if rows is None:
        return MISSING
    if not isinstance(rows, Sequence):
        return UNKNOWN
    if len(rows) == 0:
        return MISSING
    if partial_below is not None and len(rows) < partial_below:
        return PARTIAL
    return AVAILABLE


def classify_freshness(observed_at: Any, *, now: datetime | None = None,
                       stale_after_hours: int = STALE_AFTER_HOURS) -> str:
    """Classify an evidence timestamp: unknown, missing, stale or available."""
    if observed_at in (None, ""):
        return MISSING
    moment = observed_at
    if isinstance(moment, str):
        try:
            moment = datetime.fromisoformat(moment.replace("Z", "+00:00"))
        except ValueError:
            return UNKNOWN
    if not isinstance(moment, datetime):
        return UNKNOWN
    if moment.tzinfo is None:
        return UNKNOWN
    reference = now or datetime.now(moment.tzinfo)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=moment.tzinfo)
    if moment - reference > timedelta(hours=1):
        return UNKNOWN  # a timestamp in the future is not evidence of freshness
    return STALE if reference - moment > timedelta(hours=stale_after_hours) else AVAILABLE


def classify_conflict(values: Iterable[Any]) -> str:
    """Conflicting when distinct, non-null values disagree."""
    distinct = {str(value) for value in values if value not in (None, "")}
    if not distinct:
        return MISSING
    return CONFLICTING if len(distinct) > 1 else AVAILABLE


def describe(state: str) -> str:
    return STATE_MEANINGS.get(state, STATE_MEANINGS[UNKNOWN])
