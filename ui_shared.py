"""Shared building blocks for the three fixture surfaces.

The homepage picker, the Data page and the Prediction Lab all read the same
catalogue and render it the same way, so the decisions live here once: the
viewer-side filter and sort rules, the Arrow-safe table for ``st.dataframe``, a
readable phrase for a stored status code, and refresh/clear controls whose
behaviour and label do not depend on which page you are on.
"""
from __future__ import annotations

import importlib
from datetime import UTC, date, datetime
from decimal import Decimal
from numbers import Number
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import quote_plus

import pandas as pd

from app_report_persistence import redact_secrets
from build_info import BUILD_TAG
from fixture_windows import is_upcoming
from navigation_registry import PAGES_BY_TITLE
from openfooty_neon_cache import cached_read, clear_cache
from prediction_lab_data import DEFAULT_MAPPING_PATH, classify_connection_error
from utc_time import as_utc

REFRESHED_FLAG = "_openfooty_ui_refreshed"
REFRESHED_MESSAGE = "Refreshed"

# The Lab surfaces (Dashboard, Lab, History, Performance) share these cache keys,
# so a reader who lands on the dashboard and then opens the Lab reads each store
# once per TTL window instead of once per page.
CATALOGUE_QUERY = "fixture_catalogue"


def _module(name: str):
    """Resolve a collaborator module when it is used, not when this file loads.

    A name bound at import time keeps calling into whichever module object existed
    then; if the module is reloaded or replaced in ``sys.modules`` (a hot reload, or
    a harness that loads a file by path), the caller and this module would read two
    different objects. Resolving per call keeps one.
    """
    return importlib.import_module(name)


LAB_RECORDS_QUERY = "lab_stage_records"
LAB_LEDGER_STATE_QUERY = "lab_ledger_state"
LAB_LEDGER_EVALUATION_QUERY = "lab_ledger_evaluation"
LAB_MAPPING_QUERY = "lab_probability_mapping"


def load_catalogue(st, database_url: str, *, limit: int, loader=None):
    """The catalogue, through the session cache, shared by every catalogue page.

    One query name and one parameter set means the Dashboard and Upcoming
    Fixtures read the views once per TTL window rather than once per page.
    """
    read = loader or _module("openfooty_neon_reader").load_fixture_catalogue
    return cached_read(
        st,
        database_url,
        CATALOGUE_QUERY,
        lambda: read(database_url, limit=limit),
        params={"limit": limit},
    )


def load_lab_snapshot(st, *, database_url: str, store_file) -> dict[str, Any]:
    """Everything the Lab surfaces read, with failures kept as states.

    One implementation for four pages. A failure is captured as its exception
    class, never its message: those carry connection strings and file paths.
    """
    snapshot: dict[str, Any] = {
        "configured": bool(database_url),
        "records": None,
        "records_error": None,
        "ledger_state": None,
        "ledger_state_error": None,
        "ledger": None,
        "ledger_error": None,
        "ledger_error_state": None,
        "mapping": None,
        "mapping_error": None,
    }
    try:
        snapshot["records"] = cached_read(
            st,
            database_url,
            LAB_RECORDS_QUERY,
            lambda: _module("prediction_lab_data").load_stage_records(
                store_file, database_url=database_url or None
            ),
            params=str(store_file),
        )
    except Exception as error:  # noqa: BLE001 - the page reports the class
        snapshot["records_error"] = type(error).__name__

    try:
        snapshot["mapping"] = cached_read(
            st,
            "",
            LAB_MAPPING_QUERY,
            lambda: _module("prediction_lab_data").mapping_summary(DEFAULT_MAPPING_PATH),
            params=DEFAULT_MAPPING_PATH,
        )
    except Exception as error:  # noqa: BLE001 - the page reports the class
        snapshot["mapping_error"] = type(error).__name__

    if database_url and snapshot["records_error"]:
        # The stage read already failed. Asking the same unreachable host twice
        # more only repeats its timeout, so the ledger is reported as not attempted.
        snapshot["ledger_state"] = {
            "state": "unavailable",
            "error_type": snapshot["records_error"],
            "skipped": True,
        }
    elif database_url:
        try:
            snapshot["ledger_state"] = cached_read(
                st,
                database_url,
                LAB_LEDGER_STATE_QUERY,
                lambda: _module("prediction_storage").ledger_store_state(database_url),
            )
        except Exception as error:  # noqa: BLE001 - the read below reports failures
            snapshot["ledger_state_error"] = type(error).__name__
            snapshot["ledger_state"] = {
                "state": "unavailable",
                "error_type": type(error).__name__,
            }
        state = (snapshot["ledger_state"] or {}).get("state")
        if state in {"absent", "unavailable"}:
            # An absent table has nothing to evaluate, and an unreachable host has
            # already been asked once.
            snapshot["ledger"] = {} if state == "absent" else None
        else:
            try:
                snapshot["ledger"] = cached_read(
                    st,
                    database_url,
                    LAB_LEDGER_EVALUATION_QUERY,
                    lambda: _module("prediction_lab_data").ledger_evaluation(database_url),
                )
            except Exception as error:  # noqa: BLE001 - the page reports the class
                snapshot["ledger_error"] = type(error).__name__
                snapshot["ledger_error_state"] = classify_connection_error(error)
    return snapshot


