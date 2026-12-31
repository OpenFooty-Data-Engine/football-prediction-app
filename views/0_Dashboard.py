"""Dashboard: what the product knows right now, and why a forecast exists or not.

Every figure is read from the same sources the other pages read — the versioned
OpenFooty views, the Prediction Lab store and the repository's mapping file — and
each one carries a state, so "0", "unknown", "not configured" and "unavailable"
never look alike.
"""
from __future__ import annotations

from datetime import UTC, datetime

import streamlit as st

from app_report_persistence import redact_secrets, report_persistence_enabled
from build_info import BUILD_TAG
from database_connection import (
    READONLY_DATABASE_URL_ENV,
    environment_prediction_database_url,
    readonly_database_url,
)
from openfooty_neon_cache import last_fetched_at
from navigation_registry import PAGES, PAGES_BY_KEY
from openfooty_neon_picker_ui import CATALOGUE_LIMIT
from openfooty_neon_reader import OpenFootyNeonReadError
from prediction_lab_data import DEFAULT_STAGE_STORE_PATH, resolve_data_path
from readiness_artifact import record_readiness
from ui_dashboard import (
    catalogue_snapshot,
    count_metric,
    dashboard_metrics,
    data_source_state,
    evaluation_snapshot,
    readiness_snapshot,
    recent_activity,
    stage_snapshot,
    text_metric,
)
from ui_preferences import (
    landing_choice,
    mark_onboarding_seen,
    onboarding_seen,
    recent_destinations,
    recent_fixtures,
)
from ui_predictions import probability_cell
from ui_shared import load_catalogue, load_lab_snapshot, next_upcoming_fixture
from ui_theme import (
    chips,
    empty_state,
    esc,
    fixture_card,
    hero,
    inject,
    kpi,
    link_card,
    link_grid,
    matchday_header,
    note,
    render,
    section,
    status_pill,
)
from utc_time import as_utc

st.set_page_config(page_title="Dashboard — OpenFooty", layout="wide")

# Default landing page preference: forwarded once per session, so the Dashboard
# stays reachable afterwards by navigating to it a second time.
_landing_key = landing_choice(st)
_landing_page = PAGES_BY_KEY.get(_landing_key) if _landing_key else None
if (
    _landing_page
    and _landing_page.key != "home"
    and not st.session_state.get("of_landing_applied")
):
    st.session_state["of_landing_applied"] = True
    st.switch_page(_landing_page.file)

inject(st, active="home", page_key="home")

database_url = readonly_database_url(st.secrets)
lab_url = environment_prediction_database_url()
store_file = resolve_data_path(DEFAULT_STAGE_STORE_PATH)

catalogue = None
catalogue_error = None
if database_url:
    try:
        with st.spinner("Reading the OpenFooty prediction views…"):
            catalogue = load_catalogue(st, database_url, limit=CATALOGUE_LIMIT)
    except OpenFootyNeonReadError as error:
        catalogue_error = type(error).__name__
        st.error(
            "The read-only OpenFooty views could not be read. The figures below are "
            "therefore unknown, not zero."
        )
        diagnostics = getattr(error, "diagnostics", None)
        if diagnostics:
            with st.expander("Technical diagnostics (safe to share)", expanded=False):
                st.json(diagnostics)
    except Exception as error:  # noqa: BLE001 - the page reports the class
        catalogue_error = type(error).__name__
        st.error(f"The OpenFooty views could not be read ({catalogue_error}).")

lab = load_lab_snapshot(st, database_url=lab_url, store_file=store_file)
source = data_source_state(configured=bool(database_url), error=catalogue_error)

render(
    st,
    hero(
        "Football intelligence, read-only",
        "Fixtures, evidence and stored forecasts from the canonical OpenFooty views. "
        "Nothing on this site writes, imputes a missing value or guesses a forecast.",
        eyebrow="OpenFooty",
        pills=[
            status_pill(
                f"Data source: {source['label']}",
                {"Connected": "ok", "Not configured": "warn"}.get(source["label"], "err"),
            ),
            status_pill(f"Build {BUILD_TAG}", "info"),
        ],
    ),
)

