"""Prediction Lab: one fixture, its stored forecast stages and its gates.

The page is phone-first: the fixture context stays visible above the tabs, the
forecast is one block rather than three loose tiles, and a blocked fixture keeps
its grids and names the blocker instead of quietly showing less.

History across fixtures and model performance live on their own pages; this page
answers "what does the model say about this match, and why".
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

from navigation_registry import breadcrumb_trail

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from database_connection import environment_prediction_database_url
from dynamic_state import (
    DynamicStateError,
    comparison_block,
    load_dynamic_state,
)
from prediction_lab_data import (
    CONNECTION_MISSING,
    DEFAULT_DYNAMIC_STATE_PATH,
    DEFAULT_MAPPING_PATH,
    DEFAULT_STAGE_STORE_PATH,
    LAB_DATABASE_URL_ENV,
    REPO_ROOT,
    PredictionLabPathError,
    component_rows,
    connection_message,
    connection_source,
    empty_history_notice,
    fixture_ids,
    ledger_notice,
    latest_record,
    probability_change,
    readiness_preflight,
    readiness_summary,
    resolve_data_path,
    resolve_database_url,
    resolve_fixture_selection,
    stage_health,
    stage_history,
    stage_summary,
)
from prediction_lab_view import (
    fixture_label,
    kickoff_summary,
    safe_error,
)
from ui_predictions import (
    LAB_TABS,
    change_rows,
    forecast_card,
    forecast_pill,
    gate_rows,
    history_rows,
    readiness_pill,
    stage_pill,
)
from ui_shared import display_frame, load_lab_snapshot, refresh_button, show_refresh_feedback
from ui_theme import (
    breadcrumbs,
    definition_list,
    empty_state,
    hero,
    inject,
    note,
    panel,
    render,
    section,
    status_pill,
)

st.set_page_config(page_title="Prediction Lab — OpenFooty", layout="wide")
inject(st, active="lab", page_key="lab")

render(st, breadcrumbs(breadcrumb_trail("lab")))

APPLIED_FIXTURE_PARAM = "_lab_applied_fixture_param"


def _optional_streamlit_secret(name: str) -> str:
    """Read an optional Streamlit secret without masking container env config.

    On container hosts there may be no Streamlit secrets file at all. Accessing
    st.secrets can then raise; that must not discard the explicit read-only URL
    already supplied through the process environment.
    """
    try:
        return str(st.secrets.get(name, "") or "").strip()
    except Exception:  # noqa: BLE001 - secrets are optional on container hosts
        return ""


_environment_lab_url = environment_prediction_database_url()
_secret_lab_url = _optional_streamlit_secret("OPENFOOTY_PREDICTION_DATABASE_URL")
_legacy_lab_url = _optional_streamlit_secret("DATABASE_URL")
database_url = resolve_database_url(
    _environment_lab_url,
    _secret_lab_url,
    _legacy_lab_url,
)
# The Lab reads its own store. Naming the variable that actually supplied the URL
# is what keeps an operator from pointing it at the canonical read-only database.
lab_connection_source = connection_source(
    ("OPENFOOTY_PREDICTION_DATABASE_URL (environment)", _environment_lab_url),
    ("OPENFOOTY_PREDICTION_DATABASE_URL (secrets)", _secret_lab_url),
    ("DATABASE_URL (secrets)", _legacy_lab_url),
)

try:
    mapping_file = resolve_data_path(DEFAULT_MAPPING_PATH)
    store_file = resolve_data_path(DEFAULT_STAGE_STORE_PATH)
    dynamic_file = resolve_data_path(DEFAULT_DYNAMIC_STATE_PATH)
except PredictionLabPathError as error:
    st.error(str(error))
    st.stop()

with st.sidebar:
    st.header("Data sources")
    # Naming the SQLite file unconditionally reads as "this is where stages
    # live", but load_stage_records prefers PostgreSQL whenever a database is
    # configured and only falls back to the file when there is none.
    if database_url:
        st.caption("History: PostgreSQL, read-only")
        st.caption("Forecast stages: PostgreSQL, read-only")
    else:
        st.caption("History: local SQLite file only")
        st.caption(f"Stage store: {store_file.relative_to(REPO_ROOT)}")
    st.caption(f"Mapping: {mapping_file.relative_to(REPO_ROOT)}")
    st.caption(f"Dynamic state: {dynamic_file.relative_to(REPO_ROOT)}")
    st.caption("[System Information](/System_Information) has the full picture.")
    show_refresh_feedback(st)
    refresh_button(
        st,
        key="lab_refresh",
        rerun=True,
        help_text="Drop the cached reads and reload everything.",
    )

render(
    st,
    hero(
        "Prediction Lab",
        "One fixture, its stored forecast stages, and every gate that allowed or "
        "blocked a forecast. Stages are immutable: a new stage is added, never edited.",
        eyebrow="Predictions",
    ),
)

if not database_url:
    # One message for one condition. The page used to state the missing setting in a
    # warning and again in a ledger notice, each naming the same variable.
    st.warning(
        "This Lab has no PostgreSQL connection, so it is reading a local SQLite file: "
        "everything below describes that file, not your stored history. The "
        "ledger evaluation is unavailable for the same reason. "
        f"Set {LAB_DATABASE_URL_ENV} (or the legacy DATABASE_URL Streamlit secret) to "
        "the separate Prediction Lab database, never the canonical OpenFooty one."
    )

with st.spinner("Reading stored predictions and evidence…"):
    snapshot = load_lab_snapshot(st, database_url=database_url, store_file=store_file)

records = snapshot.get("records") or []
records_error = snapshot.get("records_error")

if records_error:
    source = f" from {lab_connection_source}" if lab_connection_source else ""
    st.error(
        f"Prediction history could not be loaded{source} ({records_error}). The "
        "underlying message is withheld because it can include connection strings."
    )

fixtures = fixture_ids(records)
summary = stage_summary(records, database_url=database_url or None)
ledger_state = snapshot.get("ledger_state")
ledger_message = (
    ledger_notice(
        database_url,
        ledger_state,
        snapshot.get("ledger_error"),
        snapshot.get("ledger_error_state"),
    )
    if database_url
    else None
)
if ledger_message:
    level, message = ledger_message
    if level == "error":
        st.error(message)
    elif level == "warning":
        st.warning(message)
    else:
        st.info(message)

if database_url:
    st.caption(
        "Connection supplied by "
        f"{lab_connection_source or 'an unrecorded setting'}; reads run in a "
        "read-only transaction."
    )
render(
    st,
    definition_list(
        [
            ("Stored stages", summary.get("stage_count", 0)),
            ("Fixtures with a stage", summary.get("fixture_count", 0)),
            ("Latest stage (UTC)", summary.get("latest_stage_at_utc") or "—"),
            ("Stage chain", summary.get("chain_status")),
        ]
    ),
)


def _render_empty_history() -> None:
    """One wording for "no stages", and a way out when the database is readable."""
    level, message = empty_history_notice(database_url)
    if level == "error":
        st.error(message)
    elif level == "warning":
        st.warning(message)
    else:
        st.info(message)
    if database_url:
        render(
            st,
            empty_state(
                "Nothing to inspect yet",
                "The store holds no forecast stage, so there is no prediction to show. "
                "The catalogue still says what is known about each fixture.",
                action_href="/Upcoming_Fixtures",
                action_label="Open the fixture browser",
            ),
        )


requested_fixture = st.query_params.get("fixture", "")
if isinstance(requested_fixture, list):
    requested_fixture = requested_fixture[0] if requested_fixture else ""
selected_fixture = resolve_fixture_selection(fixtures, requested_fixture)
if fixtures:
    # A widget keeps its stored value, so index= is only an initial default: a
    # link followed in an open tab was ignored and then the stale selection was
    # written back over it. The parameter is therefore applied to the widget state
    # when it has changed since this session last applied it, and a reader's own
    # choice is recorded so it is not mistaken for a stale one.
    if (
        requested_fixture
        and requested_fixture in fixtures
        and st.session_state.get(APPLIED_FIXTURE_PARAM) != requested_fixture
    ):
        st.session_state["lab_fixture"] = requested_fixture
        st.session_state[APPLIED_FIXTURE_PARAM] = requested_fixture
    widget_options = {}
    if "lab_fixture" not in st.session_state:
        widget_options["index"] = fixtures.index(selected_fixture)
    selected_fixture = st.selectbox(
        "Fixture",
        fixtures,
        format_func=lambda value: fixture_label(records, value),
        key="lab_fixture",
        help="The URL keeps this fixture, so a forecast can be shared as a link.",
        **widget_options,
    )
    if selected_fixture != requested_fixture:
        st.query_params["fixture"] = selected_fixture
        st.session_state[APPLIED_FIXTURE_PARAM] = selected_fixture

if not fixtures:
    _render_empty_history()
    st.stop()

fixture_id = selected_fixture
record = latest_record(records, fixture_id) or {}
readiness = readiness_summary(record)
preflight = readiness_preflight(record)

home = record.get("home_team") or record.get("home_team_name") or "Home"
away = record.get("away_team") or record.get("away_team_name") or "Away"
competition = record.get("competition_name") or record.get("competition") or "Competition unknown"
kickoff = record.get("kickoff_at_utc")

render(
    st,
    panel(
        f"{home} vs {away}",
        "",
        extra=(
            '<div class="of-fixture__top"><span>'
            + str(competition)
            + "</span><span>"
            + str(kickoff or "kick-off unknown")
            + "</span></div>"
            '<div class="of-fixture__meta">'
            + "".join(
                [
                    forecast_pill(record),
                    stage_pill(record),
                    readiness_pill(readiness),
                    status_pill(f"Kickoff {kickoff_summary(kickoff)}", "info"),
                ]
            )
            + "</div>"
            '<p class="of-muted" style="margin:0.55rem 0 0 0">Fixture '
            f"<code>{fixture_id}</code></p>"
        ),
    ),
)

prediction_tab, history_tab, readiness_tab = st.tabs(list(LAB_TABS))

with prediction_tab:
    render(st, forecast_card(record))
    rows = component_rows(record)
    if rows:
        section(st, "Component scores", "The evidence behind the probability triple.")
        st.dataframe(
            display_frame(
                [
                    {
                        "Component": key.replace("_", " ").title(),
                        "Home": home_score,
                        "Away": away_score,
                    }
                    for key, home_score, away_score in rows
                ]
            ),
            width="stretch",
            hide_index=True,
        )
    else:
        render(
            st,
            note(
                "No component scores are stored for this stage. A blocked forecast "
                "carries none by design: missing inputs are never imputed.",
                "warn",
            ),
        )
    if record.get("tactics_basis"):
        st.caption(f"Tactics basis: {record['tactics_basis']}")
    if record.get("explanation"):
        st.write(record["explanation"])
    if readiness.get("flags"):
        st.warning("Missing or limited evidence: " + ", ".join(readiness["flags"]))
    if readiness.get("blockers"):
        st.error("Blocked: " + ", ".join(readiness["blockers"]))
    provenance = {
        "Model version": record.get("model_version") or "—",
        "Mapping": record.get("mapping_id") or record.get("mapping_version") or "—",
        "Mapping SHA-256": record.get("mapping_sha256") or "—",
        "Feature schema": record.get("feature_schema_version") or "—",
        "Predicted (UTC)": record.get("predicted_at_utc") or "—",
        "Evidence IDs": ", ".join(record.get("evidence_ids") or []) or "—",
    }
    with st.expander("Provenance", expanded=False):
        render(st, definition_list(provenance.items()))

with history_tab:
    history = stage_history(records, fixture_id)
    section(st, "Stored stages", "Oldest first. Each stage is immutable.")
    st.dataframe(display_frame(history_rows(history)), width="stretch", hide_index=True)
    changes = probability_change(history)
    if changes:
        section(st, "Movement between stages", "Percentage points, not percentages.")
        st.dataframe(display_frame(change_rows(changes)), width="stretch", hide_index=True)
    else:
        render(
            st,
            note(
                "A single stage has nothing to compare against, so no movement is shown.",
                "info",
            ),
        )

with readiness_tab:
    section(st, "Readiness preflight", "Every gate, its status and its reason.")
    st.dataframe(display_frame(gate_rows(preflight)), width="stretch", hide_index=True)

    health = stage_health(records)
    section(st, "Stage chain health", "One row per fixture that has a stored stage.")
    if health["summary_failures"]:
        st.error(f"Stage chain failures: {health['summary_failures']}")
    if summary.get("fixtures"):
        st.dataframe(
            display_frame(
                [
                    {
                        "Fixture": item["fixture_id"],
                        "Stages": ", ".join(item.get("stages") or []),
                        "Latest": item.get("latest_stage"),
                        "Chain": item.get("chain_status"),
                        "Mapping ID": item.get("mapping_id"),
                        "Cross-mapping": item.get("cross_mapping"),
                    }
                    for item in summary["fixtures"]
                ]
            ),
            width="stretch",
            hide_index=True,
        )
    else:
        st.caption("No fixture has a stored stage, so there is no chain to report.")

    home_team_id = str(record.get("home_team_id") or "")
    away_team_id = str(record.get("away_team_id") or "")
    if dynamic_file.exists():
        try:
            dynamic = load_dynamic_state(dynamic_file)
            dynamic_error = None
        except DynamicStateError as error:
            dynamic = None
            dynamic_error = error
    else:
        dynamic = None
        dynamic_error = None
    if dynamic_error is not None:
        st.warning(f"Dynamic state ignored: {dynamic_error}")
    elif dynamic is None:
        st.caption("No dynamic state snapshot found at data/dynamic-team-strength.json.")
    elif home_team_id and away_team_id:
        static_difference = record.get("component_difference")
        block = comparison_block(
            dynamic,
            home_team_id=home_team_id,
            away_team_id=away_team_id,
            static_difference=(
                float(static_difference) if static_difference is not None else None
            ),
        )
        section(st, "Dynamic state", "A stored snapshot beside the static forecast.")
        st.caption(
            f"{block['state_version']} · {block['updated_at_utc']} · "
            f"valid={block['validation']['valid']} · "
            f"age={block['validation']['age_hours']}h · "
            f"teams={block['validation']['teams']}"
        )
        if block["dynamic"]:
            st.dataframe(
                display_frame(
                    [
                        {
                            "": "Dynamic",
                            "Net difference": block["dynamic"]["difference"],
                            "Uncertainty": block["dynamic"]["uncertainty"],
                        }
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
            st.caption(
                "Dynamic strength is in log-goal-rate units; the stored static forecast "
                "is preserved and not recomputed."
            )
        if block["validation"].get("issues"):
            st.warning("Dynamic state issues: " + ", ".join(block["validation"]["issues"]))
    else:
        st.caption(
            "The stored stage carries no team identifiers, so no dynamic comparison is made."
        )

st.divider()
st.caption(
    "Reads run in a read-only transaction against the Prediction Lab store. This page "
    "never executes the model, never edits a stage and never writes a prediction."
)
