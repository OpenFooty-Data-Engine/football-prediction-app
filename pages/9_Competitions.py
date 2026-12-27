"""Competitions: season, teams, fixtures, coverage and what the views do not hold.

The hub is built from the catalogue: no standings table is published by the
read-only views, so the page names that absence instead of ordering teams by a
locally computed table.
"""
from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import quote_plus

import streamlit as st

from database_connection import READONLY_DATABASE_URL_ENV, readonly_database_url
from navigation_registry import breadcrumb_trail
from openfooty_neon_cache import cached_read
from openfooty_neon_picker_ui import CATALOGUE_LIMIT, render_read_error
from openfooty_neon_reader import OpenFootyNeonReadError, load_openfooty_results
from ui_shared import (
    display_frame,
    fixture_coverage,
    load_catalogue,
    publish_query,
    query_value,
    show_refresh_feedback,
    status_label,
)
from ui_team_data import competition_hub, competition_options, results_by_fixture, season_options
from ui_theme import (
    breadcrumbs,
    chips,
    coverage_table,
    definition_list,
    empty_state,
    hero,
    inject,
    note,
    render,
    section,
    status_card,
    status_card_grid,
    status_pill,
)
from utc_time import as_utc

COMPETITION_PARAM = "competition"
COMPETITION_KEY = "competitions_selected"
SEASON_KEY = "competitions_season"

st.set_page_config(page_title="Competitions — OpenFooty", layout="wide")
inject(st, active="data", page_key="competitions")

render(st, breadcrumbs(breadcrumb_trail("competitions")))

database_url = readonly_database_url(st.secrets)
if not database_url:
    render(
        st,
        empty_state(
            "Competition hubs need the read-only catalogue",
            f"Add {READONLY_DATABASE_URL_ENV} to Streamlit Secrets with the read-only "
            "OpenFooty app role.",
            action_href="/System_Information",
            action_label="See what is configured",
        ),
    )
    st.stop()

show_refresh_feedback(st)

try:
    with st.spinner("Reading the fixture catalogue…"):
        catalogue = load_catalogue(st, database_url, limit=CATALOGUE_LIMIT)
except OpenFootyNeonReadError as error:
    render_read_error(st, error)
    st.stop()
except Exception as error:  # noqa: BLE001 - surface the class only
    st.error(f"The catalogue could not be read ({type(error).__name__}).")
    st.stop()

options = competition_options(catalogue)
if not options:
    render(
        st,
        empty_state(
            "No competition appears in the catalogue",
            "The read-only views returned no fixtures, so no competition hub can be built.",
            action_href="/System_Information",
            action_label="Check the data source",
        ),
    )
    st.stop()

requested = query_value(st, COMPETITION_PARAM)
if COMPETITION_KEY not in st.session_state:
    st.session_state[COMPETITION_KEY] = requested if requested in options else options[0]
competition = st.selectbox("Competition", options, key=COMPETITION_KEY)
publish_query(st, {COMPETITION_PARAM: competition}, defaults={COMPETITION_PARAM: options[0]})

seasons = season_options(
    [row for row in catalogue if row.get("competition_name") == competition]
)
if len(seasons) > 1:
    if st.session_state.get(SEASON_KEY) not in seasons:
        st.session_state[SEASON_KEY] = seasons[0]
    season = st.selectbox("Season", seasons, key=SEASON_KEY)
else:
    season = seasons[0] if seasons else ""

rows = [
    row for row in catalogue
    if row.get("competition_name") == competition
    and (
        not season
        or str(row.get("season_name") or row.get("season_key") or "") == season
    )
]
hub = competition_hub(rows, competition)

fixture_ids = [str(row.get("fixture_id")) for row in rows if row.get("fixture_id")]
try:
    with st.spinner("Reading verified results…"):
        results = cached_read(
            st,
            database_url,
            "competition_results",
            lambda: load_openfooty_results(database_url, fixture_ids),
            params={"competition": competition, "season": season},
        )
except OpenFootyNeonReadError as error:
    render_read_error(st, error)
    results = []
by_fixture = results_by_fixture(results)