# A matchday header states the day's real count. An empty day says so; it never
# fills the space with a decorative "no fixtures" graphic.
if catalogue:
    today = as_utc(datetime.now(UTC)).date()
    today_rows = [
        row for row in catalogue
        if (kickoff := as_utc(row.get("kickoff_utc"))) and kickoff.date() == today
    ]
    ready_today = sum(
        1 for row in today_rows if row.get("core_input_status") == "core_inputs_present"
    )
    render(
        st,
        matchday_header(
            f"{len(today_rows)} fixture{'s' if len(today_rows) != 1 else ''} today",
            f"{today:%A %d %B %Y} (UTC) · {ready_today} with core inputs present",
            eyebrow="Matchday",
            pills=[
                status_pill("Catalogue read", "ok"),
                status_pill(f"{len(today_rows)} today", "info"),
            ],
        ),
    )

# One status line names the setting and the fix. It is the first caption on the
# page on purpose: a reader who cannot see data needs the reason before the
# figures.
if not database_url:
    st.warning(
        "Data source: Neon read-only URL not configured — no fixture data can be read. "
        f"Add {READONLY_DATABASE_URL_ENV} to Streamlit Secrets with the read-only "
        "OpenFooty app role to enable the catalogue, the fixture browser and the Lab."
    )
else:
    fetched = last_fetched_at(st)
    st.caption(
        "Data source: " + source["detail"] + (f" Last read at {fetched}." if fetched else "")
    )

# A telemetry upload that failed is a real fault the reader should see, but never
# with the credential in it: the message is redacted and cut before rendering.
for flag, label in (
    ("github_runtime_log_upload_error", "Automatic runtime-log upload failed"),
    ("github_readiness_upload_error", "Readiness heartbeat upload failed"),
):
    message = st.session_state.pop(flag, None)
    if message:
        st.warning(f"{label}: {redact_secrets(message, limit=300)}")

snapshot = catalogue_snapshot(catalogue, now=None)
stages = stage_snapshot(lab.get("records"))
evaluation = evaluation_snapshot(lab.get("ledger"))
metrics = dashboard_metrics(
    catalogue=snapshot,
    stages=stages,
    evaluation=evaluation,
    lab_configured=bool(lab_url),
)

section(st, "At a glance", "Counts read from the OpenFooty views and the Prediction Lab store.")
for start in range(0, len(metrics), 3):
    columns = st.columns(3)
    for column, item in zip(columns, metrics[start : start + 3]):
        with column:
            render(st, kpi(item.label, item.value, detail=item.detail, unknown=item.is_unknown))
if snapshot.get("undated"):
    st.caption(
        f"{snapshot['undated']} catalogue fixtures have no kick-off time and are counted "
        "in the total only."
    )
if later := (snapshot.get("later") or 0):
    st.caption(
        f"{later} more {'fixture kicks' if later == 1 else 'fixtures kick'} off after "
        "the next 7 days; they are counted in the total and appear under Fixture "
        "period: All fixtures."
    )

readiness = readiness_snapshot(snapshot)
section(st, "Prediction readiness", "Why a forecast is or is not available.")
readiness_pill = status_pill(
    readiness["headline"],
    {"value": "ok", "partial": "warn", "error": "err", "zero": "info"}.get(readiness["state"], "unknown"),
)
render(
    st,
    '<div class="of-panel">'
    f'<div class="of-fixture__meta">{readiness_pill}</div>'
    f'<p class="of-panel__body">{esc(readiness["detail"])}</p></div>',
)

