"""Match Centre: one fixture in full, from verified evidence to stored forecast.

This is the single fixture destination. Every card elsewhere links here with a
fixture id, so a reader never has to pick the same match twice. Sections that have
no evidence say which kind of absence they are instead of drawing a placeholder.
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
    load_fixture_evidence,
    load_openfooty_results,
)
from prediction_lab_data import (
    DEFAULT_STAGE_STORE_PATH,
    PredictionLabPathError,
    latest_record,
    probability_change,
    readiness_preflight,
    readiness_summary,
    resolve_data_path,
    stage_history,
)
from ui_data_state import AVAILABLE, MISSING, PARTIAL, UNKNOWN, legend_rows, state_label
from ui_match_centre import (
    availability_rows,
    conflicts,
    evidence_rows,
    overall_state,
    scoreline,
    section_states,
    statistics_by_team,
    statistics_pairs,
    tactical_summary,
)
from ui_predictions import change_rows, forecast_card, gate_rows, history_rows, readiness_pill
from ui_preferences import record_fixture
from ui_shared import (
    display_frame,
    lab_database,
    load_catalogue,
    load_lab_snapshot,
    show_refresh_feedback,
    status_label,
)
from ui_team_data import (
    comparison_metrics,
    head_to_head,
    record,
    team_matches,
)
from ui_theme import (
    breadcrumbs,
    chips,
    compare_row,
    definition_list,
    empty_state,
    formation_pitch,
    form_strip,
    heatmap,
    hero,
    inject,
    matchday_header,
    note,
    render,
    section,
    status_pill,
)
from utc_time import as_utc

FIXTURE_PARAM = "fixture"
TAB_LABELS = ("Overview", "Form", "Statistics", "Tactics", "Prediction")

st.set_page_config(page_title="Match Centre — OpenFooty", layout="wide")
inject(st, active="fixtures", page_key="match")

render(st, breadcrumbs(breadcrumb_trail("match")))

database_url = readonly_database_url(st.secrets)
if not database_url:
    render(
        st,
        empty_state(
            "The Match Centre has no catalogue to read",
            f"Add {READONLY_DATABASE_URL_ENV} to Streamlit Secrets with the read-only "
            "OpenFooty app role. The Match Centre reads only that role's views.",
            action_href="/System_Information",
            action_label="See what is configured",
        ),
    )
    st.stop()

show_refresh_feedback(st)

requested = st.query_params.get(FIXTURE_PARAM, "")
if isinstance(requested, list):
    requested = requested[0] if requested else ""
requested = str(requested or "").strip()

if not requested:
    render(
        st,
        hero(
            "Match Centre",
            "One fixture in full: verified results, statistics, head-to-head, "
            "availability, tactics, the stored forecast and the evidence behind it.",
            eyebrow="Match",
        ),
    )
    try:
        with st.spinner("Reading the fixture catalogue…"):
            catalogue = load_catalogue(st, database_url, limit=CATALOGUE_LIMIT)
    except OpenFootyNeonReadError as error:
        render_read_error(st, error)
        st.stop()
    except Exception as error:  # noqa: BLE001 - surface the class only
        st.error(f"The catalogue could not be read ({type(error).__name__}).")
        st.stop()
    now = datetime.now(UTC)
    nearest = sorted(
        (row for row in catalogue if as_utc(row.get("kickoff_utc")) and as_utc(row.get("kickoff_utc")) >= now),
        key=lambda row: as_utc(row.get("kickoff_utc")),
    )[:12]
    if nearest:
        section(st, "Next fixtures", "Open one to see its evidence and forecast.")
        render(
            st,
            chips(
                [
                    (
                        f"{row.get('home_team')} v {row.get('away_team')} · "
                        f"{as_utc(row.get('kickoff_utc')):%d %b %H:%M}",
                        f"/Match_Centre?fixture={quote_plus(str(row.get('fixture_id')))}",
                    )
                    for row in nearest
                ]
            ),
        )
    else:
        render(
            st,
            note(
                "No fixture in the catalogue has a future kick-off. The Fixtures page "
                "can show completed fixtures and their evidence.",
                "info",
            ),
        )
    st.caption("[Browse every fixture](/Upcoming_Fixtures) · [Search](/Search)")
    st.stop()

try:
    with st.spinner("Reading this fixture's evidence…"):
        detail = cached_read(
            st,
            database_url,
            "fixture_evidence",
            lambda: load_fixture_evidence(database_url, requested),
            params={"fixture_id": requested},
        )
except OpenFootyNeonReadError as error:
    render_read_error(st, error)
    st.stop()
except Exception as error:  # noqa: BLE001 - surface the class only
    st.error(f"The fixture could not be read ({type(error).__name__}).")
    st.stop()

fixture = detail.get("fixture") or {}
if not fixture:
    render(
        st,
        empty_state(
            "That fixture is not in the read-only views",
            "The fixture id is not part of the catalogue this app can read. It may "
            "belong to another season scope.",
            action_href="/Upcoming_Fixtures",
            action_label="Browse fixtures",
        ),
    )
    st.stop()

home = str(fixture.get("home_team") or "")
away = str(fixture.get("away_team") or "")
competition = str(fixture.get("competition_name") or "")
kickoff = as_utc(fixture.get("kickoff_utc"))
record_fixture(st, requested, f"{home} v {away}")

try:
    with st.spinner("Reading the catalogue for both teams…"):
        catalogue = load_catalogue(st, database_url, limit=CATALOGUE_LIMIT)
except Exception:  # noqa: BLE001 - team context is optional, the fixture is not
    catalogue = []

team_rows = [
    row for row in catalogue
    if home in (row.get("home_team"), row.get("away_team"))
    or away in (row.get("home_team"), row.get("away_team"))
]
team_fixture_ids = [str(row.get("fixture_id")) for row in team_rows if row.get("fixture_id")]

try:
    with st.spinner("Reading verified results…"):
        results = cached_read(
            st,
            database_url,
            "team_results",
            lambda: load_openfooty_results(database_url, team_fixture_ids),
            params={"fixture_ids": tuple(sorted(team_fixture_ids))},
        )
except OpenFootyNeonReadError as error:
    render_read_error(st, error)
    results = []

home_matches = team_matches(team_rows, results, home) if home else []
away_matches = team_matches(team_rows, results, away) if away else []
meetings = head_to_head(team_rows, results, home, away) if home and away else []

lab_url, lab_source = lab_database(st)
try:
    store_file = resolve_data_path(DEFAULT_STAGE_STORE_PATH)
except PredictionLabPathError:
    store_file = None
snapshot = (
    load_lab_snapshot(st, database_url=lab_url, store_file=store_file)
    if lab_url and store_file
    else {"records": [], "records_error": None}
)
records = snapshot.get("records") or []
history = stage_history(records, requested) if records else []
latest = latest_record(records, requested) if records else None
preflight = readiness_preflight(latest) if latest else None
readiness = readiness_summary(latest) if latest else None

if snapshot.get("records_error"):
    prediction_state = UNKNOWN
elif latest is None:
    prediction_state = MISSING
elif str((readiness or {}).get("status") or "").lower() == "blocked":
    prediction_state = PARTIAL
else:
    prediction_state = AVAILABLE

states = section_states(
    detail,
    verified_home=len(home_matches),
    verified_away=len(away_matches),
    meetings=len(meetings),
    stages=len(history),
    prediction_state=prediction_state,
)

line = scoreline(detail)
result_pill = (
    status_pill(f"{line['home']} – {line['away']}", "ok")
    if line["state"] == AVAILABLE
    else status_pill(state_label(line["state"]), "unknown" if line["state"] == MISSING else "warn")
)
readiness_phrase = "Core inputs present" if fixture.get("core_input_status") == "core_inputs_present" else "Core inputs incomplete"
kickoff_text = f"{kickoff:%A %d %B %Y, %H:%M} UTC" if kickoff else "kick-off not recorded"

render(
    st,
    matchday_header(
        f"{home} v {away}",
        f"{competition or 'Competition not named'} · {kickoff_text}",
        eyebrow="Match Centre",
        pills=[
            status_pill(str(status_label(fixture.get("lifecycle_status"))).capitalize(), "unknown"),
            status_pill(readiness_phrase, "ok" if "present" in readiness_phrase else "warn"),
            result_pill,
            status_pill(f"Overall: {state_label(overall_state(states))}", "info"),
        ],
    ),
)
render(
    st,
    chips(
        [
            (f"{home} profile", f"/Teams?team={quote_plus(home)}"),
            (f"{away} profile", f"/Teams?team={quote_plus(away)}"),
            ("Competition", f"/Competitions?competition={quote_plus(competition)}"),
            ("Open in Prediction Lab", f"/Prediction_Lab?fixture={quote_plus(requested)}"),
            ("Prediction history", f"/Prediction_History?fixture={quote_plus(requested)}"),
        ]
    ),
)
if line["state"] != AVAILABLE:
    render(st, note(line["reason"], "info"))
for message in conflicts(detail):
    render(st, note(message, "warn"))

overview_tab, form_tab, statistics_tab, tactics_tab, prediction_tab = st.tabs(list(TAB_LABELS))


def _section_state(key: str) -> None:
    item = states[key]
    if item["state"] in (AVAILABLE, PARTIAL):
        return
    level = "info" if item["state"] == MISSING else "warn"
    render(st, note(f"{item['label']}: {item['reason']}", level))


with overview_tab:
    section(st, "Fixture", "Identity and what the read-only views hold for it.")
    render(
        st,
        definition_list(
            [
                ("Competition", competition or "not recorded"),
                ("Season", fixture.get("season_name") or fixture.get("season_key") or "not recorded"),
                ("Kick-off (UTC)", kickoff_text),
                ("Fixture id", requested),
                ("Core inputs", readiness_phrase),
                ("Lifecycle", str(status_label(fixture.get("lifecycle_status"))).capitalize()),
                ("Team statistics", states["statistics"]["reason"]),
                ("Player statistics", f"{len(detail.get('player_statistics') or [])} rows"),
                ("Availability", states["availability"]["reason"]),
                ("Tactical profiles", states["tactics"]["reason"]),
            ]
        ),
    )
    section(st, "Head-to-head record", states["head_to_head"]["reason"])
    if meetings:
        home_wins = sum(1 for m in meetings if m["outcome"] == "win")
        away_wins = sum(1 for m in meetings if m["outcome"] == "loss")
        draws = len(meetings) - home_wins - away_wins
        st.caption(
            f"{len(meetings)} verified meeting{'s' if len(meetings) != 1 else ''}: "
            f"{home} won {home_wins}, drew {draws}, lost {away_wins}."
        )
    else:
        _section_state("head_to_head")
    section(st, "Recent record comparison", "Verified matches only; a team with none is unknown.")
    metrics = comparison_metrics(home_matches, away_matches)
    for metric in metrics[:7]:
        left = "not stored" if metric["home_unknown"] else metric["home"]
        right = "not stored" if metric["away_unknown"] else metric["away"]
        numeric = (
            (metric["home"], metric["away"])
            if not metric["home_unknown"] and not metric["away_unknown"]
            and isinstance(metric["home"], (int, float))
            and isinstance(metric["away"], (int, float))
            else (None, None)
        )
        render(
            st,
            compare_row(
                metric["label"],
                left,
                right,
                home_numeric=numeric[0],
                away_numeric=numeric[1],
            ),
        )
    with st.expander("What each data state means", expanded=False):
        render(
            st,
            heatmap(
                [
                    {"label": row["state"], "value": row["meaning"], "state": row["state"]}
                    for row in legend_rows()
                ]
            ),
        )

with form_tab:
    section(st, "Recent form", states["form"]["reason"])
    columns = st.columns(2)
    for column, name, matches in (
        (columns[0], home, home_matches),
        (columns[1], away, away_matches),
    ):
        with column:
            summary = record(matches)
            st.markdown(f"**{name}**")
            render(st, form_strip([match["outcome"] for match in matches], label="Last five"))
            st.caption(
                f"{summary['played']} verified · {summary['wins']}W {summary['draws']}D "
                f"{summary['losses']}L · {summary['goals_for']}:{summary['goals_against']}"
            )
            if matches:
                st.dataframe(
                    display_frame(
                        [
                            {
                                "Date": match["kickoff"].strftime("%Y-%m-%d") if match["kickoff"] else "—",
                                "Opponent": match["opponent"],
                                "Venue": match["venue"],
                                "Score": f"{match['goals_for']}–{match['goals_against']}",
                                "Outcome": match["outcome"],
                            }
                            for match in matches[:8]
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
                                f"{match['kickoff']:%d %b} {match['opponent']}",
                                f"/Match_Centre?fixture={quote_plus(match['fixture_id'])}",
                            )
                            for match in matches[:8]
                            if match["kickoff"]
                        ]
                    ),
                )
            else:
                render(st, note("No verified match is stored for this team yet.", "info"))
    section(st, "Head-to-head", states["head_to_head"]["reason"])
    if meetings:
        st.dataframe(
            display_frame(
                [
                    {
                        "Date": meeting["kickoff"].strftime("%Y-%m-%d") if meeting["kickoff"] else "—",
                        "Opponent": meeting["opponent"],
                        "Venue": meeting["venue"],
                        "Score": f"{meeting['goals_for']}–{meeting['goals_against']}",
                        "Outcome": meeting["outcome"],
                        "Basis": meeting["result_basis"] or "not recorded",
                    }
                    for meeting in meetings[:10]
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
                        f"{meeting['kickoff']:%d %b %Y}" if meeting["kickoff"] else "Match",
                        f"/Match_Centre?fixture={quote_plus(meeting['fixture_id'])}",
                    )
                    for meeting in meetings[:10]
                ]
            ),
        )
    else:
        _section_state("head_to_head")

with statistics_tab:
    section(st, "Match statistics", states["statistics"]["reason"])
    pairs = statistics_pairs(detail)
    if pairs:
        for pair in pairs:
            left = "not stored" if pair["home_unknown"] else pair["home"]
            right = "not stored" if pair["away_unknown"] else pair["away"]
            numeric = (
                (pair["home"], pair["away"])
                if not pair["home_unknown"] and not pair["away_unknown"]
                and isinstance(pair["home"], (int, float))
                and isinstance(pair["away"], (int, float))
                else (None, None)
            )
            render(st, compare_row(pair["label"], left, right, home_numeric=numeric[0], away_numeric=numeric[1]))
    else:
        _section_state("statistics")
    split = statistics_by_team(detail)
    with st.expander("Every stored statistic row", expanded=False):
        for side, label in (("home", home), ("away", away)):
            rows = split[side]
            st.markdown(f"**{label}**")
            if rows:
                st.dataframe(display_frame(rows), width="stretch", hide_index=True)
            else:
                st.caption("No team statistics row is stored for this side.")
        if split["other"]:
            st.markdown("**Other rows**")
            st.dataframe(display_frame(split["other"]), width="stretch", hide_index=True)

with tactics_tab:
    section(st, "Tactical analysis", states["tactics"]["reason"])
    tactics = tactical_summary(detail)
    columns = st.columns(2)
    for column, side, name in ((columns[0], "home", home), (columns[1], "away", away)):
        with column:
            item = tactics.get(side) or {}
            st.markdown(f"**{name}**")
            if item.get("present"):
                st.caption(
                    f"Profile {item.get('profile_version') or 'version not recorded'} · "
                    f"confidence {item.get('confidence') if item.get('confidence') is not None else 'not recorded'}"
                )
                if item.get("formation"):
                    render(st, formation_pitch(item["formation"], label=f"{name} formation"))
                else:
                    st.caption(
                        "The stored profile carries no formation positions, so no pitch is drawn."
                    )
            else:
                render(st, note("No tactical profile is stored for this team.", "info"))
    if tactics.get("assessments"):
        st.dataframe(display_frame(tactics["assessments"]), width="stretch", hide_index=True)
    else:
        st.caption("No tactical assessment is stored for this fixture.")
    section(st, "Player availability", states["availability"]["reason"])
    availability = availability_rows(detail)
    if availability:
        st.dataframe(display_frame(availability), width="stretch", hide_index=True)
    else:
        _section_state("availability")

with prediction_tab:
    section(st, "Prediction", states["prediction"]["reason"])
    if latest:
        render(st, forecast_card(latest))
        render(st, readiness_pill(readiness))
        gates = gate_rows(preflight)
        if gates:
            st.dataframe(display_frame(gates), width="stretch", hide_index=True)
        st.caption(
            f"Store: {lab_source or 'not configured'}. A stage is never edited; a new "
            "stage is appended."
        )
    else:
        render(
            st,
            note(
                "No stored forecast exists for this fixture. The Match Centre shows "
                "evidence only; it does not compute a forecast.",
                "info",
            ),
        )
        st.caption(f"[Open the Prediction Lab](/Prediction_Lab?fixture={quote_plus(requested)})")
    section(st, "Prediction history", states["history"]["reason"])
    if history:
        st.dataframe(display_frame(history_rows(history)), width="stretch", hide_index=True)
        changes = change_rows(probability_change(history))
        if changes:
            st.markdown("**Movement between stages**")
            st.dataframe(display_frame(changes), width="stretch", hide_index=True)
    else:
        _section_state("history")
    section(st, "Evidence and provenance", states["evidence"]["reason"])
    lines = evidence_rows(detail)
    if lines:
        st.dataframe(
            display_frame(
                [
                    {
                        "Kind": line["kind"],
                        "Evidence id": line["evidence_id"] or "not recorded",
                        "Observed": str(line["observed_at"] or "not recorded"),
                        "Freshness": state_label(line["freshness"]),
                        "Source": line["source_url"] or "not recorded",
                    }
                    for line in lines
                ]
            ),
            width="stretch",
            hide_index=True,
        )
        links = [
            (line["kind"], line["source_url"])
            for line in lines
            if line["source_url"].startswith("http")
        ]
        if links:
            render(st, chips(links[:12]))
    else:
        _section_state("evidence")

st.caption(
    "Every figure on this page comes from the read-only OpenFooty views or the "
    "Prediction Lab store. A missing figure is reported as missing, never as zero."
)
