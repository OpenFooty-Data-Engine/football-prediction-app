"""Per-session product preferences: recent items, favourites and saved views.

These are personal, non-canonical preferences. They live in Streamlit session
state only — never in the OpenFooty data store, never in the prediction ledger —
because the app is a read-only consumer and has no authentication. Anything a
reader needs to keep beyond a session is carried in the URL (bookmarkable
filters), not written to a database.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

RECENT_FIXTURES = "of_recent_fixtures"
RECENT_DESTINATIONS = "of_recent_destinations"
FAVOURITE_TEAMS = "of_favourite_teams"
FAVOURITE_COMPETITIONS = "of_favourite_competitions"
SAVED_VIEWS = "of_saved_views"
ONBOARDING_SEEN = "of_onboarding_seen"

FIXTURE_LIMIT = 8
DESTINATION_LIMIT = 6
FAVOURITE_LIMIT = 12
SAVED_VIEW_LIMIT = 8


def _session(st) -> Any:
    """The session state mapping, or ``None`` in a bare import."""
    return getattr(st, "session_state", None)


def _clean(value: object) -> str:
    return str(value or "").strip()


def record_fixture(st, fixture_id: object, label: object, *, limit: int = FIXTURE_LIMIT) -> None:
    """Move a fixture to the front of the recently viewed list."""
    state = _session(st)
    identifier = _clean(fixture_id)
    if state is None or not identifier:
        return
    entry = {"fixture_id": identifier, "label": _clean(label) or identifier}
    existing = [
        item for item in list(state.get(RECENT_FIXTURES) or [])
        if isinstance(item, Mapping) and item.get("fixture_id") != identifier
    ]
    state[RECENT_FIXTURES] = [entry, *existing][:limit]


def recent_fixtures(st, *, limit: int = 5) -> list[dict]:
    state = _session(st)
    if state is None:
        return []
    items = [dict(item) for item in list(state.get(RECENT_FIXTURES) or []) if isinstance(item, Mapping)]
    return items[:limit]


def record_destination(st, key: object, *, limit: int = DESTINATION_LIMIT) -> None:
    """Move a destination key to the front of the recently visited list."""
    state = _session(st)
    name = _clean(key)
    if state is None or not name:
        return
    existing = [item for item in list(state.get(RECENT_DESTINATIONS) or []) if item != name]
    state[RECENT_DESTINATIONS] = [name, *existing][:limit]


def recent_destinations(st, *, limit: int = DESTINATION_LIMIT) -> list[str]:
    state = _session(st)
    if state is None:
        return []
    return [str(item) for item in list(state.get(RECENT_DESTINATIONS) or [])][:limit]


def toggle_favourite(st, bucket: str, value: object) -> bool:
    """Add or remove a favourite; returns ``True`` when it is now saved."""
    state = _session(st)
    name = _clean(value)
    if state is None or not name or bucket not in {FAVOURITE_TEAMS, FAVOURITE_COMPETITIONS}:
        return False
    current = [str(item) for item in list(state.get(bucket) or [])]
    if name in current:
        current.remove(name)
        saved = False
    else:
        current.insert(0, name)
        saved = True
    state[bucket] = current[:FAVOURITE_LIMIT]
    return saved


def favourites(st, bucket: str) -> list[str]:
    state = _session(st)
    if state is None:
        return []
    return [str(item) for item in list(state.get(bucket) or [])]


def is_favourite(st, bucket: str, value: object) -> bool:
    return _clean(value) in favourites(st, bucket)


def save_view(st, name: object, params: Mapping[str, object], *, limit: int = SAVED_VIEW_LIMIT) -> bool:
    """Save a named filter set for this session; returns ``False`` for a blank name."""
    state = _session(st)
    label = _clean(name)
    if state is None or not label:
        return False
    views = [dict(item) for item in list(state.get(SAVED_VIEWS) or []) if isinstance(item, Mapping)]
    views = [item for item in views if item.get("name") != label]
    views.insert(0, {"name": label, "params": {str(k): str(v) for k, v in params.items() if v not in (None, "")}})
    state[SAVED_VIEWS] = views[:limit]
    return True


def saved_views(st) -> list[dict]:
    state = _session(st)
    if state is None:
        return []
    return [dict(item) for item in list(state.get(SAVED_VIEWS) or []) if isinstance(item, Mapping)]


def query_string(params: Mapping[str, object]) -> str:
    """A stable query string for a saved view (empty values dropped)."""
    from urllib.parse import urlencode

    clean = {str(key): str(value) for key, value in params.items() if value not in (None, "")}
    return urlencode(sorted(clean.items()))


def onboarding_seen(st) -> bool:
    state = _session(st)
    return bool(state is not None and state.get(ONBOARDING_SEEN))


def mark_onboarding_seen(st) -> None:
    state = _session(st)
    if state is not None:
        state[ONBOARDING_SEEN] = True


def summarise(items: Iterable[object], *, limit: int = 5) -> str:
    """A short comma list, with an explicit remainder count."""
    values = [str(item) for item in items]
    shown = values[:limit]
    remainder = len(values) - len(shown)
    text = ", ".join(shown)
    return f"{text} (+{remainder} more)" if remainder else text

LANDING_KEY = "of_landing_choice"
ROWS_PER_PAGE_KEY = "of_rows_per_page"


def landing_choice(st):
    """The default landing page key, or an empty string for the system default."""
    state = _session(st)
    if state is None:
        return ""
    return str(state.get(LANDING_KEY) or "").strip()


def rows_per_page(st, *, default: int = 12) -> int:
    """The session's fixtures page-size preference, clamped to a sane range."""
    state = _session(st)
    if state is None:
        return int(default)
    try:
        value = int(state.get(ROWS_PER_PAGE_KEY) or default)
    except (TypeError, ValueError):
        value = int(default)
    return value if value >= 1 else int(default)