# The next fixture to watch: the nearest upcoming kick-off in the catalogue, with
# a stable link into the Lab so a reader can look at its gates in one tap.
next_fixture = next_upcoming_fixture(catalogue)
if next_fixture is not None:
    section(st, "Next fixture to watch", "The nearest future kick-off in the catalogue.")
    home = next_fixture.get("home_team")
    away = next_fixture.get("away_team")
    ready = next_fixture.get("core_input_status") == "core_inputs_present"
    kickoff = as_utc(next_fixture.get("kickoff_utc"))
    kickoff_text = kickoff.strftime("%Y-%m-%d %H:%M UTC") if kickoff else "kick-off unknown"
    fixture_id = str(next_fixture.get("fixture_id") or "")
    lab_href = f"/Prediction_Lab?fixture={esc(fixture_id)}" if fixture_id else "/Prediction_Lab"
    render(
        st,
        fixture_card(
            home=home,
            away=away,
            competition=next_fixture.get("competition_name") or "Competition unknown",
            kickoff=kickoff_text,
            pills=[
                status_pill(
                    "Core inputs ready" if ready else "Awaiting inputs",
                    "ok" if ready else "warn",
                )
            ],
            action=f'<a href="{lab_href}">{esc("Open in Prediction Lab")}</a>',
            home_badge=str(home)[:2] if home else "",
            away_badge=str(away)[:2] if away else "",
        ),
    )

recent = recent_fixtures(st, limit=4)
if recent:
    section(st, "Recently viewed fixtures", "This session only; nothing is stored on the server.")
    render(
        st,
        chips(
            [
                (item["label"], f"/Match_Centre?fixture={item['fixture_id']}")
                for item in recent
            ]
        ),
    )

visited = recent_destinations(st)
if visited:
    by_key = {page.key: page for page in PAGES}
    links = [
        (by_key[key].title, by_key[key].href)
        for key in visited
        if key in by_key and key not in {"home", "search"}
    ]
    if links:
        st.caption("Recently visited")
        render(st, chips(links))

section(st, "Recent prediction activity", "The latest stored forecast stages, newest first.")
activity = recent_activity(lab.get("records"), limit=5)
if not lab_url:
    render(
        st,
        empty_state(
            "Prediction Lab database is not configured",
            "Forecast stages and evaluated results live in the separate Prediction Lab "
            "store. Without it this page cannot state what has been predicted.",
            action_href="/System_Information",
            action_label="See what is configured",
        ),
    )
elif lab.get("records_error"):
    render(
        st,
        note(
            f"The Prediction Lab store could not be read ({lab['records_error']}), so "
            "recent activity is unknown rather than empty.",
            "warn",
        ),
    )
elif not activity:
    render(
        st,
        empty_state(
            "No stored forecast stage",
            "The Prediction Lab store is reachable and holds no forecast stage. That is "
            "a statement about stored history, not about the fixtures.",
            action_href="/Upcoming_Fixtures",
            action_label="Browse upcoming fixtures",
        ),
    )
else:
    rows = [
        {
            "Match": item["match"],
            "Stage": item["stage"],
            "Predicted (UTC)": item["predicted_at_utc"],
            "Home": probability_cell(item["home"]),
            "Draw": probability_cell(item["draw"]),
            "Away": probability_cell(item["away"]),
        }
        for item in activity
    ]
    st.dataframe(rows, width="stretch", hide_index=True)

