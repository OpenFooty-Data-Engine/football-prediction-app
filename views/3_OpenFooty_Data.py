"""OpenFooty Data: browse the canonical fixtures and inspect one fixture's evidence.

This is the evidence surface: results, team and player statistics, availability and
tactical profiles, with the provenance of each. It does not score or predict, and
it never writes.
"""
from __future__ import annotations

import streamlit as st

from navigation_registry import breadcrumb_trail

from database_connection import READONLY_DATABASE_URL_ENV, readonly_database_url
from fixture_windows import split_by_kickoff
from openfooty_neon_cache import cached_read, last_fetched_at
from openfooty_neon_picker_ui import (
    CATALOGUE_LIMIT,
    catalogue_is_truncated,
    fixture_display_rows,
    fixture_label,
    readiness_options,
    render_fixture_evidence,
    render_read_error,
    showing_text,
)
from openfooty_neon_reader import OpenFootyNeonReadError, load_fixture_evidence
from ui_shared import (
    ALL_COMPETITIONS,
    ALL_STATUSES,
    PERIOD_COMPLETED,
    PERIOD_UPCOMING,
    PERIODS,
    clear_filters_button,
    competition_options,
    display_frame,
    fixture_coverage,
    filter_rows,
    load_catalogue,
    refresh_button,
    show_refresh_feedback,
)
from ui_theme import (
    breadcrumbs,
    coverage_table,
    empty_state,
    hero,
    inject,
    note,
    render,
    section,
)

FILTER_COMPETITION = "openfooty_data_competition"
FILTER_PERIOD = "openfooty_data_period"
FILTER_TEAM = "openfooty_data_team"
FILTER_STATUS = "openfooty_data_status"
FILTER_KEYS = (FILTER_COMPETITION, FILTER_PERIOD, FILTER_TEAM, FILTER_STATUS)

st.set_page_config(page_title="OpenFooty Data — OpenFooty", layout="wide")
inject(st, active="data", page_key="data")

render(st, breadcrumbs(breadcrumb_trail("data")))

render(
    st,
    hero(
        "OpenFooty Data",
        "Read-only view of canonical fixtures, results, statistics, availability and "
        "tactical evidence. This page does not score or predict matches.",
        eyebrow="Data",
    ),
)

database_url = readonly_database_url(st.secrets)

if not database_url:
    st.warning(
        "The Neon data connection is not configured. Add "
        f"{READONLY_DATABASE_URL_ENV} to Streamlit Secrets using the "
        "read-only OpenFooty app role."
    )
    st.stop()

show_refresh_feedback(st)
refresh_button(st, key="openfooty_data_refresh")

try:
    with st.spinner("Reading the OpenFooty database views…"):
        fixtures = load_catalogue(st, database_url, limit=CATALOGUE_LIMIT)
except OpenFootyNeonReadError as error:
    render_read_error(st, error)
    st.stop()
except Exception as error:  # noqa: BLE001 - surface safe error class
    st.error(f"Neon data could not be loaded ({type(error).__name__}).")
    st.stop()

if not fixtures:
    render(
        st,
        empty_state(
            "The prediction views returned no real fixtures",
            "The catalogue is empty. This is a statement about the views, not about "
            "your filters.",
            action_href="/System_Information",
            action_label="Check the data source",
        ),
    )
    st.stop()

if last_fetched_at(st):
    st.caption(f"Last fetched (UTC): {last_fetched_at(st)}")

window = split_by_kickoff(fixtures)
upcoming = window["upcoming"]
later = window["later"]
passed = window["past"]
undated = window["undated"]
completed = [row for row in fixtures if row.get("lifecycle_status") == "completed"]
upcoming_core = [
    row for row in upcoming if row.get("core_input_status") == "core_inputs_present"
]
team_stat_total = sum(int(row.get("team_statistic_count") or 0) for row in fixtures)
player_stat_total = sum(int(row.get("player_statistic_count") or 0) for row in fixtures)

