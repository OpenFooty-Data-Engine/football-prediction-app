"""Global search: destinations, fixtures, teams, competitions and records.

Search is a page so a query is a shareable URL (``/Search?q=arsenal``). The
sidebar form on every page jumps here. Results describe what they are and where
they lead; a bare list of names is not a result a reader can choose between.
"""
from __future__ import annotations

import streamlit as st

from database_connection import (
    environment_prediction_database_url,
    readonly_database_url,
)
from navigation_registry import PAGES, breadcrumb_trail
from openfooty_neon_picker_ui import CATALOGUE_LIMIT
from openfooty_neon_reader import OpenFootyNeonReadError
from prediction_lab_data import DEFAULT_STAGE_STORE_PATH, resolve_data_path
from ui_preferences import recent_destinations, recent_fixtures
from ui_search import group_results, search_all
from ui_shared import load_catalogue, load_lab_snapshot
from ui_theme import (
    breadcrumbs,
    chips,
    empty_state,
    hero,
    inject,
    link_card,
    link_grid,
    note,
    render,
    section,
)

st.set_page_config(page_title="Search — OpenFooty", layout="wide")
inject(st, active="search")

render(st, breadcrumbs(breadcrumb_trail("search")))

render(
    st,
    hero(
        "Search OpenFooty",
        "Pages, fixtures, teams, competitions and stored prediction records. "
        "Results link straight to the destination; nothing is written by a search.",
        eyebrow="Find",
    ),
)


def _param(name: str, default: str = "") -> str:
    value = st.query_params.get(name, default)
    if isinstance(value, list):
        return str(value[0]) if value else default
    return str(value or default)


url_query = _param("q").strip()
typed = st.text_input(
    "Search",
    value=url_query,
    key="search_page_query",
    placeholder="e.g. Arsenal, Premier League, fixtures, calibration",
    help="Every word must match. Prefix matches rank first.",
)
query = typed.strip()
if query != url_query:
    if query:
        st.query_params["q"] = query
    else:
        try:
            del st.query_params["q"]
        except KeyError:
            pass

if not query:
    recent = recent_fixtures(st, limit=6)
    if recent:
        section(st, "Recently viewed fixtures", "This session only.")
        render(
            st,
            chips(
                [
                    (item["label"], f"/Match_Centre?fixture={item['fixture_id']}")
                    for item in recent
                ]
            ),
        )
    section(st, "Browse instead", "Every destination, grouped by workspace.")
    render(
        st,
        link_grid(
            [
                link_card(page.href, page.title, page.description, meta=page.workspace)
                for page in PAGES
                if page.key != "search"
            ]
        ),
    )
    visited = recent_destinations(st)
    if visited:
        by_key = {page.key: page for page in PAGES}
        render(
            st,
            chips(
                [
                    (by_key[key].title, by_key[key].href)
                    for key in visited
                    if key in by_key and key != "search"
                ]
            ),
        )
    st.stop()

catalogue = None
catalogue_note = ""
database_url = readonly_database_url(st.secrets)
if database_url:
    try:
        with st.spinner("Reading the fixture catalogue…"):
            catalogue = load_catalogue(st, database_url, limit=CATALOGUE_LIMIT)
    except OpenFootyNeonReadError as error:
        catalogue_note = f"The fixture catalogue could not be read ({type(error).__name__})."
    except Exception as error:  # noqa: BLE001 - surface the class only
        catalogue_note = f"The fixture catalogue could not be read ({type(error).__name__})."
else:
    catalogue_note = (
        "The read-only OpenFooty views are not configured, so only pages are searched."
    )

records: list = []
try:
    store_file = resolve_data_path(DEFAULT_STAGE_STORE_PATH)
    lab = load_lab_snapshot(
        st,
        database_url=environment_prediction_database_url(),
        store_file=store_file,
    )
    records = lab.get("records") or []
except Exception:  # noqa: BLE001 - search still works without the Lab store
    records = []

results = search_all(query, fixtures=catalogue, records=records)
if catalogue_note:
    render(st, note(catalogue_note, "warn" if database_url else "info"))

if not results:
    render(
        st,
        empty_state(
            f"No match for “{query}”",
            "Try a team name, a competition, a fixture, a page title or a stored "
            "prediction. Every word must match.",
            action_href="/Upcoming_Fixtures",
            action_label="Browse the fixture catalogue",
        ),
    )
    st.stop()

st.caption(f"{len(results)} result{'s' if len(results) != 1 else ''} for “{query}”.")
for kind, items in group_results(results).items():
    section(st, kind if kind != "Page" else "Pages", f"{len(items)} matching {kind.lower()} result(s).")
    render(
        st,
        link_grid(
            [
                link_card(
                    item["href"],
                    item["title"],
                    item["description"],
                    meta=item.get("meta") or kind,
                )
                for item in items
            ]
        ),
    )

st.divider()
st.caption(
    "Search reads the same sources as the pages: the read-only OpenFooty views and "
    "the Prediction Lab store. It never writes and never re-ranks by a private score."
)
