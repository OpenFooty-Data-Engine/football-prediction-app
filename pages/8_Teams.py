"""Teams: a club's verified record, its fixtures and what the data holds for it.

The profile is built from results the views call verified. A team with no verified
match shows an empty record, not a row of zeros. Squad lists, league position and
strength of schedule are named as not exposed rather than approximated.
"""
from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import quote_plus

import streamlit as st

from database_connection import READONLY_DATABASE_URL_ENV, readonly_database_url
from navigation_registry import breadcrumb_trail
from openfooty_neon_cache import cached_read
from openfooty_neon_picker_ui import CATALOGUE_LIMIT, render_read_error
from openfooty_neon_reader import (
    OpenFootyNeonReadError,
    load_openfooty_results,
)
from prediction_lab_data import DEFAULT_STAGE_STORE_PATH, PredictionLabPathError, resolve_data_path
from ui_preferences import toggle_favourite, is_favourite, FAVOURITE_TEAMS
from ui_shared import (
    display_frame,
    fixture_coverage,
    lab_database,
    load_catalogue,
    load_lab_snapshot,
    publish_query,
    query_value,
    show_refresh_feedback,
)
from ui_team_data import (
    all_teams,
    comparison_metrics,
    head_to_head,
    opponent_strength,
    record,
    split_home_away,
    team_competitions,
    team_completeness,
    team_fixtures,
    team_matches,
    team_seasons,
    upcoming_for,
)
from ui_theme import (
    breadcrumbs,
    chips,
    compare_row,
    coverage_table,
    definition_list,
    empty_state,
    form_strip,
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

TEAM_PARAM = "team"
TEAM_KEY = "teams_selected"
COMPARE_KEY = "teams_compare"
TAB_LABELS = ("Profile", "Comparison")

st.set_page_config(page_title="Teams — OpenFooty", layout="wide")
inject(st, active="data", page_key="teams")

render(st, breadcrumbs(breadcrumb_trail("teams")))

database_url = readonly_database_url(st.secrets)
if not database_url:
    render(
        st,
        empty_state(
            "Team profiles need the read-only catalogue",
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

teams = all_teams(catalogue)
if not teams:
    render(
        st,
        empty_state(
            "No team appears in the catalogue",
            "The read-only views returned no fixtures, so no team profile can be built.",
            action_href="/System_Information",
            action_label="Check the data source",
        ),
    )
    st.stop()

requested = query_value(st, TEAM_PARAM)
if TEAM_KEY not in st.session_state:
    st.session_state[TEAM_KEY] = requested if requested in teams else teams[0]
team = st.selectbox("Team", teams, key=TEAM_KEY)
publish_query(st, {TEAM_PARAM: team}, defaults={TEAM_PARAM: teams[0]})

fixtures = team_fixtures(catalogue, team)
fixture_ids = [str(row.get("fixture_id")) for row in fixtures if row.get("fixture_id")]
try:
    with st.spinner("Reading verified results…"):
        results = cached_read(
            st,
            database_url,
            "team_results",
            lambda: load_openfooty_results(database_url, fixture_ids),
            params={"fixture_ids": tuple(sorted(fixture_ids))},
        )
except OpenFootyNeonReadError as error:
    render_read_error(st, error)
    results = []

matches = team_matches(fixtures, results, team)
summary = record(matches)
split = split_home_away(matches)
windows = upcoming_for(catalogue, team, now=datetime.now(UTC))
completeness = team_completeness(catalogue, team)
competitions = team_competitions(catalogue, team)
seasons = team_seasons(catalogue, team)

render(
    st,
    hero(
        team,
        "Verified record, fixtures, evidence coverage and the predictions stored for "
        "this team. A scheduled fixture never counts as a result.",
        eyebrow="Team",
        pills=[
            status_pill(f"{summary['played']} verified matches", "ok" if matches else "unknown"),
            status_pill(f"{len(fixtures)} fixtures in the catalogue", "info"),
            status_pill(f"{len(competitions)} competition{'s' if len(competitions) != 1 else ''}", "info"),
        ],
    ),
)

favourite = is_favourite(st, FAVOURITE_TEAMS, team)
if st.button("★ Saved team" if favourite else "☆ Save team", key="teams_favourite"):
    toggle_favourite(st, FAVOURITE_TEAMS, team)
    st.rerun()

profile_tab, compare_tab = st.tabs(list(TAB_LABELS))

with profile_tab:
    if matches:
        section(st, "Verified record", f"Newest first. {summary['played']} verified matches.")
        render(
            st,
            status_card_grid(
                [
                    status_card("Played", str(summary["played"]), "ok"),
                    status_card("Won", str(summary["wins"]), "ok"),
                    status_card("Drawn", str(summary["draws"]), "info"),
                    status_card("Lost", str(summary["losses"]), "warn"),
                    status_card("Goals for", str(summary["goals_for"]), "info"),
                    status_card("Goals against", str(summary["goals_against"]), "warn"),
                ]
            ),
        )
        render(st, form_strip([match["outcome"] for match in matches], label="Recent form"))
        st.caption(
            f"Goals per match {summary['goals_for_per_match']} · conceded "
            f"{summary['goals_against_per_match']} · win share {summary['win_share']}"
        )
        section(st, "Home and away", "The same record split by venue.")
        render(
            st,
            compare_row("Played", split["home"]["played"], split["away"]["played"],
                        home_numeric=split["home"]["played"], away_numeric=split["away"]["played"]),
        )
        render(
            st,
            compare_row("Won", split["home"]["wins"], split["away"]["wins"],
                        home_numeric=split["home"]["wins"], away_numeric=split["away"]["wins"]),
        )
        render(
            st,
            compare_row("Goals for", split["home"]["goals_for"], split["away"]["goals_for"],
                        home_numeric=split["home"]["goals_for"], away_numeric=split["away"]["goals_for"]),
        )
        st.caption("Left: home. Right: away.")
    else:
        render(
            st,
            note(
                "No verified result is stored for this team in the catalogue, so there "
                "is no record to show. This is not a 0-0-0 record.",
                "info",
            ),
        )

    section(st, "Recent matches", "Each row links to the Match Centre for its evidence.")
    if matches:
        st.dataframe(
            display_frame(
                [
                    {
                        "Date": match["kickoff"].strftime("%Y-%m-%d") if match["kickoff"] else "—",
                        "Competition": match["competition"],
                        "Opponent": match["opponent"],
                        "Venue": match["venue"],
                        "Score": f"{match['goals_for']}–{match['goals_against']}",
                        "Outcome": match["outcome"],
                        "Basis": match["result_basis"] or "not recorded",
                    }
                    for match in matches[:12]
                ]
            ),
            width="stretch",
            hide_index=True,
        )
        render(
            st,
            chips(
                [
                    (
                        f"{match['kickoff']:%d %b} v {match['opponent']}",
                        f"/Match_Centre?fixture={quote_plus(match['fixture_id'])}",
                    )
                    for match in matches[:12]
                    if match["kickoff"]
                ]
            ),
        )
    else:
        st.caption("No verified match to list yet.")

    section(st, "Upcoming fixtures", "Kick-off within the next 7 days is the shared window.")
    if windows["upcoming"]:
        render(
            st,
            chips(
                [
                    (
                        f"{row.get('home_team')} v {row.get('away_team')} · "
                        f"{as_utc(row.get('kickoff_utc')):%d %b %H:%M}",
                        f"/Match_Centre?fixture={quote_plus(str(row.get('fixture_id')))}",
                    )
                    for row in windows["upcoming"]
                ]
            ),
        )
    else:
        st.caption("No fixture kicks off in the next 7 days.")
    if windows["later"]:
        st.caption(f"{len(windows['later'])} more fixture(s) kick off later.")
    if windows["undated"]:
        st.caption(f"{len(windows['undated'])} fixture(s) have no recorded kick-off.")

    section(st, "Evidence coverage", "What the catalogue holds for this team's fixtures.")
    render(st, coverage_table(fixture_coverage(fixtures)))

    section(st, "What is not exposed", "Named as missing, not estimated.")
    strength, reason = opponent_strength()
    render(
        st,
        definition_list(
            [
                ("Squad list", "not exposed by the read-only views"),
                ("League position", "not exposed: no standings view is published"),
                ("Strength of schedule", reason),
                ("Per-team availability count", "not carried by the catalogue; open a fixture"),
                ("Competitions", ", ".join(competitions) or "not recorded"),
                ("Seasons", ", ".join(seasons) or "not recorded"),
            ]
        ),
    )

with compare_tab:
    section(st, "Compare two teams", "Verified records side by side; a missing side stays unknown.")
    options = teams
    if COMPARE_KEY not in st.session_state or st.session_state[COMPARE_KEY] not in options:
        others = [name for name in options if name != team]
        st.session_state[COMPARE_KEY] = others[0] if others else team
    rival = st.selectbox("Compare with", options, key=COMPARE_KEY)
    rival_fixtures = team_fixtures(catalogue, rival)
    rival_ids = [str(row.get("fixture_id")) for row in rival_fixtures if row.get("fixture_id")]
    try:
        rival_results = cached_read(
            st,
            database_url,
            "team_results",
            lambda: load_openfooty_results(database_url, rival_ids),
            params={"fixture_ids": tuple(sorted(rival_ids))},
        )
    except OpenFootyNeonReadError as error:
        render_read_error(st, error)
        rival_results = []
    rival_matches = team_matches(rival_fixtures, rival_results, rival)
    if rival == team:
        render(st, note("Pick a different team to compare against.", "info"))
    else:
        st.caption(f"Left: {team}. Right: {rival}.")
        for metric in comparison_metrics(matches, rival_matches):
            left = "not stored" if metric["home_unknown"] else metric["home"]
            right = "not stored" if metric["away_unknown"] else metric["away"]
            numeric = (
                (metric["home"], metric["away"])
                if not metric["home_unknown"] and not metric["away_unknown"]
                and isinstance(metric["home"], (int, float))
                and isinstance(metric["away"], (int, float))
                else (None, None)
            )
            render(st, compare_row(metric["label"], left, right,
                                   home_numeric=numeric[0], away_numeric=numeric[1]))
        meetings = head_to_head(catalogue, results + rival_results, team, rival)
        section(st, "Head-to-head", f"{len(meetings)} verified meeting(s).")
        if meetings:
            render(
                st,
                chips(
                    [
                        (
                            f"{meeting['kickoff']:%d %b %Y} · {meeting['goals_for']}–{meeting['goals_against']}"
                            if meeting["kickoff"] else "Meeting",
                            f"/Match_Centre?fixture={quote_plus(meeting['fixture_id'])}",
                        )
                        for meeting in meetings[:10]
                    ]
                ),
            )
        else:
            render(st, note("No verified meeting between these teams is stored.", "info"))

    section(st, "Stored predictions", "Forecast stages the Lab holds for this team's fixtures.")
    lab_url, lab_source = lab_database(st)
    try:
        store_file = resolve_data_path(DEFAULT_STAGE_STORE_PATH)
    except PredictionLabPathError:
        store_file = None
    if lab_url and store_file:
        snapshot = load_lab_snapshot(st, database_url=lab_url, store_file=store_file)
        records = snapshot.get("records") or []
        if snapshot.get("records_error"):
            render(st, note("The prediction store could not be read.", "warn"))
        else:
            team_ids = set(fixture_ids)
            team_records = [
                record_row for record_row in records
                if str(record_row.get("fixture_id")) in team_ids
            ]
            if team_records:
                latest: dict[str, dict] = {}
                for record_row in team_records:
                    latest.setdefault(str(record_row.get("fixture_id")), record_row)
                render(
                    st,
                    chips(
                        [
                            (
                                f"{row.get('home_team') or 'Fixture'} v {row.get('away_team') or ''} · "
                                f"{row.get('stage') or 'stage'}",
                                f"/Prediction_Lab?fixture={quote_plus(fixture_id)}",
                            )
                            for fixture_id, row in list(latest.items())[:12]
                        ]
                    ),
                )
            else:
                st.caption("No stored stage covers this team's fixtures yet.")
    else:
        st.caption("No Prediction Lab store is configured.")

st.caption(
    "Profiles are derived on read from verified results. Nothing on this page is "
    "written to the OpenFooty database."
)
