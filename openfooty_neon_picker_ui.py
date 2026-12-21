"""Neon-first read-only fixture picker for the Streamlit app.

The app reads only ``openfooty.v_prediction_*`` views through a dedicated
read-only role. It never reads staging tables, canonical base tables or writes
to the database.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime

import pandas as pd

from openfooty_neon_cache import cached_read, clear_cache, last_fetched_at
from openfooty_neon_reader import (
    OpenFootyNeonReadError,
    load_fixture_catalogue,
    load_fixture_evidence,
)

DATABASE_SECRET = "OPENFOOTY_APP_READONLY_DATABASE_URL"
CATALOGUE_STATE = "openfooty_neon_fixtures"
SELECTED_STATE = "openfooty_neon_selected_fixture"
PERIODS = ("All fixtures", "Upcoming", "Completed")


def configured_database_url(st) -> str:
    """Return the app's read-only Neon URL without exposing it in the UI."""
    try:
        return str(st.secrets.get(DATABASE_SECRET, "") or "").strip()
    except Exception:  # noqa: BLE001 - Streamlit secrets may raise any error
        return ""


def visible_fixtures(
    fixtures: list[dict],
    *,
    competition: str = "All competitions",
    team: str = "",
    period: str = "All fixtures",
) -> list[dict]:
    """Apply display filters without changing readiness or prediction state."""
    rows = list(fixtures)
    if competition != "All competitions":
        rows = [row for row in rows if row.get("competition_name") == competition]
    needle = team.strip().casefold()
    if needle:
        rows = [
            row for row in rows
            if needle in str(row.get("home_team") or "").casefold()
            or needle in str(row.get("away_team") or "").casefold()
        ]
    if period == "Upcoming":
        now = datetime.now(UTC)
        rows = [
            row for row in rows
            if row.get("kickoff_utc") is not None
            and pd.Timestamp(row["kickoff_utc"]).to_pydatetime() >= now
        ]
    elif period == "Completed":
        rows = [row for row in rows if row.get("lifecycle_status") == "completed"]
    return rows


def fixture_label(row: dict) -> str:
    return (
        f"{row.get('home_team')} vs {row.get('away_team')} · "
        f"{str(row.get('kickoff_utc') or 'kickoff unknown')[:16]} · "
        f"{str(row.get('fixture_id') or '')[:8]}"
    )


def fixture_table_rows(rows: list[dict]) -> list[dict]:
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


def _render_evidence(st, detail: dict) -> None:
    fixture = detail["fixture"]
    st.subheader(f"{fixture.get('home_team')} vs {fixture.get('away_team')}")
    st.write(
        f"{fixture.get('competition_name')} · {fixture.get('season_name')} · "
        f"{fixture.get('kickoff_utc')}"
    )
    st.write(
        f"Lifecycle: **{fixture.get('lifecycle_status')}** · "
        f"Schedule: **{fixture.get('schedule_status')}** · "
        f"Core inputs: **{fixture.get('core_input_status')}**"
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

    result_tab, team_tab, player_tab, availability_tab, tactical_tab = st.tabs(
        ["Result", "Team statistics", "Player statistics", "Availability", "Tactics"]
    )
    with result_tab:
        rows = detail.get("results") or []
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("No accepted result is exposed for this fixture.")
    with team_tab:
        rows = detail.get("team_statistics") or []
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("No team statistics are exposed for this fixture.")
    with player_tab:
        rows = detail.get("player_statistics") or []
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("No player statistics are exposed for this fixture.")
    with availability_tab:
        rows = detail.get("availability") or []
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("No availability events are exposed for either team.")
    with tactical_tab:
        st.markdown("**Tactical profiles**")
        profiles = detail.get("tactical_profiles") or []
        if profiles:
            st.json(json.loads(json.dumps(profiles, default=str)))
        else:
            st.info("No tactical profiles are exposed for either team.")
        st.markdown("**Tactical assessments**")
        assessments = detail.get("tactical_assessments") or []
        if assessments:
            st.dataframe(pd.DataFrame(assessments), use_container_width=True, hide_index=True)
        else:
            st.info("No tactical assessments are exposed for this fixture.")


def render_openfooty_neon_picker(
    st,
    *,
    database_url: str | None = None,
    catalogue_loader=load_fixture_catalogue,
    evidence_loader=load_fixture_evidence,
) -> None:
    """Render the read-only Neon fixture catalogue and evidence browser."""
    with st.expander("OpenFooty Neon canonical data — read-only", expanded=True):
        st.caption(
            "Reads only the versioned openfooty.v_prediction_* views through the "
            "dedicated read-only app role. It never reads staging tables, writes "
            "to Neon, invokes the model or creates a prediction."
        )
        url = database_url if database_url is not None else configured_database_url(st)
        if not url:
            st.info(
                f"Add {DATABASE_SECRET} to Streamlit Secrets to enable the read-only "
                "OpenFooty Neon fixture picker."
            )
            return

        if st.button("Refresh Neon fixtures", key="openfooty_neon_refresh"):
            clear_cache(st)
            st.session_state.pop(CATALOGUE_STATE, None)
            st.session_state.pop(SELECTED_STATE, None)
        try:
            with st.spinner("Reading the OpenFooty prediction views…"):
                st.session_state[CATALOGUE_STATE] = cached_read(
                    st,
                    url,
                    "fixture_catalogue",
                    lambda: catalogue_loader(url),
                    params={"limit": 1000},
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

        competitions = sorted({
            str(row.get("competition_name") or "") for row in fixtures
        })
        columns = st.columns(2)
        with columns[0]:
            competition = st.selectbox(
                "Competition", ["All competitions", *competitions],
                key="openfooty_neon_competition",
            )
        with columns[1]:
            period = st.selectbox("Fixture period", PERIODS, key="openfooty_neon_period")
        team = st.text_input("Filter by team", key="openfooty_neon_team")

        visible = visible_fixtures(
            fixtures, competition=competition, team=team, period=period
        )
        st.caption(
            f"Showing {len(visible)} of {len(fixtures)} real fixtures "
            "from the latest season per competition"
        )
        if not visible:
            st.info("No fixture matches the current filters.")
            return

        st.dataframe(
            pd.DataFrame(fixture_table_rows(visible)),
            use_container_width=True,
            hide_index=True,
        )
        labels = {fixture_label(row): row["fixture_id"] for row in visible}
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
        _render_evidence(st, detail)

    st.caption(
        "Security: the app role has SELECT on openfooty.v_prediction_* only. "
        "Queries are read-only with a bounded timeout."
    )