# The period tiles are derived from the kick-off alone so they add up to the
# total: "completed" is a lifecycle flag that can disagree with the clock.
section(st, "Volume", "Counted over the whole catalogue, before any filter.")
metrics = st.columns(3)
metrics[0].metric("Real fixtures", len(fixtures))
metrics[1].metric("Kick-off passed", len(passed))
metrics[2].metric("Kick-off next 7 days", len(upcoming))
metrics = st.columns(3)
metrics[0].metric("Upcoming core-input ready", f"{len(upcoming_core)}/{len(upcoming)}")
metrics[1].metric("Team-stat rows", team_stat_total)
metrics[2].metric("Player-stat rows", player_stat_total)

notes = [f"{len(completed)} fixtures carry the completed lifecycle flag"]
if later:
    notes.append(f"{len(later)} kick off more than 7 days from now and appear in neither period tile")
if undated:
    notes.append(f"{len(undated)} have no kick-off time and appear in neither period tile")
st.caption(
    "; ".join(notes)
    + ". The core-input status is a data-completeness check, not permission to run "
    "a prediction. Missing model-component scores and other model gates remain "
    "separate."
)

section(
    st,
    "Evidence coverage",
    "How much of the catalogue carries each data pillar. A missing tier is data "
    "the engine has not delivered yet — it is never shown as zero.",
)
render(st, coverage_table(fixture_coverage(fixtures)))
st.caption(
    "Coverage is counted per fixture: a fixture either has a pillar's data or it "
    "does not, and the share is over the whole catalogue before any filter."
)

with st.container(border=True):
    st.markdown("**Filters**")
    filter_columns = st.columns(2)
    with filter_columns[0]:
        selected_competition = st.selectbox(
            "Competition",
            [ALL_COMPETITIONS, *competition_options(fixtures)],
            key=FILTER_COMPETITION,
        )
    with filter_columns[1]:
        period = st.selectbox("Fixture period", PERIODS, key=FILTER_PERIOD)
    team_filter = st.text_input("Filter by team", key=FILTER_TEAM)
    readiness_filter = st.selectbox(
        "Core-input status",
        [ALL_STATUSES, *readiness_options(fixtures)],
        key=FILTER_STATUS,
    )
    clear_filters_button(st, key="openfooty_data_clear_filters", clear_keys=FILTER_KEYS)

visible = filter_rows(
    fixtures,
    competition=selected_competition,
    team=team_filter,
    period=period,
    readiness=readiness_filter,
)

section(st, "Fixture catalogue")
st.caption(showing_text(visible, fixtures))
if catalogue_is_truncated(fixtures):
    st.info(
        f"The catalogue stopped at the {CATALOGUE_LIMIT}-fixture cap, so older "
        "fixtures are missing. Narrow the competition filter to see them."
    )
if visible:
    st.dataframe(
        display_frame(fixture_display_rows(visible)),
        width="stretch",
        hide_index=True,
    )
    labels = {fixture_label(row): row["fixture_id"] for row in visible}
    st.caption("Type in the box to search the list.")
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

    render_fixture_evidence(st, detail)
else:
    if period == PERIOD_UPCOMING and not upcoming:
        st.info(
            "The catalogue holds no fixtures that kick off in the next 7 days. "
            "Completed fixtures are listed under Fixture period: Completed."
        )
    elif period == PERIOD_COMPLETED and not completed:
        st.info(
            "No fixture in the catalogue carries the completed lifecycle flag. "
            "Upcoming fixtures are listed under Fixture period: Upcoming."
        )
    else:
        st.info("No fixtures match the current filters.")

st.divider()
st.caption(
    "Security: this page uses a dedicated Neon login that inherits SELECT access "
    "to the openfooty.v_prediction_* views only. All queries run read-only with "
    "bounded result sizes. It cannot read canonical base tables or write data."
)