def optional_secret(st, name: str) -> str:
    """Read an optional Streamlit secret without failing on container hosts."""
    try:
        return str(st.secrets.get(name, "") or "").strip()
    except Exception:  # noqa: BLE001 - secrets are optional on container hosts
        return ""


def lab_database(st) -> tuple[str, str]:
    """The Prediction Lab store URL and the setting that supplied it.

    The Lab keeps its own setting and never reuses the canonical read-only URL;
    naming the source keeps an operator from pointing it at the OpenFooty database.
    """
    from database_connection import environment_prediction_database_url
    from prediction_lab_data import connection_source, resolve_database_url

    environment = environment_prediction_database_url()
    secret = optional_secret(st, "OPENFOOTY_PREDICTION_DATABASE_URL")
    legacy = optional_secret(st, "DATABASE_URL")
    url = resolve_database_url(environment, secret, legacy)
    source = connection_source(
        ("OPENFOOTY_PREDICTION_DATABASE_URL (environment)", environment),
        ("OPENFOOTY_PREDICTION_DATABASE_URL (secrets)", secret),
        ("DATABASE_URL (secrets)", legacy),
    )
    return url, source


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


def next_upcoming_fixture(
    rows: Iterable[Any], *, now: datetime | None = None
) -> Mapping[str, Any] | None:
    """The nearest future kick-off row, or ``None`` when no row is in the future.

    Deliberately unwindowed: the next match to watch is still the next match
    even when it is more than seven days away. A row with no parseable kick-off
    is not "now"; it stays undated and can never be the next match.
    """
    moment = now or datetime.now(UTC)
    candidates = [
        row
        for row in (rows or [])
        if isinstance(row, Mapping) and _kickoff(row) and _kickoff(row) >= moment
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda row: _kickoff(row))


