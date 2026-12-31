"""Read-only fixture picker for the Streamlit app (Neon-era module naming retained historically).

The app reads only ``openfooty.v_prediction_*`` views through a dedicated
read-only role. It never reads staging tables, canonical base tables or writes
to the database.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Mapping

import pandas as pd

from database_connection import READONLY_DATABASE_URL_ENV, readonly_database_url
from openfooty_neon_cache import cached_read, last_fetched_at
import ui_shared
from ui_shared import (
    clear_filters_button,
    display_frame,
    refresh_button,
    show_refresh_feedback,
    status_label,
)
from openfooty_neon_reader import (
    OpenFootyNeonReadError,
    load_fixture_catalogue,
    load_fixture_evidence,
)

DATABASE_SECRET = READONLY_DATABASE_URL_ENV
CATALOGUE_STATE = "openfooty_neon_fixtures"
SELECTED_STATE = "openfooty_neon_selected_fixture"
FILTER_COMPETITION = "openfooty_neon_competition"
FILTER_PERIOD = "openfooty_neon_period"
FILTER_SORT = "openfooty_neon_sort"
FILTER_TEAM = "openfooty_neon_team"
FILTER_KEYS = (FILTER_COMPETITION, FILTER_PERIOD, FILTER_SORT, FILTER_TEAM)
PERIODS = ui_shared.PERIODS
CATALOGUE_LIMIT = 1000


def configured_database_url(st) -> str:
    """Return the app's read-only Neon URL without exposing it in the UI."""
    return readonly_database_url(st.secrets)


def visible_fixtures(
    fixtures: list[dict],
    *,
    competition: str = ui_shared.ALL_COMPETITIONS,
    team: str = "",
    period: str = ui_shared.ALL_PERIODS,
    now: datetime | None = None,
) -> list[dict]:
    """Apply display filters without changing readiness or prediction state."""
    return list(
        ui_shared.filter_rows(
            fixtures, competition=competition, team=team, period=period, now=now
        )
    )


def fixture_label(row: dict) -> str:
    return (
        f"{row.get('home_team')} vs {row.get('away_team')} · "
        f"{str(row.get('kickoff_utc') or 'kickoff unknown')[:16]} · "
        f"{str(row.get('fixture_id') or '')[:8]}"
    )


def numeric_column(values: list) -> list:
    """One numeric dtype for a display column, or text when it is not numeric.

    A NUMERIC column arrives from psycopg as ``Decimal``, and one column can mix
    ``Decimal`` with ``None`` and text across metrics. Handing that to Arrow
    raises a conversion error at render time, so each column is normalised once.
    """
    numbers: list[float | None] = []
    for value in values:
        if value is None or (isinstance(value, str) and not value.strip()):
            numbers.append(None)
            continue
        if isinstance(value, bool):
            return [str(item) if item is not None else None for item in values]
        try:
            numbers.append(float(value))
        except (TypeError, ValueError):
            return [str(item) if item is not None else None for item in values]
    return pd.array(numbers, dtype="Float64")


def yes_no(value: Any) -> str:
    """A stored boolean as a word: ``True`` is a Python value, not a label."""
    if value is True:
        return "Yes"
    if value is False:
        return "No"
    return "unknown"


def fixture_table_rows(rows: list[dict]) -> list[dict]:
    """The catalogue rows as stored facts, shared by the picker and Data page.

    Values stay as the database returns them so a filter, a test and a reader all
    reason about the same thing; ``fixture_display_rows`` is what a page renders.
    """
    return [
        {
            "Home": row.get("home_team"),
            "Away": row.get("away_team"),
            "Kickoff UTC": row.get("kickoff_utc"),
            "Competition": row.get("competition_name"),
            "Season": row.get("season_name"),
            "Lifecycle": row.get("lifecycle_status"),
            "Core inputs": row.get("core_input_status"),
            "Team stats": row.get("team_statistic_count"),
            "Player stats": row.get("player_statistic_count"),
            "Home profile": row.get("home_tactical_profile_present"),
            "Away profile": row.get("away_tactical_profile_present"),
        }
        for row in rows
    ]


def fixture_display_rows(rows: list[dict]) -> list[dict]:
    """The catalogue rows a reader sees: codes and booleans spelled out.

    The evidence header already reads "core inputs present" while the table used
    to print "core_inputs_present" for the same fixture on the same scroll.
    """
    return [
        {
            **row,
            "Lifecycle": status_label(row.get("Lifecycle")),
            "Core inputs": status_label(row.get("Core inputs")),
            "Home profile": yes_no(row.get("Home profile")),
            "Away profile": yes_no(row.get("Away profile")),
        }
        for row in fixture_table_rows(rows)
    ]