section(st, "Where to go next")
render(
    st,
    link_grid(
        [
            link_card(
                "/Upcoming_Fixtures",
                "Upcoming Fixtures",
                "Filter the catalogue by competition, period and team, and see which "
                "fixtures carry the inputs a forecast needs.",
                meta=f"{snapshot.get('upcoming') if snapshot.get('upcoming') is not None else '—'} upcoming",
            ),
            link_card(
                "/Prediction_Lab",
                "Prediction Lab",
                "One fixture in detail: its stored forecast stages, the change between "
                "them, and the readiness gates that allowed or blocked it.",
                meta="Forecast and gates",
            ),
            link_card(
                "/OpenFooty_Data",
                "OpenFooty Data",
                "The evidence behind a fixture: results, team and player statistics, "
                "availability, tactical profiles and provenance.",
                meta="Evidence and provenance",
            ),
            link_card(
                "/Match_Centre",
                "Match Centre",
                "One fixture in full: form, statistics, head-to-head, availability, "
                "tactics, prediction and the evidence behind each.",
                meta="Fixture in depth",
            ),
            link_card(
                "/Teams",
                "Teams",
                "Team profiles from verified results, and a two-team comparison of "
                "form, goals and data completeness.",
                meta="Club view",
            ),
            link_card(
                "/Competitions",
                "Competitions",
                "Season, participating teams, fixtures, coverage and readiness for "
                "each competition.",
                meta="League view",
            ),
            link_card(
                "/Calendar",
                "Calendar",
                "Day, week and month views with timezone support, competition filters "
                "and readiness markers.",
                meta="Schedule view",
            ),
            link_card(
                "/Prediction_History",
                "Prediction History",
                "Every fixture with a stored stage, its timeline, and whether the "
                "stored chain is intact.",
                meta="Portfolio view",
            ),
            link_card(
                "/Model_Performance",
                "Model Performance",
                "Fit-time validation of the probability mapping and measured results "
                "from the retained ledger, each with its sample size.",
                meta="Measured, with samples",
            ),
            link_card(
                "/System_Information",
                "System Information",
                "The deployed build, the data sources, the schema check and the "
                "read-only guarantees.",
                meta="Operational detail",
            ),
        ]
    ),
)

with st.expander("What this app shows", expanded=False):
    st.markdown(
        "- **Upcoming Fixtures**: the read-only Neon prediction views. Filter by "
        "competition, period, team or readiness. Readiness is shown per fixture; "
        "prediction execution stays blocked until the approved model inputs exist.\n"
        "- **Prediction Lab**: one fixture's stored forecast stages (early, updated, "
        "final), the movement between them, and every gate that allowed or blocked a "
        "forecast.\n"
        "- **Prediction History** and **Model Performance**: the retained evaluation "
        "ledger — what was predicted, what happened, and how the probability mapping "
        "has scored, always with its sample size.\n"
        "- **OpenFooty Data**: fixture, result, team and player statistics, "
        "availability and tactical evidence, with provenance.\n"
        "- **System Information**: what is configured, which build is running, and the "
        "read-only guarantees.\n"
        "- **Nothing here writes**: no provider collection, model execution or "
        "prediction-ledger write happens in this app."
    )

with st.expander("Deployment status", expanded=False):
    st.caption(f"Deployment build: {BUILD_TAG}")
    st.caption(
        "The deployed commit and interpreter are published at /app/static/build.json "
        "before the app starts, which is what release verification reads."
    )
    if not report_persistence_enabled(st):
        st.caption(
            "Render telemetry is not published: no GITHUB_REPORT_TOKEN is configured. "
            "The app itself is unaffected."
        )

if not onboarding_seen(st):
    with st.expander("New here? Start with three steps", expanded=True):
        st.markdown(
            "1. **Browse fixtures** and read the readiness marker: it says whether the "
            "data a forecast needs is present.\n"
            "2. **Open a fixture's evidence** in OpenFooty Data for its verified results, "
            "statistics and provenance.\n"
            "3. **Open the Prediction Lab** for the stored forecast stages and the "
            "gates that allowed or blocked them."
        )
        st.markdown(
            "- [Fixtures](/Upcoming_Fixtures) · [OpenFooty Data](/OpenFooty_Data) · "
            "[Prediction Lab](/Prediction_Lab) · [Glossary](/System_Information)"
        )
        if st.button("Got it", key="dashboard_onboarding_done"):
            mark_onboarding_seen(st)
            st.rerun()

st.caption(
    "Model estimates, not guarantees. If you bet, 18+ and only what you can afford to "
    "lose. A fixture with missing inputs shows no forecast rather than a guessed one."
)

try:
    record_readiness(st)
except Exception:
    pass