def fixture_coverage(rows: Iterable[Any]) -> list[dict[str, Any]]:
    """Evidence coverage across the catalogue, one row per data pillar.

    Each pillar counts fixtures where the evidence exists and where it is
    missing, so "no team statistics" reads as a real absence, never as a zero
    share of nothing. ``state`` is ``ok``/``partial``/``missing`` for the matrix.
    """
    materialized = [row for row in (rows or []) if isinstance(row, Mapping)]
    total = len(materialized)

    def counts(present: Iterable[bool]) -> dict[str, Any]:
        present_count = sum(1 for flag in present if flag)
        missing = total - present_count
        if total == 0:
            state = "missing"
        elif missing == 0:
            state = "ok"
        elif present_count == 0:
            state = "missing"
        else:
            state = "partial"
        share = (present_count / total) if total else 0.0
        return {"present": present_count, "missing": missing, "state": state, "share": share}

    return [
        {
            "pillar": "Team statistics",
            **counts(int(row.get("team_statistic_count") or 0) > 0 for row in materialized),
        },
        {
            "pillar": "Player statistics",
            **counts(int(row.get("player_statistic_count") or 0) > 0 for row in materialized),
        },
        {
            "pillar": "Home tactical profile",
            **counts(row.get("home_tactical_profile_present") is True for row in materialized),
        },
        {
            "pillar": "Away tactical profile",
            **counts(row.get("away_tactical_profile_present") is True for row in materialized),
        },
        {
            "pillar": "Complete core inputs",
            **counts(row.get("core_input_status") == "core_inputs_present" for row in materialized),
        },
    ]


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
    from_date: "date | None" = None,
    to_date: "date | None" = None,
) -> list[Mapping[str, Any]]:
    """Apply the viewer filters; an empty filter value matches everything.

    ``readiness`` matches the readable phrase the reader picked, so a filter and
    the table it filters never disagree about how a stored code is spelled.
    ``period="Upcoming"`` keeps kick-offs from ``now`` to seven days later
    (inclusive), the window defined in ``fixture_windows``. A date bound applies
    to the UTC kick-off date; rows without a kick-off cannot match one and are
    therefore excluded, which the page states rather than hides.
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
            if not is_upcoming(row, now=moment):
                continue
        if from_date is not None or to_date is not None:
            kickoff = _kickoff(row)
            if kickoff is None:
                continue
            kickoff_date = kickoff.date()
            if from_date is not None and kickoff_date < from_date:
                continue
            if to_date is not None and kickoff_date > to_date:
                continue
        visible.append(row)
    return visible


def upcoming_count(rows: Iterable[Any], *, now: datetime | None = None) -> int:
    """How many rows kick off in the next 7 days, ignoring every other filter."""
    moment = now or datetime.now(UTC)
    total = 0
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if is_upcoming(row, now=moment):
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


# ===== Bookmarkable views =====

def query_value(st, name: str, default: str = "") -> str:
    """Read one query parameter as text; a repeated parameter takes the first."""
    try:
        value = st.query_params.get(name, default)
    except Exception:
        return default
    if isinstance(value, list):
        return str(value[0]) if value else default
    return str(value or default)


def initial_index(options: Sequence[str], value: str, *, default: int = 0) -> int:
    """The index of ``value`` in ``options``, or ``default`` when it is absent."""
    try:
        return list(options).index(value)
    except (ValueError, TypeError):
        return default


def parse_query_date(value: str) -> "date | None":
    """An ISO date from the URL, or ``None`` when it is absent or invalid."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def publish_query(st, mapping: Mapping[str, object], *, defaults: Mapping[str, object] | None = None) -> None:
    """Write filter state to the URL so a view is shareable, dropping defaults."""
    defaults = defaults or {}
    for name, value in mapping.items():
        text = "" if value is None else str(value)
        default = "" if defaults.get(name) is None else str(defaults.get(name))
        try:
            if not text or text == default:
                if name in st.query_params:
                    del st.query_params[name]
            else:
                st.query_params[name] = text
        except Exception:
            # A harness without query params must not break the page.
            continue


def date_bounds_text(from_date: "date | None", to_date: "date | None") -> str:
    """A readable date-range description for the applied-filters caption."""
    if from_date and to_date:
        return f"kick-off {from_date.isoformat()} to {to_date.isoformat()}"
    if from_date:
        return f"kick-off on or after {from_date.isoformat()}"
    if to_date:
        return f"kick-off on or before {to_date.isoformat()}"
    return ""


# ===== Feedback & Support validation =====

FEEDBACK_CATEGORIES = (
    "Bug report",
    "Feature request",
    "Incorrect data",
    "General feedback",
)
MIN_FEEDBACK_MESSAGE = 10
MAX_FEEDBACK_MESSAGE = 4000
MAX_FEEDBACK_FIXTURE_REF = 120
MAX_FEEDBACK_CONTACT = 200


def validate_feedback(
    category: str,
    message: str,
    *,
    page_name: str = "",
    fixture_ref: str = "",
    contact: str = "",
    page_key_by_title: Mapping[str, Any] | None = None,
) -> tuple[list[str], dict]:
    """Validate user feedback; returns (errors, redacted report payload)."""
    errors: list[str] = []
    message = str(message or "").strip()
    fixture_ref = str(fixture_ref or "").strip()
    contact = str(contact or "").strip()
    page_name = str(page_name or "").strip()

    if category not in FEEDBACK_CATEGORIES:
        errors.append("Choose a category for your report.")
    if len(message) < MIN_FEEDBACK_MESSAGE:
        errors.append(
            f"Your message is too short (at least {MIN_FEEDBACK_MESSAGE} characters)."
        )
    if len(message) > MAX_FEEDBACK_MESSAGE:
        errors.append(
            f"Your message is too long (at most {MAX_FEEDBACK_MESSAGE} characters)."
        )
    if len(fixture_ref) > MAX_FEEDBACK_FIXTURE_REF:
        errors.append("The fixture reference is too long.")
    if len(contact) > MAX_FEEDBACK_CONTACT:
        errors.append("The contact field is too long.")
    if errors:
        return errors, {}

    by_title = page_key_by_title if page_key_by_title is not None else PAGES_BY_TITLE
    page_ref = by_title.get(page_name)
    page_key = getattr(page_ref, "key", "") if page_ref is not None else str(page_ref or "")
    payload = {
        "kind": "user_feedback",
        "category": category,
        "message": redact_secrets(message),
        "page_key": page_key,
        "page_title": page_name,
        "fixture_reference": redact_secrets(fixture_ref),
        "contact": redact_secrets(contact),
        "build_tag": BUILD_TAG,
        "feedback_policy": (
            "User content is validated, length-limited and secret-redacted before "
            "archiving; no private prediction records or credentials are included."
        ),
    }
    return [], payload


