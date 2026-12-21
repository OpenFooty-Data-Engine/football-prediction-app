"""Read-only browser for the canonical OpenFooty Neon prediction views."""
from __future__ import annotations

import json
from datetime import UTC, datetime

import pandas as pd
import streamlit as st

from openfooty_contract_drift import check_contract_drift
from openfooty_neon_cache import cached_read, clear_cache, last_fetched_at
from openfooty_neon_picker_ui import render_read_error
from openfooty_neon_reader import (
    OpenFootyNeonReadError,
    load_fixture_catalogue,
    load_fixture_evidence,
)

st.set_page_config(page_title="OpenFooty Data", page_icon="🗄️", layout="centered")
st.title("🗄️ OpenFooty Data")
st.caption(
    "Read-only view of canonical fixtures, results, statistics, availability and "
    "tactical evidence stored in Neon. This page does not score or predict matches."
)

try:
    database_url = str(
        st.secrets.get("OPENFOOTY_APP_READONLY_DATABASE_URL", "") or ""
    ).strip()
except Exception:  # noqa: BLE001 - Streamlit secrets may raise any error
    database_url = ""

if not database_url:
    st.warning(
        "The Neon data connection is not configured. Add "
        "OPENFOOTY_APP_READONLY_DATABASE_URL to Streamlit Secrets using the "
        "read-only OpenFooty app role."
    )
    st.stop()

if st.button("Refresh data", key="openfooty_data_refresh"):
    clear_cache(st)

try:
    with st.spinner("Reading the OpenFooty database views…"):
        fixtures = cached_read(
            st,
            database_url,
            "fixture_catalogue",
            lambda: load_fixture_catalogue(database_url),
            params={"limit": 1000},
        )
except OpenFootyNeonReadError as error:
    render_read_error(st, error)
    st.stop()
except Exception as error:  # noqa: BLE001 - surface safe error class
    st.error(f"Neon data could not be loaded ({type(error).__name__}).")
    st.stop()

if not fixtures:
    st.info("The Neon prediction views returned no real fixtures.")
    st.stop()

if last_fetched_at(st):
    st.caption(f"Last fetched (UTC): {last_fetched_at(st)}")

drift = cached_read(
    st,
    database_url,
    "contract_drift",
    lambda: check_contract_drift(database_url),
)
if drift["status"] == "pass":
    st.caption("Contract drift: pass")
elif drift["status"] == "warn":
    st.warning("Contract drift: warning — unexpected extra columns were found.")
else:
    st.error(
        "Contract drift: fail — the Neon view columns do not match the app contract."
    )
    with st.expander("Contract drift details", expanded=True):
        st.json(drift)

now = datetime.now(UTC)
upcoming = [
    row for row in fixtures
    if row.get("kickoff_utc") is not None
    and pd.Timestamp(row["kickoff_utc"]).to_pydatetime() >= now
]
completed = [row for row in fixtures if row.get("lifecycle_status") == "completed"]
upcoming_core = [
    row for row in upcoming if row.get("core_input_status") == "core_inputs_present"
]
team_stat_total = sum(int(row.get("team_statistic_count") or 0) for row in fixtures)
player_stat_total = sum(int(row.get("player_statistic_count") or 0) for row in fixtures)

metrics = st.columns(3)
metrics[0].metric("Real fixtures", len(fixtures))
metrics[1].metric("Completed", len(completed))
metrics[2].metric("Upcoming", len(upcoming))
metrics = st.columns(3)
metrics[0].metric("Upcoming core-input ready", f"{len(upcoming_core)}/{len(upcoming)}")
metrics[1].metric("Team-stat rows", team_stat_total)
metrics[2].metric("Player-stat rows", player_stat_total)

st.caption(
    "The core-input status is a data-completeness check, not permission to run a "
    "prediction. Missing model-component scores and other model gates remain separate."
)

competition_names = sorted({str(row.get("competition_name") or "") for row in fixtures})
filter_columns = st.columns(2)
with filter_columns[0]:
    selected_competition = st.selectbox(
        "Competition", ["All competitions", *competition_names]
    )
with filter_columns[1]:
    period = st.selectbox(
        "Fixture period", ["All fixtures", "Upcoming", "Completed"]
    )
team_filter = st.text_input("Filter by team")
readiness_options = sorted({
    str(row.get("core_input_status") or "unknown") for row in fixtures
})
readiness_filter = st.selectbox(
    "Core-input status", ["All statuses", *readiness_options]
)

visible = list(fixtures)
if selected_competition != "All competitions":
    visible = [
        row for row in visible
        if row.get("competition_name") == selected_competition
    ]
if period == "Upcoming":
    visible = [row for row in visible if row in upcoming]
elif period == "Completed":
    visible = [row for row in visible if row.get("lifecycle_status") == "completed"]
if team_filter.strip():
    needle = team_filter.strip().casefold()
    visible = [
        row for row in visible
        if needle in str(row.get("home_team") or "").casefold()
        or needle in str(row.get("away_team") or "").casefold()
    ]
if readiness_filter != "All statuses":
    visible = [
        row for row in visible
        if row.get("core_input_status") == readiness_filter
    ]

