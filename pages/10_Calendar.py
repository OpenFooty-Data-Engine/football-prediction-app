"""Calendar: the fixture schedule by day, week or month, in the reader's timezone.

Grouping happens in the chosen timezone, so a 23:30 UTC kick-off is filed on the
next day in Tokyo. A fixture without a kick-off is listed apart and never placed on
a day. Every fixture links to its Match Centre.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote_plus

import streamlit as st

from database_connection import READONLY_DATABASE_URL_ENV, readonly_database_url
from navigation_registry import breadcrumb_trail
from openfooty_neon_picker_ui import CATALOGUE_LIMIT, render_read_error
from openfooty_neon_reader import OpenFootyNeonReadError
from ui_calendar import (
    TIMEZONES,
    day_cells,
    day_summary,
    kickoff_time,
    month_bounds,
    month_weeks,
    undated_rows,
    week_start,
)
from ui_shared import (
    ALL_COMPETITIONS,
    competition_options,
    filter_rows,
    load_catalogue,
    publish_query,
    query_value,
    show_refresh_feedback,
)
from ui_theme import (
    breadcrumbs,
    chips,
    empty_state,
    hero,
    inject,
    note,
    render,
    section,
)

COMPETITION_PARAM = "competition"
TZ_KEY = "calendar_tz"
VIEW_KEY = "calendar_view"
ANCHOR_KEY = "calendar_anchor"
COMPETITION_KEY = "calendar_competition"
VIEWS = ("Day", "Week", "Month")

st.set_page_config(page_title="Calendar — OpenFooty", layout="wide")
inject(st, active="fixtures", page_key="calendar")

render(st, breadcrumbs(breadcrumb_trail("calendar")))

database_url = readonly_database_url(st.secrets)
if not database_url:
    render(
        st,
        empty_state(
            "The calendar needs the read-only catalogue",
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

render(
    st,
    hero(
        "Calendar",
        "The fixture schedule in your timezone. A kick-off is filed on the local day "
        "it actually happens; a fixture without a kick-off is listed separately.",
        eyebrow="Schedule",
    ),
)

controls = st.columns(3)
with controls[0]:
    timezone_name = st.selectbox("Timezone", TIMEZONES, key=TZ_KEY)
with controls[1]:
    view = st.radio("View", VIEWS, key=VIEW_KEY, horizontal=True)
with controls[2]:
    competition = st.selectbox(
        "Competition",
        [ALL_COMPETITIONS, *competition_options(catalogue)],
        key=COMPETITION_KEY,
    )

publish_query(
    st,
    {"competition": competition if competition != ALL_COMPETITIONS else ""},
)

visible = filter_rows(catalogue, competition=competition)
if not visible:
    render(
        st,
        empty_state(
            "No fixture matches this competition",
            "Clear the competition filter to see the whole catalogue.",
        ),
    )
    st.stop()

if ANCHOR_KEY not in st.session_state or not isinstance(st.session_state.get(ANCHOR_KEY), date):
    st.session_state[ANCHOR_KEY] = datetime.now(UTC).date()
anchor = st.session_state[ANCHOR_KEY]

navigation = st.columns([1, 1, 2, 1])
if navigation[0].button("Previous", key="calendar_previous"):
    if view == "Day":
        st.session_state[ANCHOR_KEY] = anchor - timedelta(days=1)
    elif view == "Week":
        st.session_state[ANCHOR_KEY] = anchor - timedelta(days=7)
    else:
        st.session_state[ANCHOR_KEY] = (anchor.replace(day=1) - timedelta(days=1)).replace(day=1)
    st.rerun()
if navigation[1].button("Next", key="calendar_next"):
    if view == "Day":
        st.session_state[ANCHOR_KEY] = anchor + timedelta(days=1)
    elif view == "Week":
        st.session_state[ANCHOR_KEY] = anchor + timedelta(days=7)
    else:
        st.session_state[ANCHOR_KEY] = (anchor.replace(day=1) + timedelta(days=32)).replace(day=1)
    st.rerun()
with navigation[2]:
    picked = st.date_input("Date", value=anchor, key="calendar_date")
if picked != anchor:
    st.session_state[ANCHOR_KEY] = picked
    st.rerun()
if navigation[3].button("Today", key="calendar_today"):
    st.session_state[ANCHOR_KEY] = datetime.now(UTC).date()
    st.rerun()
st.caption(f"Showing {view.lower()} of {anchor.isoformat()} · {timezone_name}")


def _fixture_chip(row: dict) -> tuple[str, str]:
    kickoff = kickoff_time(row.get("kickoff_utc"), timezone_name)
    label = f"{row.get('home_team')} v {row.get('away_team')}"
    if kickoff:
        label = f"{kickoff:%H:%M} · {label}"
    return label, f"/Match_Centre?fixture={quote_plus(str(row.get('fixture_id')))}"


def _render_day(cell: dict) -> None:
    st.markdown(f"**{cell['label']}**")
    st.caption(day_summary(cell))
    if cell["fixtures"]:
        render(st, chips([_fixture_chip(row) for row in cell["fixtures"]]))


if view == "Day":
    cells = day_cells(visible, start=anchor, days=1, tz_name=timezone_name)
    section(st, f"{anchor:%A %d %B %Y}", "Kick-offs in the selected timezone.")
    _render_day(cells[0])
elif view == "Week":
    start = week_start(anchor)
    cells = day_cells(visible, start=start, days=7, tz_name=timezone_name)
    section(st, f"Week of {start:%d %B %Y}", "Seven days, Monday first.")
    columns = st.columns(7)
    for column, cell in zip(columns, cells):
        with column:
            st.markdown(f"**{cell['date']:%a %d}**")
            st.caption(f"{cell['count']} fixture{'s' if cell['count'] != 1 else ''}")
            if cell["fixtures"]:
                render(st, chips([_fixture_chip(row) for row in cell["fixtures"][:4]]))
else:
    year, month = anchor.year, anchor.month
    weeks = month_weeks(visible, year=year, month=month, tz_name=timezone_name)
    first, last = month_bounds(year, month)
    section(st, f"{first:%B %Y}", "Every day of the month, Monday first.")
    header = st.columns(7)
    for column, label in zip(header, ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
        with column:
            st.caption(label)
    for week in weeks:
        columns = st.columns(7)
        for column, cell in zip(columns, week):
            with column:
                if not cell["in_month"]:
                    st.caption(f"{cell['date']:%d %b}")
                    continue
                marker = "" if cell["count"] else " ·"
                st.markdown(f"**{cell['date']:%d}{marker}**")
                if cell["fixtures"]:
                    render(st, chips([_fixture_chip(row) for row in cell["fixtures"][:3]]))
                elif cell["count"]:
                    st.caption(f"{cell['count']} fixture{'s' if cell['count'] != 1 else ''}")

undated = undated_rows(visible)
if undated:
    section(st, "No kick-off recorded", "These fixtures cannot be placed on a day.")
    render(st, chips([_fixture_chip(row) for row in undated]))

if view == "Day" and not cells[0]["count"]:
    render(
        st,
        note(
            "No fixture kicks off on this day in the selected timezone. A late UTC "
            "kick-off can appear on the next local day.",
            "info",
        ),
    )

st.caption(
    "Day boundaries follow the selected timezone. The Fixtures page lists every "
    "matching fixture at once."
)
