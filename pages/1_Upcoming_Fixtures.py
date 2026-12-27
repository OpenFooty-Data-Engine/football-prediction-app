"""Upcoming Fixtures: browse the read-only catalogue and open one fixture's evidence.

The catalogue is the product's front door, so it is a page rather than a panel
inside the landing page. Filters state what is applied, results are fixture cards
that read on a phone, and the dense table is still available for readers who want
every column.
"""
from __future__ import annotations

from datetime import UTC, datetime

import streamlit as st

from database_connection import READONLY_DATABASE_URL_ENV, readonly_database_url
from fixture_windows import split_by_kickoff
from openfooty_neon_cache import last_fetched_at
from openfooty_neon_picker_ui import (
    CATALOGUE_LIMIT,
    catalogue_is_truncated,
    fixture_display_rows,
    fixture_label,
    readiness_options,
    render_fixture_evidence,
    render_read_error,
)
from openfooty_neon_reader import OpenFootyNeonReadError, load_fixture_evidence
from openfooty_neon_cache import cached_read
from ui_shared import (
    ALL_COMPETITIONS,
    ALL_STATUSES,
    ALL_PERIODS,
    PERIOD_COMPLETED,
    PERIOD_UPCOMING,
    PERIODS,
    SORT_OPTIONS,
    clear_filters_button,
    competition_options,
    display_frame,
    filter_rows,
    load_catalogue,
    refresh_button,
    show_refresh_feedback,
    sort_rows,
    status_label,
    upcoming_count,
)
from ui_theme import (
    empty_state,
    esc,
    fixture_card,
    hero,
    inject,
    note,
    render,
    section,
    status_pill,
)
from utc_time import as_utc

FILTER_COMPETITION = "fixtures_competition"
FILTER_PERIOD = "fixtures_period"
FILTER_TEAM = "fixtures_team"
FILTER_SORT = "fixtures_sort"
FILTER_STATUS = "fixtures_status"
FILTER_KEYS = (FILTER_COMPETITION, FILTER_PERIOD, FILTER_TEAM, FILTER_SORT, FILTER_STATUS)
FIXTURE_PARAM = "fixture"

# A phone should not have to scroll through five hundred cards; the filters are
# how a reader narrows, and the count says exactly how many are not shown.
CARD_LIMIT = 24

st.set_page_config(page_title="Upcoming Fixtures — OpenFooty", layout="wide")
inject(st, active="fixtures")

render(
    st,
    hero(
        "Upcoming fixtures",
        "Every fixture comes from the read-only OpenFooty views. Readiness says whether "
        "the data a forecast needs is present; it is not a forecast.",
        eyebrow="Fixtures",
    ),
)

database_url = readonly_database_url(st.secrets)
if not database_url:
    render(
        st,
        empty_state(
            "The fixture catalogue is not configured",
            f"Add {READONLY_DATABASE_URL_ENV} to Streamlit Secrets with the read-only "
            "OpenFooty app role. Until then there is no catalogue to browse.",
            action_href="/System_Information",
            action_label="See what is configured",
        ),
    )
    st.stop()

show_refresh_feedback(st)

try:
    with st.spinner("Reading the OpenFooty prediction views…"):
        fixtures = load_catalogue(st, database_url, limit=CATALOGUE_LIMIT)
except OpenFootyNeonReadError as error:
    render_read_error(st, error)
    st.stop()
except Exception as error:  # noqa: BLE001 - surface the class only
    st.error(f"The catalogue could not be read ({type(error).__name__}).")
    st.stop()

if not fixtures:
    render(
        st,
        empty_state(
            "The catalogue is empty",
            "The read-only views returned no fixtures. This is a statement about the "
            "catalogue, not about your filters.",
            action_href="/System_Information",
            action_label="Check the data source",
        ),
    )
    st.stop()

with st.container(border=True):
    st.markdown("**Filters**")
    controls = st.columns(2)
    with controls[0]:
        competition = st.selectbox(
            "Competition", [ALL_COMPETITIONS, *competition_options(fixtures)], key=FILTER_COMPETITION
        )
    with controls[1]:
        period = st.selectbox("Fixture period", PERIODS, key=FILTER_PERIOD)
        st.caption("Upcoming = kick-off between now and 7 days from now.")
    controls = st.columns(2)
    with controls[0]:
        ordering = st.selectbox("Sort by", SORT_OPTIONS, key=FILTER_SORT)
    with controls[1]:
        readiness = st.selectbox(
            "Core-input status",
            [ALL_STATUSES, *readiness_options(fixtures)],
            key=FILTER_STATUS,
        )
    team = st.text_input("Search team", key=FILTER_TEAM, placeholder="e.g. Arsenal")
    buttons = st.columns(2)
    with buttons[0]:
        clear_filters_button(st, key="fixtures_clear_filters", clear_keys=FILTER_KEYS)
    with buttons[1]:
        refresh_button(
            st,
            key="fixtures_refresh",
            clear_keys=(FIXTURE_PARAM,),
            help_text="Drop the cached reads and load the catalogue again.",
        )

if last_fetched_at(st):
    st.caption(f"Last fetched (UTC): {last_fetched_at(st)}")

visible = sort_rows(
    filter_rows(
        fixtures,
        competition=competition,
        team=team,
        period=period,
        readiness=readiness,
    ),
    ordering,
)