st.subheader("Fixture catalogue")
st.caption(
    f"Showing {len(visible)} of {len(fixtures)} real fixtures "
    "from the latest season per competition"
)
if visible:
    st.dataframe(
        pd.DataFrame([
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
            for row in visible
        ]),
        use_container_width=True,
        hide_index=True,
    )
    labels = {
        (
            f"{row.get('home_team')} vs {row.get('away_team')} · "
            f"{str(row.get('kickoff_utc') or '')[:16]} · "
            f"{str(row.get('fixture_id') or '')[:8]}"
        ): row["fixture_id"]
        for row in visible
    }
    selected_label = st.selectbox("Inspect fixture evidence", list(labels))
    selected_id = labels[selected_label]
    try:
        with st.spinner("Loading selected fixture evidence…"):
            detail = cached_read(
                st,
                database_url,
                "fixture_evidence",
                lambda: load_fixture_evidence(database_url, selected_id),
                params={"fixture_id": selected_id},
            )
    except OpenFootyNeonReadError as error:
        render_read_error(st, error)
        st.stop()

    fixture = detail["fixture"]
    st.subheader(
        f"{fixture.get('home_team')} vs {fixture.get('away_team')}"
    )
    st.write(
        f"{fixture.get('competition_name')} · {fixture.get('season_name')} · "
        f"{fixture.get('kickoff_utc')}"
    )
    st.write(
        f"Lifecycle: **{fixture.get('lifecycle_status')}** · "
        f"Schedule: **{fixture.get('schedule_status')}** · "
        f"Core inputs: **{fixture.get('core_input_status')}**"
    )
    st.subheader("Readiness preflight")
    readiness_rows = [
        {"Measure": "Home prior results", "Value": fixture.get("home_last10_result_matches")},
        {"Measure": "Home prior statistical matches", "Value": fixture.get("home_last10_stat_matches")},
        {"Measure": "Away prior results", "Value": fixture.get("away_last10_result_matches")},
        {"Measure": "Away prior statistical matches", "Value": fixture.get("away_last10_stat_matches")},
        {"Measure": "Accepted team-stat rows", "Value": fixture.get("team_statistic_count")},
        {"Measure": "Player-stat rows", "Value": fixture.get("player_statistic_count")},
        {"Measure": "Schedule evidence ID", "Value": fixture.get("schedule_evidence_id")},
    ]
    st.dataframe(pd.DataFrame(readiness_rows), use_container_width=True, hide_index=True)

    result_tab, team_tab, player_tab, availability_tab, tactical_tab = st.tabs(
        ["Result", "Team statistics", "Player statistics", "Availability", "Tactics"]
    )
    with result_tab:
        rows = detail["results"]
        if rows:
            st.dataframe(pd.DataFrame([
                {
                    "Score": f"{row.get('home_score')}–{row.get('away_score')}",
                    "Basis": row.get("result_basis"),
                    "Valid at": row.get("valid_at"),
                    "Observed": row.get("observed_at"),
                    "Evidence": row.get("source_url"),
                    "Evidence ID": row.get("evidence_id"),
                }
                for row in rows
            ]), use_container_width=True, hide_index=True)
        else:
            st.info("No accepted result is exposed for this fixture.")
    with team_tab:
        rows = detail["team_statistics"]
        if rows:
            st.dataframe(pd.DataFrame([
                {
                    "Team": row.get("team_name"),
                    "Metric": row.get("metric_name"),
                    "Value": row.get("numeric_value"),
                    "Unit": row.get("unit"),
                    "Observed": row.get("observed_at"),
                    "Evidence": row.get("source_url"),
                }
                for row in rows
            ]), use_container_width=True, hide_index=True)
        else:
            st.info("No team statistics are exposed for this fixture.")
    with player_tab:
        rows = detail["player_statistics"]
        if rows:
            st.dataframe(pd.DataFrame([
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
            ]), use_container_width=True, hide_index=True)
        else:
            st.info("No player statistics are exposed for this fixture.")
    with availability_tab:
        rows = detail["availability"]
        if rows:
            st.dataframe(pd.DataFrame([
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
            ]), use_container_width=True, hide_index=True)
        else:
            st.info("No availability events are exposed for either team.")
    with tactical_tab:
        profiles = detail["tactical_profiles"]
        if profiles:
            for profile in profiles:
                st.markdown(
                    f"**{profile.get('team_name')}** · "
                    f"{profile.get('profile_version')} · "
                    f"confidence {profile.get('confidence')}"
                )
                st.json(profile.get("profile") or {})
                st.caption(
                    f"Observed: {profile.get('observed_at')} · "
                    f"Evidence: {profile.get('source_url') or 'not supplied'}"
                )
        else:
            st.info("No tactical team profiles are exposed for either team.")
        assessments = detail["tactical_assessments"]
        st.markdown("**Tactical assessments**")
        if assessments:
            st.dataframe(pd.DataFrame([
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
            ]), use_container_width=True, hide_index=True)
        else:
            st.info("No tactical assessments are exposed for this fixture.")
else:
    st.info("No fixtures match the current filters.")

st.divider()
st.caption(
    "Security: this page uses a dedicated Neon login that inherits SELECT access "
    "to the openfooty.v_prediction_* views only. All queries run read-only with "
    "bounded result sizes. It cannot read canonical base tables or write data."
)