render(
    st,
    hero(
        competition,
        "Season, participating teams, fixtures and the evidence the views hold. "
        "Standings are not published by the read-only views.",
        eyebrow="Competition",
        pills=[
            status_pill(f"{len(hub['fixtures'])} fixtures", "info"),
            status_pill(f"{len(hub['teams'])} teams", "info"),
            status_pill(f"{len(hub['upcoming'])} in the next 7 days", "ok" if hub["upcoming"] else "unknown"),
            status_pill(season or "season not recorded", "unknown"),
        ],
    ),
)

render(
    st,
    status_card_grid(
        [
            status_card("Fixtures", str(len(hub["fixtures"])), "info"),
            status_card("Teams", str(len(hub["teams"])), "info"),
            status_card("Next 7 days", str(len(hub["upcoming"])), "ok"),
            status_card("Later", str(len(hub["later"])), "info"),
            status_card("Completed", str(len(hub["completed"])), "ok"),
            status_card("Core inputs ready", str(hub["core_ready"]), "ok"),
        ]
    ),
)

section(st, "Evidence coverage", "Share of this competition's fixtures with each evidence pillar.")
render(st, coverage_table(fixture_coverage(rows)))

section(st, "Teams", "Every team that appears in this competition's fixtures.")
render(
    st,
    chips(
        [
            (name, f"/Teams?team={quote_plus(name)}")
            for name in hub["teams"]
        ]
    ),
)

section(st, "Next fixtures", "Kick-off within the shared 7-day window.")
if hub["upcoming"]:
    for row in hub["upcoming"]:
        kickoff = as_utc(row.get("kickoff_utc"))
        render(
            st,
            chips(
                [
                    (
                        f"{row.get('home_team')} v {row.get('away_team')} · "
                        f"{kickoff:%a %d %b %H:%M} UTC",
                        f"/Match_Centre?fixture={quote_plus(str(row.get('fixture_id')))}",
                    )
                ]
            ),
        )
else:
    render(st, note("No fixture in this competition kicks off in the next 7 days.", "info"))
if hub["later"]:
    st.caption(f"{len(hub['later'])} more fixture(s) kick off later.")
if hub["undated"]:
    st.caption(f"{len(hub['undated'])} fixture(s) have no recorded kick-off.")

section(st, "Completed fixtures", "Verified scorelines only; an unverified result stays blank.")
completed_rows = []
for row in sorted(
    hub["completed"],
    key=lambda value: as_utc(value.get("kickoff_utc")) or datetime.min.replace(tzinfo=UTC),
    reverse=True,
):
    fixture_id = str(row.get("fixture_id"))
    result = by_fixture.get(fixture_id)
    home_score = result.get("home_score") if result else None
    away_score = result.get("away_score") if result else None
    completed_rows.append(
        {
            "Date": as_utc(row.get("kickoff_utc")).strftime("%Y-%m-%d") if as_utc(row.get("kickoff_utc")) else "—",
            "Home": row.get("home_team"),
            "Away": row.get("away_team"),
            "Score": f"{home_score}–{away_score}" if home_score is not None and away_score is not None else "not verified",
            "Core inputs": str(status_label(row.get("core_input_status"))).capitalize(),
            "Fixture": fixture_id,
        }
    )
if completed_rows:
    st.dataframe(display_frame(completed_rows[:50]), width="stretch", hide_index=True)
    render(
        st,
        chips(
            [
                (
                    f"{row['Home']} v {row['Away']}",
                    f"/Match_Centre?fixture={quote_plus(str(row['Fixture']))}",
                )
                for row in completed_rows[:12]
            ]
        ),
    )
else:
    st.caption("No completed fixture is stored for this competition yet.")

section(st, "Not exposed", "Named, not approximated.")
render(
    st,
    definition_list(
        [
            ("League table", "not exposed: the read-only views publish no standings"),
            ("Promotion and relegation", "not exposed"),
            ("Season awards", "not exposed"),
            ("Season", season or "not recorded"),
            ("Teams", ", ".join(hub["teams"][:8]) + ("…" if len(hub["teams"]) > 8 else "")),
        ]
    ),
)
st.caption("[Compare models](/Model_Comparison) · [Model performance](/Model_Performance)")