# ===== Alerts & Updates computation =====

READY_CORE_INPUT_STATES = {"core_inputs_present", "core_inputs_ready"}


def fixture_is_upcoming(row: Mapping[str, Any], *, now: datetime | None = None) -> bool:
    """Whether a catalogue row kicks off after ``now`` (UTC by default)."""
    kickoff = row.get("kickoff_utc")
    if not kickoff:
        return False
    try:
        moment = datetime.fromisoformat(str(kickoff).replace("Z", "+00:00"))
    except ValueError:
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment > (now or datetime.now(UTC))


def alert_status_text(row: Mapping[str, Any]) -> str:
    """A readable readiness phrase for a catalogue row."""
    status = str(row.get("core_input_status") or "")
    return {
        "core_inputs_present": "ready",
        "core_inputs_ready": "ready",
        "core_inputs_missing": "missing core inputs",
        "core_inputs_partial": "partial core inputs",
    }.get(status, status or "unknown")


def build_alerts(
    rows: Iterable[Mapping[str, Any]],
    *,
    favourite_teams: Iterable[Any],
    favourite_competitions: Iterable[Any],
    now: datetime | None = None,
) -> list[dict]:
    """Alerts from a catalogue slice plus this session's favourites.

    Alerts are derived only from data the page already holds, sorted by kick-off
    so the nearest fixture with a favourite appears first.
    """
    teams = {
        str(value).strip().casefold()
        for value in favourite_teams
        if str(value).strip()
    }
    competitions = {
        str(value).strip().casefold()
        for value in favourite_competitions
        if str(value).strip()
    }
    alerts: list[dict] = []
    readiness_warnings: list[dict] = []

    for row in rows:
        if not isinstance(row, Mapping):
            continue
        home = str(row.get("home_team") or "").strip()
        away = str(row.get("away_team") or "").strip()
        competition = str(row.get("competition_name") or "").strip()
        fixture_id = str(row.get("fixture_id") or "")
        upcoming = fixture_is_upcoming(row, now=now)
        if not upcoming:
            continue
        kickoff_text = str(row.get("kickoff_utc") or "not yet scheduled")

        matching = [
            label
            for label in (home, away)
            if label and label.casefold() in teams
        ]
        if competition and competition.casefold() in competitions:
            matching.append(competition)
        if matching:
            for label in sorted(set(matching)):
                alerts.append(
                    {
                        "category": "fixture",
                        "level": "info",
                        "title": f"{home} v {away} is coming up",
                        "body": f"{competition or 'Competition'} · kick-off {kickoff_text}",
                        "href": f"/Match_Centre?fixture={quote_plus(fixture_id)}",
                        "sort": str(row.get("kickoff_utc") or "") or f"Z{label}",
                        "matches": (home, away, competition),
                    }
                )
        if matching and str(row.get("core_input_status") or "") not in READY_CORE_INPUT_STATES:
            readiness_warnings.append(
                {
                    "category": "readiness",
                    "level": "warn",
                    "title": f"{home} v {away} is not forecast-ready",
                    "body": (
                        f"{competition or 'Competition'} · {alert_status_text(row)} · "
                        f"kick-off {kickoff_text}"
                    ),
                    "href": f"/Match_Centre?fixture={quote_plus(fixture_id)}",
                    "sort": "B" + (str(row.get("kickoff_utc") or "") or "z"),
                    "matches": (home, away, competition),
                }
            )

    alerts.extend(readiness_warnings)
    return sorted(alerts, key=lambda item: item.get("sort") or "")
