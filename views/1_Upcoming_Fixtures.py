"""Fixtures: browse the read-only catalogue and open one fixture's evidence.

The catalogue is the product's front door. Filters state what is applied, every
filter lives in the URL so a view can be bookmarked, cards are paginated so every
matching fixture is reachable without the table, and each card leads to the Match
Centre rather than to a second fixture selector.
"""
from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import quote_plus

import streamlit as st

from database_connection import READONLY_DATABASE_URL_ENV, readonly_database_url
from fixture_windows import split_by_kickoff
from navigation_registry import breadcrumb_trail
from openfooty_neon_cache import cached_read, last_fetched_at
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
from ui_calendar import day_cells, local_label, undated_rows
from ui_pagination import next_page, page_rows, position_label, remaining
from ui_preferences import query_string, rows_per_page, save_view, saved_views
from ui_shared import (
    ALL_COMPETITIONS,
    ALL_PERIODS,
    ALL_STATUSES,
    PERIOD_COMPLETED,
    PERIOD_UPCOMING,
    PERIODS,
    SORT_OPTIONS,
    clear_filters_button,
    competition_options,
    date_bounds_text,
    display_frame,
    filter_rows,
    load_catalogue,
    parse_query_date,
    publish_query,
    query_value,
    refresh_button,
    show_refresh_feedback,
    sort_rows,
    status_label,
    upcoming_count,
)
from ui_theme import (
    breadcrumbs,
    chips,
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
FILTER_FROM = "fixtures_from"
FILTER_TO = "fixtures_to"
FILTER_KEYS = (
    FILTER_COMPETITION,
    FILTER_PERIOD,
    FILTER_TEAM,
    FILTER_SORT,
    FILTER_STATUS,
    FILTER_FROM,
    FILTER_TO,
)
FIXTURE_PARAM = "fixture"
PAGE_KEY = "fixtures_page"

# The session "Display" preference sets how many fixtures load per click.
page_size = rows_per_page(st)
FINGERPRINT_KEY = "fixtures_filter_fingerprint"
SAVED_NAME_KEY = "fixtures_saved_view_name"

st.set_page_config(page_title="Fixtures — OpenFooty", layout="wide")
inject(st, active="fixtures", page_key="fixtures")

render(st, breadcrumbs(breadcrumb_trail("fixtures")))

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


def _seed(widget_key: str, value: str, *, allowed: list[str] | None = None) -> None:
    """Apply a URL filter to a widget the first time this session sees it."""
    if widget_key in st.session_state or not value:
        return
    if allowed is not None and value not in allowed:
        return
    st.session_state[widget_key] = value


competition_choices = [ALL_COMPETITIONS, *competition_options(fixtures)]
status_choices = [ALL_STATUSES, *readiness_options(fixtures)]
_seed(FILTER_COMPETITION, query_value(st, "competition"), allowed=competition_choices)
_seed(FILTER_PERIOD, query_value(st, "period"), allowed=list(PERIODS))
_seed(FILTER_SORT, query_value(st, "sort"), allowed=list(SORT_OPTIONS))
_seed(FILTER_STATUS, query_value(st, "status"), allowed=status_choices)

with st.container(border=True):
    st.markdown("**Filters**")
    controls = st.columns(2)
    with controls[0]:
        competition = st.selectbox("Competition", competition_choices, key=FILTER_COMPETITION)
    with controls[1]:
        period = st.selectbox("Fixture period", PERIODS, key=FILTER_PERIOD)
        st.caption("Upcoming = kick-off between now and 7 days from now.")
    controls = st.columns(2)
    with controls[0]:
        ordering = st.selectbox("Sort by", SORT_OPTIONS, key=FILTER_SORT)
    with controls[1]:
        readiness = st.selectbox("Core-input status", status_choices, key=FILTER_STATUS)
    controls = st.columns(2)
    with controls[0]:
        from_date = st.date_input(
            "Kick-off from",
            value=parse_query_date(query_value(st, "from")),
            key=FILTER_FROM,
            help="Inclusive. Fixtures without a kick-off cannot match a date range.",
        )
    with controls[1]:
        to_date = st.date_input(
            "Kick-off to",
            value=parse_query_date(query_value(st, "to")),
            key=FILTER_TO,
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

publish_query(
    st,
    {
        "competition": competition if competition != ALL_COMPETITIONS else "",
        "period": period if period != ALL_PERIODS else "",
        "team": team.strip(),
        "status": readiness if readiness != ALL_STATUSES else "",
        "sort": ordering if ordering != SORT_OPTIONS[0] else "",
        "from": from_date.isoformat() if from_date else "",
        "to": to_date.isoformat() if to_date else "",
    },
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
        from_date=from_date,
        to_date=to_date,
    ),
    ordering,
)

applied = [
    f"competition: {competition}" if competition != ALL_COMPETITIONS else "",
    f"period: {period}" if period != ALL_PERIODS else "",
    f"team: “{team.strip()}”" if team.strip() else "",
    f"core inputs: {readiness}" if readiness != ALL_STATUSES else "",
    date_bounds_text(from_date, to_date),
]
applied_text = " · ".join(part for part in applied if part) or "none"
st.caption(f"Showing {len(visible)} of {len(fixtures)} fixtures · filters: {applied_text}")
st.caption("This view is in the URL: bookmark it, or copy the address to share it.")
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
fingerprint = (
    competition,
    period,
    team.strip(),
    readiness,
    ordering,
    from_date.isoformat() if from_date else "",
    to_date.isoformat() if to_date else "",
)
if st.session_state.get(FINGERPRINT_KEY) != fingerprint:
    st.session_state[FINGERPRINT_KEY] = fingerprint
    st.session_state[PAGE_KEY] = 0
page = int(st.session_state.get(PAGE_KEY) or 0)
shown = page_rows(visible, page, page_size)

section(
    st,
    "Fixtures",
    f"{position_label(page, len(visible), page_size)}. The table view below carries every "
    "matching fixture at once.",
)
for row in shown:
    label, state = _pill_state(row)
    kickoff = as_utc(row.get("kickoff_utc"))
    kickoff_text = f"{kickoff:%Y-%m-%d %H:%M} UTC" if kickoff else "kick-off unknown"
    if kickoff and kickoff < now:
        kickoff_text += " · started"
    fixture_id = str(row.get("fixture_id") or "")
    match_href = (
        f"/Match_Centre?fixture={quote_plus(fixture_id)}"
        if fixture_id
        else "/Upcoming_Fixtures"
    )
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
                f'<a href="{match_href}">Match Centre</a>'
                f'<a href="?{FIXTURE_PARAM}={esc(fixture_id)}">View evidence</a>'
                f'<a href="/Prediction_Lab?fixture={esc(fixture_id)}">Open in Prediction Lab</a>'
            ),
            home_badge=str(row.get("home_team") or "")[:2],
            away_badge=str(row.get("away_team") or "")[:2],
        ),
    )

