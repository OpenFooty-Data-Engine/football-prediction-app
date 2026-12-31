"""Settings: session appearance, timezone, landing preference, favourites, saved views.

Every preference lives in Streamlit session state through ``ui_preferences`` and
the shared theme token, so a change applies across the product for the rest of
this session. The app has no accounts and no settings table: nothing here is
written to a database, and a new session starts with the defaults. Anything a
reader wants to keep beyond a session is carried in the URL, not in a settings
store.
"""
from __future__ import annotations

from urllib.parse import quote_plus

import streamlit as st

from navigation_registry import breadcrumb_trail
from ui_calendar import TIMEZONES
from ui_pagination import PAGE_SIZE
from ui_preferences import (
    FAVOURITE_COMPETITIONS,
    FAVOURITE_TEAMS,
    SAVED_VIEWS,
    favourites,
    saved_views,
    toggle_favourite,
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

THEME_CHOICE_KEY = "of_theme_choice"
TIMEZONE_KEY = "calendar_tz"  # the same key the Calendar page binds
LANDING_KEY = "of_landing_choice"
ROWS_PER_PAGE_KEY = "of_rows_per_page"

THEME_NIGHT = "Stadium Night"
THEME_DAY = "Daylight"
_THEME_OPTIONS = (THEME_NIGHT, THEME_DAY)

LANDING_PAGES = (
    ("home", "Dashboard"),
    ("fixtures", "Fixtures"),
    ("calendar", "Calendar"),
    ("match", "Match Centre"),
    ("teams", "Teams"),
    ("competitions", "Competitions"),
    ("data", "OpenFooty Data"),
    ("lab", "Prediction Lab"),
    ("history", "Prediction History"),
    ("performance", "Model Performance"),
)
_ROWS_OPTIONS = (12, 24, 48)

ALL_SESSION_KEYS = (
    THEME_CHOICE_KEY,
    TIMEZONE_KEY,
    LANDING_KEY,
    ROWS_PER_PAGE_KEY,
    "of_recent_fixtures",
    "of_recent_destinations",
    FAVOURITE_TEAMS,
    FAVOURITE_COMPETITIONS,
    SAVED_VIEWS,
    "of_onboarding_seen",
)


def reset_all_preferences() -> None:
    """Clear every session preference (callbacks run before widgets instantiate)."""
    for key in ALL_SESSION_KEYS:
        st.session_state.pop(key, None)


def _favourite_add(bucket: str, label: str, *, what: str) -> None:
    value = str(label or "").strip()
    if not value:
        st.info(f"Type a {what} name first.")
        return
    toggle_favourite(st, bucket, value)
    if st.session_state.get("_settings_just_added") != value:
        st.success(f"Added {value!r} to this session's favourites.")
        st.session_state["_settings_just_added"] = value


def _favourite_remove(bucket: str, name: str) -> None:
    if name:
        toggle_favourite(st, bucket, name)
        st.info(f"Removed {name!r} from this session's favourites.")


def _favourites_block(
    st,
    *,
    bucket: str,
    what: str,
    href: str,
    add_key: str,
    remove_key: str,
) -> None:
    current = favourites(st, bucket)
    if current:
        render(
            st,
            chips(
                [
                    (name, f"{href}{quote_plus(name)}")
                    for name in current
                ]
            ),
        )
    else:
        render(
            st,
            empty_state(
                f"No favourite {what} yet",
                f"Add a {what} below; it lasts for this session.",
            ),
        )
    add_box = st.text_input(
        f"Add a favourite {what}",
        key=add_key,
        help="Favourites are stored in this session only.",
    )
    if st.button(f"Add {what}", key=add_key + "_btn"):
        _favourite_add(bucket, add_box, what=what)
        st.rerun()
    with st.expander("Remove a favourite", expanded=False):
        if not current:
            st.caption("Nothing to remove yet.")
        else:
            removed = st.selectbox(f"Remove a {what}", [""] + current, key=remove_key)
            if removed:
                _favourite_remove(bucket, removed)
                st.rerun()


st.set_page_config(page_title="Settings — OpenFooty", layout="wide")
# The sidebar theme selector is suppressed on this page so the appearance radio
# below can own the shared ``of_theme_choice`` key without a second widget.
inject(st, active="settings", page_key="settings", sidebar_theme=False)

render(st, breadcrumbs(breadcrumb_trail("settings")))
render(
    st,
    hero(
        "Settings",
        "Session appearance, timezone, landing page, favourites and saved views. "
        "Nothing here writes to a database: every preference lasts for this session.",
        eyebrow="System & Support",
        pills=[status_pill("Session only", "info")],
    ),
)

section(st, "Appearance")
theme = st.radio(
    "Appearance",
    _THEME_OPTIONS,
    horizontal=True,
    key=THEME_CHOICE_KEY,
    help="Stadium Night is the default; Daylight gives a light canvas. Applies to every page.",
)
timezone_name = st.selectbox("Timezone", TIMEZONES, key=TIMEZONE_KEY)
render(
    st,
    definition_list(
        [
            ("Appearance", theme),
            ("Time zone", timezone_name),
        ]
    ),
)
st.caption(
    "The time zone is the same preference the Calendar page uses: pick it here and "
    "the Calendar already shows kick-offs in your local day."
)

section(st, "Landing page")
landing_labels = [label for _key, label in LANDING_PAGES]
landing_idx = next(
    (index for index, (key, _label) in enumerate(LANDING_PAGES) if key == st.session_state.get(LANDING_KEY, "home")),
    0,
)
chosen = st.selectbox("Default landing page", landing_labels, index=landing_idx)
chosen_key = {label: key for key, label in LANDING_PAGES}[chosen]
if chosen_key != st.session_state.get(LANDING_KEY):
    st.session_state[LANDING_KEY] = chosen_key
render(
    st,
    link_card(
        "/",
        f"Landing here after opening the app: {chosen}",
        "You reach the Dashboard first and it forwards you to your chosen page.",
        icon_name="home",
    ),
)
st.caption(
    "The preference is honoured on the Dashboard. The chosen destination must be one "
    "of the registered pages; anything else falls back to the Dashboard."
)

section(st, "Display")
rows = st.selectbox(
    "Fixtures — items shown per 'Load more' step",
    [int(value) for value in _ROWS_OPTIONS],
    key=ROWS_PER_PAGE_KEY,
    help="Applies to the Fixtures page for the rest of this session.",
)
render(
    st,
    definition_list(
        [
            ("Fixtures load step", f"{rows}"),
            ("Default when unset", f"{PAGE_SIZE}"),
        ]
    ),
)

section(st, "Favourites")
_favourites_block(
    st,
    bucket=FAVOURITE_TEAMS,
    what="team",
    href="/Teams?team=",
    add_key="settings_add_team",
    remove_key="settings_remove_team",
)
_favourites_block(
    st,
    bucket=FAVOURITE_COMPETITIONS,
    what="competition",
    href="/Competitions?competition=",
    add_key="settings_add_competition",
    remove_key="settings_remove_competition",
)

section(st, "Saved views")
session_views = saved_views(st)
if session_views:
    render(
        st,
        definition_list(
            [
                (
                    str(view.get("name") or "Unnamed view"),
                    ", ".join(
                        f"{k}={v}" for k, v in (view.get("params") or {}).items()
                    ),
                )
                for view in session_views
            ]
        ),
    )
else:
    render(
        st,
        empty_state(
            "No saved views yet",
            "The Fixtures page can save the current filter set as a named view; saved "
            "views appear here and in My Workspace for this session.",
        ),
    )

section(st, "Reset preferences")
st.warning(
    "Reset clears the theme, time zone, landing page, display preference, favourite "
    "teams and competitions, recent items and saved views. It never touches the "
    "read-only data source or any stored prediction."
)
st.button(
    "Reset all session preferences",
    key="settings_reset",
    on_click=reset_all_preferences,
    help="Restores the Stadium Night defaults for a fresh session.",
)