applied = [
    f"competition: {competition}" if competition != ALL_COMPETITIONS else "",
    f"period: {period}" if period != ALL_PERIODS else "",
    f"team: “{team.strip()}”" if team.strip() else "",
    f"core inputs: {readiness}" if readiness != ALL_STATUSES else "",
]
applied_text = " · ".join(part for part in applied if part) or "none"
st.caption(f"Showing {len(visible)} of {len(fixtures)} fixtures · filters: {applied_text}")
if catalogue_is_truncated(fixtures):
    st.info(
        f"The catalogue stopped at the {CATALOGUE_LIMIT}-fixture cap, so older "
        "fixtures are missing. Narrow the competition filter to reach them."
    )

if not visible:
    if period == PERIOD_UPCOMING and not upcoming_count(fixtures):
        later_text = ""
        later = len(split_by_kickoff(fixtures)["later"])
        if later:
            later_text = (
                f"{later} fixture{'s' if later != 1 else ''} kick"
                f"{'s' if later == 1 else ''} off after the next 7 days; switch "
                "Fixture period to All fixtures to see them. "
            )
        nothing_future = not later and not split_by_kickoff(fixtures)["undated"]
        past_text = (
            "Every fixture in the catalogue has already kicked off. "
            if nothing_future
            else ""
        )
        render(
            st,
            empty_state(
                "No fixture kicks off in the next 7 days",
                later_text
                + past_text
                + "Completed fixtures are listed under Fixture period: Completed.",
            ),
        )
    elif period == PERIOD_COMPLETED:
        render(
            st,
            empty_state(
                "No completed fixture matches these filters",
                "Clear a filter, or switch Fixture period to All fixtures.",
            ),
        )
    else:
        render(
            st,
            empty_state(
                "No fixture matches these filters",
                f"The catalogue holds {len(fixtures)} fixtures and none matches the "
                "filters above. Clear the filters to see them.",
            ),
        )
    st.stop()


def _pill_state(row: dict) -> tuple[str, str]:
    """A fixture's readiness as a word plus a state, never a colour alone."""
    status = str(row.get("core_input_status") or "")
    lifecycle = str(row.get("lifecycle_status") or "")
    if lifecycle == "completed":
        return "Completed", "info"
    if status == "core_inputs_present":
        return "Inputs complete", "ok"
    if status:
        return "Inputs missing", "warn"
    return "Readiness unknown", "unknown"


now = datetime.now(UTC)
shown = visible[:CARD_LIMIT]
section(
    st,
    "Fixtures",
    f"Newest filters first: {len(shown)} of {len(visible)} shown as cards, the rest by "
    "narrowing the filters or opening the table.",
)
for row in shown:
    label, state = _pill_state(row)
    kickoff = as_utc(row.get("kickoff_utc"))
    kickoff_text = f"{kickoff:%Y-%m-%d %H:%M} UTC" if kickoff else "kick-off unknown"
    if kickoff and kickoff < now:
        kickoff_text += " · started"
    fixture_id = str(row.get("fixture_id") or "")
    render(
        st,
        fixture_card(
            home=row.get("home_team"),
            away=row.get("away_team"),
            competition=row.get("competition_name"),
            kickoff=kickoff_text,
            pills=[
                status_pill(label, state),
                status_pill(status_label(row.get("lifecycle_status")).title(), "unknown"),
            ],
            facts=[
                f"Team stats {int(row.get('team_statistic_count') or 0)}",
                f"Player stats {int(row.get('player_statistic_count') or 0)}",
                f"Tactics {'yes' if row.get('home_tactical_profile_present') else 'no'} / "
                f"{'yes' if row.get('away_tactical_profile_present') else 'no'}",
            ],
            action=(
                f'<a href="?{FIXTURE_PARAM}={esc(fixture_id)}">View evidence</a>'
                f'<a href="/Prediction_Lab?fixture={esc(fixture_id)}">Open in Prediction Lab</a>'
            ),
            home_badge=str(row.get("home_team") or "")[:2],
            away_badge=str(row.get("away_team") or "")[:2],
        ),
    )
if len(visible) > len(shown):
    st.caption(
        f"{len(visible) - len(shown)} more fixtures match. Narrow the filters, or use the "
        "table below."
    )

with st.expander("Table view", expanded=False):
    st.caption("Every column the read-only views expose for these fixtures.")
    st.dataframe(
        display_frame(fixture_display_rows(visible)),
        width="stretch",
        hide_index=True,
    )

requested = st.query_params.get(FIXTURE_PARAM, "")
if isinstance(requested, list):
    requested = requested[0] if requested else ""
by_id = {str(row.get("fixture_id")): row for row in fixtures}
if requested:
    section(st, "Fixture evidence", "Results, statistics, availability and tactics.")
    if requested not in by_id:
        render(
            st,
            note(
                "That fixture is not in the catalogue view. It may be outside the "
                "current season scope; pick another fixture below.",
                "warn",
            ),
        )
    else:
        st.caption(fixture_label(by_id[requested]))
        try:
            with st.spinner("Loading selected fixture evidence…"):
                detail = cached_read(
                    st,
                    database_url,
                    "fixture_evidence",
                    lambda: load_fixture_evidence(database_url, requested),
                    params={"fixture_id": requested},
                )
        except OpenFootyNeonReadError as error:
            render_read_error(st, error)
        except Exception as error:  # noqa: BLE001 - surface the class only
            st.error(f"The evidence could not be read ({type(error).__name__}).")
        else:
            render_fixture_evidence(st, detail)

st.caption(
    "Security: the app role has SELECT on openfooty.v_prediction_* only. Queries are "
    "read-only with a bounded timeout."
)