def readiness_options(rows: list[dict]) -> list[str]:
    """Core-input states as readable phrases, for a filter the reader can read."""
    return sorted({status_label(row.get("core_input_status")) for row in rows})


def showing_text(visible: list, fixtures: list) -> str:
    """The count caption both catalogue surfaces show, worded once."""
    return (
        f"Showing {len(visible)} of {len(fixtures)} real fixtures "
        "from the latest season per competition"
    )


def render_read_error(st, error: OpenFootyNeonReadError) -> None:
    st.error(str(error))
    diagnostics = getattr(error, "diagnostics", None)
    if diagnostics:
        with st.expander("Technical diagnostics (safe to share)", expanded=True):
            st.json(diagnostics)
            st.caption(
                "These fields contain no password, full connection string, SQL text, "
                "or raw database error message."
            )


def render_fixture_evidence(st, detail: Mapping[str, Any]) -> None:
    """Render one fixture's evidence tabs.

    The single implementation for both the picker and ``views/3``: the two views
    had drifted, and the richer formatting plus the readiness preflight now live
    here.
    """
    fixture = detail.get("fixture") or {}
    st.subheader(f"{fixture.get('home_team')} vs {fixture.get('away_team')}")
    st.write(
        f"{fixture.get('competition_name')} · {fixture.get('season_name')} · "
        f"{fixture.get('kickoff_utc')}"
    )
    st.write(
        f"Match state: **{status_label(fixture.get('lifecycle_status'))}** · "
        f"Kick-off: **{status_label(fixture.get('schedule_status'))}** · "
        f"Model inputs: **{status_label(fixture.get('core_input_status'))}**"
    )
    if fixture.get("core_input_status") == "core_inputs_present":
        st.info(
            "Core inputs are present. Prediction execution remains blocked until "
            "the approved model component evidence contract is available in Neon."
        )
    else:
        st.warning(
            "Prediction is blocked because the model's mandatory inputs are not "
            "present. Missing values are not imputed."
        )
    caveats = evidence_caveats(fixture)
    if caveats:
        st.warning(
            "Recorded evidence is partial: "
            + ", ".join(caveats)
            + ". Those components cannot be scored, so this fixture has no forecast "
            "even where the aggregate input status reports inputs as present."
        )

    st.subheader("Readiness preflight")
    preflight = pd.DataFrame(
        [
            {"Measure": "Home prior results", "Value": fixture.get("home_last10_result_matches")},
            {"Measure": "Home prior statistical matches", "Value": fixture.get("home_last10_stat_matches")},
            {"Measure": "Away prior results", "Value": fixture.get("away_last10_result_matches")},
            {"Measure": "Away prior statistical matches", "Value": fixture.get("away_last10_stat_matches")},
            {"Measure": "Accepted team-stat rows", "Value": fixture.get("team_statistic_count")},
            {"Measure": "Player-stat rows", "Value": fixture.get("player_statistic_count")},
            {"Measure": "Schedule evidence ID", "Value": str(fixture.get("schedule_evidence_id") or "—")},
        ]
    )
    # This is a heterogeneous display column (counts plus an evidence UUID).
    # Normalize the whole column so Arrow never infers an integer type for it.
    preflight["Value"] = preflight["Value"].astype("string")
    st.dataframe(preflight, width="stretch", hide_index=True)

    # Five labels share one row; at 390 pixels the old set rendered 400 pixels
    # inside a 324-358 pixel container, hiding the Tactics tab.
    result_tab, team_tab, player_tab, availability_tab, tactical_tab = st.tabs(
        ["Result", "Team", "Player", "Availability", "Tactics"]
    )
    with result_tab:
        rows = detail.get("results") or []
        if rows:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Score": f"{row.get('home_score')}–{row.get('away_score')}",
                            "Basis": row.get("result_basis"),
                            "Valid at": row.get("valid_at"),
                            "Observed": row.get("observed_at"),
                            "Evidence": row.get("source_url"),
                            "Evidence ID": row.get("evidence_id"),
                        }
                        for row in rows
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
            st.caption(
                "Valid at and Observed record when the evidence was read, not when "
                "the match was played; the kick-off time is shown above the tabs."
            )
        else:
            st.info("No accepted result is exposed for this fixture.")
    with team_tab:
        rows = detail.get("team_statistics") or []
        if rows:
            frame = pd.DataFrame(
                [
                    {
                        "Team": row.get("team_name"),
                        "Metric": row.get("metric_name"),
                        "Value": row.get("numeric_value"),
                        "Unit": row.get("unit"),
                        "Observed": row.get("observed_at"),
                        "Evidence": row.get("source_url"),
                    }
                    for row in rows
                ]
            )
            frame["Value"] = numeric_column(list(frame["Value"]))
            st.dataframe(frame, width="stretch", hide_index=True)
        else:
            st.info("No team statistics are exposed for this fixture.")
    with player_tab:
        rows = detail.get("player_statistics") or []
        if rows:
            frame = pd.DataFrame(
                [
                    {
                        "Player": row.get("player_name"),
                        "Team": row.get("team_name"),
                        "Metric": row.get("metric_name"),
                        "Value": row.get("numeric_value"),
                        "Unit": row.get("unit"),
                        "Observed": row.get("observed_at"),
                        "Evidence": row.get("source_url"),
                    }
                    for row in rows
                ]
            )
            frame["Value"] = numeric_column(list(frame["Value"]))
            st.dataframe(frame, width="stretch", hide_index=True)
        else:
            st.info("No player statistics are exposed for this fixture.")
    with availability_tab:
        rows = detail.get("availability") or []
        if rows:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Player": row.get("player_name"),
                            "Team": row.get("team_name"),
                            "Event": row.get("event_type"),
                            "Status": row.get("availability_status"),
                            "Reason": row.get("reason"),
                            "Return from": row.get("expected_return_from"),
                            "Return to": row.get("expected_return_to"),
                            "Observed": row.get("observed_at"),
                            "Evidence": row.get("source_url"),
                        }
                        for row in rows
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No availability events are exposed for either team.")
    with tactical_tab:
        profiles = detail.get("tactical_profiles") or []
        if profiles:
            for profile in profiles:
                st.markdown(
                    f"**{profile.get('team_name')}** · "
                    f"{profile.get('profile_version')} · "
                    f"confidence {profile.get('confidence')}"
                )
                with st.expander("Raw profile"):
                    st.json(profile.get("profile") or {})
                st.caption(
                    f"Observed: {profile.get('observed_at')} · "
                    f"Evidence: {profile.get('source_url') or 'not supplied'}"
                )
        else:
            st.info("No tactical team profiles are exposed for either team.")
        st.subheader("Tactical assessments")
        assessments = detail.get("tactical_assessments") or []
        if assessments:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Team": row.get("team_name"),
                            "Dimension": row.get("dimension_name") or row.get("dimension_key"),
                            "Assessment": json.dumps(row.get("assessment_value"), ensure_ascii=False),
                            "Confidence": row.get("confidence"),
                            "Method": row.get("method_version"),
                            "Observed": row.get("observed_at"),
                            "Evidence": row.get("source_url"),
                        }
                        for row in assessments
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No tactical assessments are exposed for this fixture.")


