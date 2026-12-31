"""My Workspace: this session's favourites, recents and saved views.

Every item comes from the session store (``ui_preferences``) and links to the
existing page that owns the data. The app has no accounts, so nothing here is a
database record: a new session starts empty.
"""
from __future__ import annotations

from urllib.parse import quote_plus

import streamlit as st

from navigation_registry import PAGES_BY_KEY, breadcrumb_trail
from ui_preferences import (
    FAVOURITE_COMPETITIONS,
    FAVOURITE_TEAMS,
    favourites,
    recent_destinations,
    recent_fixtures,
    saved_views,
    summarise,
)
from ui_theme import (
    breadcrumbs,
    chips,
    definition_list,
    empty_state,
    hero,
    inject,
    link_card,
    render,
    section,
    status_pill,
)


def _recent_fixture_cards(st) -> list[str]:
    cards = []
    for item in recent_fixtures(st, limit=8):
        fixture_id = item.get("fixture_id")
        label = item.get("label") or fixture_id or "A fixture"
        href = f"/Match_Centre?fixture={quote_plus(str(fixture_id))}"
        cards.append(
            link_card(
                href,
                str(label),
                "Open the fixture's evidence, form, stats and stored forecast.",
                meta="Recently viewed",
                icon_name="match",
            )
        )
    return cards


def _destination_cards(st) -> list[str]:
    cards = []
    for key in recent_destinations(st):
        page = PAGES_BY_KEY.get(key)
        if page is None:
            continue
        cards.append(
            link_card(
                page.href,
                page.title,
                page.description,
                meta="Recently visited",
                icon_name="link",
            )
        )
    return cards


st.set_page_config(page_title="My Workspace — OpenFooty", layout="wide")
inject(st, active="workspace", page_key="workspace")

render(st, breadcrumbs(breadcrumb_trail("workspace")))
render(
    st,
    hero(
        "My Workspace",
        "Your session's favourites, recently viewed fixtures, recently visited "
        "destinations and saved views — each linked to the page that owns it.",
        eyebrow="Personal",
        pills=[status_pill("Session only", "info")],
    ),
)

section(st, "Favourite teams")
teams = favourites(st, FAVOURITE_TEAMS)
if teams:
    render(
        st,
        chips([(name, f"/Teams?team={quote_plus(name)}") for name in teams]),
    )
else:
    render(
        st,
        empty_state(
            "No favourite teams",
            "Add favourites in Settings or on a Teams page; they will appear here.",
            action_href="/Settings",
            action_label="Open Settings",
        ),
    )

section(st, "Favourite competitions")
competitions = favourites(st, FAVOURITE_COMPETITIONS)
if competitions:
    render(
        st,
        chips(
            [
                (name, f"/Competitions?competition={quote_plus(name)}")
                for name in competitions
            ]
        ),
    )
else:
    render(
        st,
        empty_state(
            "No favourite competitions",
            "Add favourites in Settings or on a Competitions page.",
            action_href="/Settings",
            action_label="Open Settings",
        ),
    )

section(st, "Recently viewed fixtures")
fixture_cards = _recent_fixture_cards(st)
if fixture_cards:
    render(st, '<div class="of-links">' + "".join(fixture_cards) + "</div>")
else:
    render(
        st,
        empty_state(
            "No fixtures viewed yet",
            "Open a fixture from the catalogue and it will appear here.",
            action_href="/Upcoming_Fixtures",
            action_label="Open Fixtures",
        ),
    )

section(st, "Recently visited destinations")
destination_cards = _destination_cards(st)
if destination_cards:
    render(st, '<div class="of-links">' + "".join(destination_cards) + "</div>")
else:
    render(st, empty_state("No destinations visited yet", "The pages you open this session will be listed here."))

section(st, "Saved views")
session_views = saved_views(st)
if session_views:
    render(
        st,
        definition_list(
            [
                (
                    str(view.get("name") or "Unnamed view"),
                    summarise((view.get("params") or {}).items()),
                )
                for view in session_views
            ]
        ),
    )
else:
    render(
        st,
        empty_state(
            "No saved views",
            "The Fixtures page can save a named filter set; saved views appear here.",
            action_href="/Upcoming_Fixtures",
            action_label="Open Fixtures",
        ),
    )

st.caption(
    "Everything on this page is stored in the browser session only and will not "
    "survive a new session. Preferences can be managed and reset in Settings."
)
