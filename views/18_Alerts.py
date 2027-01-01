"""Alerts & Updates: in-app notices derived only from data the app already holds.

Alerts are computed from the fixture catalogue read through the session cache —
no push, no e-mail, no cross-device persistence, no polling loop. When there is
nothing to report, the page says so instead of inventing notifications.
"""
from __future__ import annotations

import streamlit as st

from database_connection import READONLY_DATABASE_URL_ENV, readonly_database_url
from navigation_registry import breadcrumb_trail
from openfooty_neon_picker_ui import CATALOGUE_LIMIT, render_read_error
from openfooty_neon_reader import OpenFootyNeonReadError
from ui_preferences import FAVOURITE_COMPETITIONS, FAVOURITE_TEAMS, favourites
from ui_shared import build_alerts, load_catalogue
from ui_theme import (
    breadcrumbs,
    empty_state,
    hero,
    inject,
    render,
    section,
    status_pill,
)

# "Application announcements" that are true facts about the product today. The
# tuple is the only announcement source; an empty product simply shows the
# empty state.
ANNOUNCEMENTS = (
    (
        "Preferences are session-based",
        (
            "Settings such as appearance, time zone and favourites last for the "
            "current session only. Bookmark URLs to keep anything important."
        ),
    ),
)


def _alert_card(alert: dict) -> str:
    level = alert.get("level") or "info"
    href = alert.get("href") or ""
    body = f'<div class="of-link__body">{alert.get("body")}</div>' if alert.get("body") else ""
    return (
        f'<a class="of-link" href="{href}">'
        f'<div class="of-link__title">{status_pill(alert.get("category"), level)} '
        f"{alert.get('title')}</div>"
        f"{body}</a>"
    )


def render_alerts_page(st, alerts: list[dict]) -> None:
    if not alerts:
        render(
            st,
            empty_state(
                "No alerts right now",
                "Upcoming fixtures for your favourite teams, readiness warnings and "
                "announcements will appear here.",
                action_href="/Settings",
                action_label="Add favourites in Settings",
            ),
        )
        return
    render(
        st,
        '<div class="of-links">' + "".join(_alert_card(alert) for alert in alerts) + "</div>",
    )


st.set_page_config(page_title="Alerts — OpenFooty", layout="wide")
inject(st, active="alerts", page_key="alerts")

render(st, breadcrumbs(breadcrumb_trail("alerts")))
render(
    st,
    hero(
        "Alerts & Updates",
        "Notices drawn only from data the app already holds: upcoming fixtures for "
        "your favourite teams, readiness warnings and product announcements.",
        eyebrow="Personal",
        pills=[status_pill("In-app only", "info")],
    ),
)

database_url = readonly_database_url(st.secrets)
if not database_url:
    render(
        st,
        empty_state(
            "No data source is configured",
            f"Set {READONLY_DATABASE_URL_ENV} to see fixtures involving your "
            "favourite teams and readiness warnings.",
        ),
    )
else:
    try:
        with st.spinner("Reading the catalogue…"):
            catalogue = load_catalogue(st, database_url, limit=CATALOGUE_LIMIT)
    except OpenFootyNeonReadError as error:
        render_read_error(st, error)
    except Exception as error:  # noqa: BLE001 - class only
        st.error(f"The read-only views could not be read ({type(error).__name__}).")
    else:
        teams = favourites(st, FAVOURITE_TEAMS)
        competitions = favourites(st, FAVOURITE_COMPETITIONS)
        alerts = build_alerts(
            list(catalogue),
            favourite_teams=teams,
            favourite_competitions=competitions,
        )

        section(st, "Favourite teams and competitions")
        if not teams and not competitions:
            st.caption(
                "No favourites yet — the fixture alerts below would appear once you "
                "add favourite teams or competitions in Settings."
            )
        else:
            st.caption(
                f"Teams: {', '.join(teams) or 'none'} · "
                f"Competitions: {', '.join(competitions) or 'none'}"
            )

        section(st, "Upcoming fixtures and readiness")
        render_alerts_page(st, [alert for alert in alerts if alert["category"] != "announcement"])

        section(st, "Announcements")
        announcements = [
            {
                "category": "announcement",
                "level": "info",
                "title": title,
                "body": body,
                "href": "/Help",
                "sort": f"C{title}",
            }
            for title, body in ANNOUNCEMENTS
        ]
        render_alerts_page(st, announcements)

    st.caption(
        "Alerts are computed on each page view from the cached catalogue; nothing "
        "pushes notifications and nothing polls a database."
    )