left = remaining(page, len(visible), page_size)
if left > 0:
    more = st.columns(2)
    with more[0]:
        if st.button(f"Load {min(page_size, left)} more", key="fixtures_load_more"):
            st.session_state[PAGE_KEY] = next_page(page, len(visible), page_size) or page
            st.rerun()
    with more[1]:
        if st.button("Show every fixture", key="fixtures_show_all"):
            st.session_state[PAGE_KEY] = max(0, (len(visible) - 1) // page_size)
            st.rerun()
    st.caption(f"{left} more fixture{'s' if left != 1 else ''} match these filters.")
else:
    st.caption(position_label(page, len(visible), page_size))

with st.expander("Calendar view", expanded=False):
    start = from_date or datetime.now(UTC).date()
    cells = day_cells(visible, start=start, days=14)
    st.caption(
        f"UTC kick-offs from {start.isoformat()} for 14 days. "
        "Open the Calendar page for local time and month views."
    )
    for cell in cells:
        if not cell["fixtures"]:
            continue
        st.markdown(
            f"**{cell['label']}** · {cell['count']} fixture"
            f"{'s' if cell['count'] != 1 else ''} · {cell['ready']} ready"
        )
        render(
            st,
            chips(
                [
                    (
                        f"{row.get('home_team')} v {row.get('away_team')}",
                        f"/Match_Centre?fixture={row.get('fixture_id')}",
                    )
                    for row in cell["fixtures"][:6]
                ]
            ),
        )
        for row in cell["fixtures"][:6]:
            st.caption(local_label(row.get("kickoff_utc")))
    undated = undated_rows(visible)
    if undated:
        st.caption(
            f"{len(undated)} matching fixture{'s' if len(undated) != 1 else ''} have no "
            "kick-off and are not placed on a day."
        )
    calendar_href = "/Calendar"
    if competition and competition != ALL_COMPETITIONS:
        calendar_href += f"?competition={quote_plus(competition)}"
    st.caption(f"[Open the full calendar]({calendar_href})")

with st.expander("Table view", expanded=False):
    st.caption("Every column the read-only views expose for these fixtures.")
    st.dataframe(
        display_frame(fixture_display_rows(visible)),
        width="stretch",
        hide_index=True,
    )

with st.expander("Saved views (this session)", expanded=False):
    st.caption(
        "A saved view stores only the filters you chose. It lives in this browser "
        "session, not in the OpenFooty database."
    )
    view_name = st.text_input(
        "Name this view", key=SAVED_NAME_KEY, placeholder="e.g. Weekend home games"
    )
    if st.button("Save view", key="fixtures_save_view"):
        params = {
            "competition": competition if competition != ALL_COMPETITIONS else "",
            "period": period if period != ALL_PERIODS else "",
            "team": team.strip(),
            "status": readiness if readiness != ALL_STATUSES else "",
            "sort": ordering if ordering != SORT_OPTIONS[0] else "",
            "from": from_date.isoformat() if from_date else "",
            "to": to_date.isoformat() if to_date else "",
        }
        if save_view(st, view_name, params):
            st.success(f"Saved “{view_name.strip()}” for this session.")
        else:
            st.warning("Give the view a name before saving it.")
    for view in saved_views(st):
        st.markdown(f"- [{view['name']}](?{query_string(view.get('params') or {})})")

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