def catalogue_is_truncated(fixtures: list) -> bool:
    """True when the row cap was hit, so the view is missing older fixtures."""
    return len(fixtures) >= CATALOGUE_LIMIT


def _count(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def evidence_caveats(fixture: Mapping[str, Any]) -> list[str]:
    """Components with no recorded evidence, whatever the aggregate status says.

    The catalogue's core_input_status is a single flag. It says some inputs are
    present, not that every component the model weights needs is scoreable.
    """
    caveats: list[str] = []
    if not _count(fixture.get("team_statistic_count")):
        caveats.append("no team-statistic rows")
    if not _count(fixture.get("player_statistic_count")):
        caveats.append("no player-statistic rows")
    for side in ("home", "away"):
        if not _count(fixture.get(f"{side}_last10_result_matches")):
            caveats.append(f"no prior results for the {side} side")
    return caveats


# Kept so callers of the old private name keep working; the implementation is
# shared with the Data page through ui_shared.
_status_label = status_label


def render_openfooty_neon_picker(
    st,
    *,
    database_url: str | None = None,
    catalogue_loader=load_fixture_catalogue,
    evidence_loader=load_fixture_evidence,
    explain_missing_url: bool = False,
) -> None:
    """Render the read-only Neon fixture catalogue and evidence browser.

    ``explain_missing_url`` lets a host page own the "not configured" message:
    the homepage already reports it in its status line, and two messages for one
    condition is how a reader loses track of what to fix.
    """
    with st.expander("Fixture browser — read-only", expanded=True):
        st.caption(
            "Reads only the versioned openfooty.v_prediction_* views through the "
            "dedicated read-only app role. It never reads staging tables, writes "
            "to Neon, invokes the model or creates a prediction."
        )
        url = database_url if database_url is not None else configured_database_url(st)
        if not url:
            if explain_missing_url:
                st.info(
                    f"Add {DATABASE_SECRET} to Streamlit Secrets to enable the "
                    "read-only OpenFooty Neon fixture picker."
                )
            return

        show_refresh_feedback(st)
        refresh_button(
            st,
            key="openfooty_neon_refresh",
            clear_keys=(CATALOGUE_STATE, SELECTED_STATE),
        )
        try:
            with st.spinner("Reading the OpenFooty prediction views…"):
                st.session_state[CATALOGUE_STATE] = cached_read(
                    st,
                    url,
                    "fixture_catalogue",
                    lambda: catalogue_loader(url),
                    params={"limit": CATALOGUE_LIMIT},
                )
        except OpenFootyNeonReadError as error:
            render_read_error(st, error)
            return
        except Exception as error:  # noqa: BLE001 - surface safe error class
            st.error(f"Neon fixture load failed ({type(error).__name__}).")
            return

        fixtures = st.session_state.get(CATALOGUE_STATE)
        if not isinstance(fixtures, list):
            st.info("Refresh to load the canonical fixture catalogue from Neon.")
            return
        if last_fetched_at(st):
            st.caption(f"Last fetched (UTC): {last_fetched_at(st)}")
        if not fixtures:
            st.info("The Neon prediction views returned no real fixtures.")
            return

        competitions = ui_shared.competition_options(fixtures)
        columns = st.columns(3)
        with columns[0]:
            competition = st.selectbox(
                "Competition", [ui_shared.ALL_COMPETITIONS, *competitions],
                key=FILTER_COMPETITION,
            )
        with columns[1]:
            period = st.selectbox("Fixture period", PERIODS, key=FILTER_PERIOD)
        with columns[2]:
            ordering = st.selectbox(
                "Sort by", ui_shared.SORT_OPTIONS, key=FILTER_SORT
            )
        team = st.text_input("Filter by team", key=FILTER_TEAM)

        clear_filters_button(
            st,
            key="openfooty_neon_clear_filters",
            clear_keys=FILTER_KEYS,
        )
        visible = ui_shared.sort_rows(
            visible_fixtures(
                fixtures, competition=competition, team=team, period=period
            ),
            ordering,
        )
        st.caption(showing_text(visible, fixtures))
        if catalogue_is_truncated(fixtures):
            st.warning(
                f"The catalogue stopped at the {CATALOGUE_LIMIT}-fixture cap, so "
                "older fixtures are missing. Narrow the competition filter to see them."
            )
        if not visible:
            if period == ui_shared.PERIOD_UPCOMING and not ui_shared.upcoming_count(fixtures):
                # An empty upcoming list is a statement about the catalogue, not
                # about the filters, and the two need different fixes.
                st.info(
                    "The catalogue holds no fixtures kicking off in the next 7 days "
                    "for the current competition scope. Completed fixtures are "
                    "listed under Fixture period: Completed."
                )
            else:
                st.info("No fixture matches the current filters.")
            return

        st.dataframe(
            display_frame(fixture_display_rows(visible)),
            width="stretch",
            hide_index=True,
        )
        labels = {fixture_label(row): row["fixture_id"] for row in visible}
        st.caption("Type in the box to search the list.")
        selected_label = st.selectbox(
            "Inspect fixture evidence", list(labels), key=SELECTED_STATE
        )
        selected_id = labels[selected_label]
        try:
            with st.spinner("Loading selected fixture evidence…"):
                detail = cached_read(
                    st,
                    url,
                    "fixture_evidence",
                    lambda: evidence_loader(url, selected_id),
                    params={"fixture_id": selected_id},
                )
        except OpenFootyNeonReadError as error:
            render_read_error(st, error)
            return
        except Exception as error:  # noqa: BLE001 - surface safe error class
            st.error(f"Neon evidence load failed ({type(error).__name__}).")
            return
        render_fixture_evidence(st, detail)

    st.caption(
        "Security: the app role has SELECT on openfooty.v_prediction_* only. "
        "Queries are read-only with a bounded timeout."
    )
