"""Prediction Lab: immutable forecast stages and the retained evaluation ledger.

The page is phone-first: each section keeps the essential forecast visible
without long scrolling. All sources are resolved server-side; the sidebar no
longer accepts free-text paths.
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dynamic_state import (
    DynamicStateError,
    comparison_block,
    load_dynamic_state,
    validate_state,
)
from database_connection import environment_prediction_database_url
from openfooty_neon_cache import cached_read, clear_cache
from prediction_lab_data import (
    LAB_DATABASE_URL_ENV,
    CONNECTION_MISSING,
    classify_connection_error,
    connection_message,
    connection_source,
    DEFAULT_DYNAMIC_STATE_PATH,
    DEFAULT_MAPPING_PATH,
    DEFAULT_STAGE_STORE_PATH,
    REPO_ROOT,
    PredictionLabPathError,
    component_rows,
    fixture_ids,
    latest_record,
    ledger_evaluation,
    load_stage_records,
    mapping_summary,
    period_text,
    probability_change,
    probability_rows,
    provenance_summary,
    readiness_preflight,
    readiness_summary,
    resolve_data_path,
    resolve_database_url,
    resolve_fixture_selection,
    stage_health,
    stage_history,
    stage_summary,
)
from prediction_storage import ledger_store_state
from prediction_lab_view import (
    days_until,
    display_frame,
    fixed,
    fixture_label,
    metric,
    percent,
    pp_delta,
    safe_error,
)

st.set_page_config(page_title="Prediction Lab", page_icon="⚽", layout="centered")
st.title("⚽ Prediction Lab")
st.caption("Immutable forecast stages and measured performance.")


def _table(rows: list[dict[str, object]]) -> None:
    """A dense grid that scrolls horizontally on a phone.

    ``st.table`` renders a fixed HTML table: its right-hand columns fall outside
    the viewport on a 390-pixel screen and nothing can scroll them into view.
    """
    st.dataframe(display_frame(rows), width="stretch", hide_index=True)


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
        st.caption(
            "Stage store file (fallback, unused while PostgreSQL is configured): "
            f"{store_file.relative_to(REPO_ROOT)}"
        )
    else:
        st.caption("History: local SQLite file only")
        st.caption(f"Stage store: {store_file.relative_to(REPO_ROOT)}")
    st.caption(f"Mapping: {mapping_file.relative_to(REPO_ROOT)}")
    st.caption(f"Dynamic state: {dynamic_file.relative_to(REPO_ROOT)}")
    if not database_url:
        st.warning(
            "This Lab is not connected to PostgreSQL. It is reading a local SQLite "
            "file, which is empty on a deployment, so everything below is a "
            "statement about that file and not about your stored history. "
            f"{connection_message(CONNECTION_MISSING)} Set {LAB_DATABASE_URL_ENV} "
            "(or the legacy DATABASE_URL Streamlit secret) to the separate "
            "Prediction Lab database; never the canonical OpenFooty database, whose "
            "read-only URL is a different setting."
        )
    if st.button("Refresh data", help="Drop the cached reads and reload everything."):
        clear_cache(st)
        st.rerun()

with st.spinner("Reading stored predictions and evidence…"):
    try:
        records = cached_read(
            st,
            database_url,
            "lab_stage_records",
            lambda: load_stage_records(store_file, database_url=database_url or None),
            params=str(store_file),
        )
    except Exception as error:  # noqa: BLE001 - page boundary
        st.error(
            "Prediction history could not be loaded from PostgreSQL: "
            f"{type(error).__name__}"
        )
        records = []

    fixtures = fixture_ids(records)
    summary = stage_summary(records, database_url=database_url or None)

    try:
        mapping = cached_read(
            st,
            "",
            "lab_probability_mapping",
            lambda: mapping_summary(DEFAULT_MAPPING_PATH),
            params=DEFAULT_MAPPING_PATH,
        )
        mapping_error = None
    except Exception as error:  # noqa: BLE001 - page boundary
        mapping = {}
        mapping_error = safe_error(error)

    ledger_result = None
    ledger_error = None
    ledger_error_state = None
    ledger_state = None
    if database_url:
        try:
            ledger_state = cached_read(
                st,
                database_url,
                "lab_ledger_state",
                lambda: ledger_store_state(database_url),
            )
        except Exception as error:  # noqa: BLE001 - the read below reports failures
            ledger_state = {"state": "unavailable", "error_type": type(error).__name__}
        try:
            ledger_result = cached_read(
                st,
                database_url,
                "lab_ledger_evaluation",
                lambda: ledger_evaluation(database_url),
            )
        except Exception as error:  # noqa: BLE001 - page boundary
            ledger_error = safe_error(error)
            ledger_error_state = classify_connection_error(error)

requested_fixture = st.query_params.get("fixture", "")
if isinstance(requested_fixture, list):
    requested_fixture = requested_fixture[0] if requested_fixture else ""
selected_fixture = resolve_fixture_selection(fixtures, requested_fixture)
if fixtures:
    selected_fixture = st.selectbox(
        "Fixture",
        fixtures,
        index=fixtures.index(selected_fixture),
        format_func=lambda value: fixture_label(records, value),
        key="lab_fixture",
        help="The URL keeps this fixture, so a forecast can be shared as a link.",
    )
    if selected_fixture != requested_fixture:
        st.query_params["fixture"] = selected_fixture

upcoming_tab, prediction_tab, history_tab, performance_tab, health_tab = st.tabs(
    ["Upcoming", "Prediction", "History", "Performance", "Health"]
)

with upcoming_tab:
    st.subheader("Upcoming fixtures")
    if not fixtures:
        if database_url:
            st.info(
                "The database returned no forecast stages. That is a statement about "
                "stored history, not about fixtures: run "
                "`scripts/run_prediction_stage.py --database-url` to record an early "
                "stage."
            )
        else:
            st.error(
                "No database is configured, so the Lab cannot tell whether any "
                "forecast stages exist. Configure "
                f"{LAB_DATABASE_URL_ENV} (or the legacy DATABASE_URL Streamlit "
                "secret) with the Prediction Lab database URL."
            )
    else:
        fixture_id = selected_fixture
        record = latest_record(records, fixture_id) or {}
        readiness = readiness_summary(record)
        columns = st.columns(3)
        columns[0].metric("Kickoff", days_until(record.get("kickoff_at_utc")))
        columns[1].metric("Stage", (record.get("stage") or "—").title())
        columns[2].metric("Readiness", readiness.get("status") or "—")
        st.write(f"**Fixture** `{fixture_id}`")
        st.write(f"Kickoff: {record.get('kickoff_at_utc') or 'unknown'}")
        if readiness.get("flags"):
            st.warning("Limited evidence: " + ", ".join(readiness["flags"]))
        if readiness.get("blockers"):
            st.error("Blocked: " + ", ".join(readiness["blockers"]))

with prediction_tab:
    st.subheader("Fixture prediction")
    if not fixtures:
        st.info("No forecast is available.")
    else:
        fixture_id = selected_fixture
        record = latest_record(records, fixture_id) or {}
        columns = st.columns(3)
        for column, (label, value) in zip(columns, probability_rows(record)):
            column.metric(label, percent(value))
        provenance = provenance_summary(record)
        st.caption(
            f"{provenance.get('model_version')} · {provenance.get('mapping_id')} · "
            f"{record.get('stage')} · {record.get('predicted_at_utc')}"
        )
        st.caption(
            f"Mapping SHA-256: {provenance.get('mapping_sha256') or '—'} · "
            f"Feature schema: {provenance.get('feature_schema_version') or '—'}"
        )
        if provenance.get("evidence_ids"):
            st.caption("Evidence IDs: " + ", ".join(provenance["evidence_ids"]))
        rows = component_rows(record)
        if rows:
            _table(
                [{"Component": key.replace("_", " ").title(), "Home": home, "Away": away}
                 for key, home, away in rows]
            )
        if record.get("tactics_basis"):
            st.write(f"Tactics basis: {record['tactics_basis']}")
        if record.get("explanation"):
            st.write(record["explanation"])
        readiness = readiness_summary(record)
        if readiness.get("flags"):
            st.warning("Missing or limited evidence: " + ", ".join(readiness["flags"]))
        preflight = readiness_preflight(record)
        with st.expander("Readiness preflight", expanded=bool(preflight["blockers"])):
            _table(
                [
                    {
                        "Gate": gate["gate"],
                        "Status": gate["status"],
                        "Reason": gate["reason"],
                    }
                    for gate in preflight["gates"]
                ]
            )

        home_team_id = str(record.get("home_team_id") or "")
        away_team_id = str(record.get("away_team_id") or "")
        if home_team_id and away_team_id and dynamic_file.exists():
            try:
                dynamic = load_dynamic_state(dynamic_file)
            except DynamicStateError as error:
                st.warning(f"Dynamic state ignored: {error}")
            else:
                static_difference = record.get("component_difference")
                block = comparison_block(
                    dynamic,
                    home_team_id=home_team_id,
                    away_team_id=away_team_id,
                    static_difference=(
                        float(static_difference) if static_difference is not None else None
                    ),
                )
                st.divider()
                st.write(f"**Dynamic state** · {block['state_version']} · {block['updated_at_utc']}")
                validation = block["validation"]
                st.caption(
                    f"valid={validation['valid']} · age={validation['age_hours']}h · "
                    f"teams={validation['teams']}"
                )
                if block["dynamic"]:
                    _table(
                        [
                            {
                                "": "Dynamic",
                                "Net difference": block["dynamic"]["difference"],
                                "Uncertainty": block["dynamic"]["uncertainty"],
                            }
                        ]
                    )
                    st.caption(
                        "Dynamic strength is in log-goal-rate units; the stored static "
                        "forecast is preserved and not recomputed."
                    )
                if validation["issues"]:
                    st.warning("Dynamic state issues: " + ", ".join(validation["issues"]))

with history_tab:
    st.subheader("Prediction history")
    if not fixtures:
        st.info("No forecast stages are stored yet.")
    else:
        fixture_id = selected_fixture
        history = stage_history(records, fixture_id)
        _table(
            [
                {
                    "Stage": (item.get("stage") or "—").title(),
                    "Predicted": item.get("predicted_at_utc"),
                    "Status": item.get("status"),
                    "Home": percent((item.get("probabilities") or {}).get("home")),
                    "Draw": percent((item.get("probabilities") or {}).get("draw")),
                    "Away": percent((item.get("probabilities") or {}).get("away")),
                    "Mapping": item.get("mapping_id") or item.get("mapping_version"),
                    "Evidence IDs": ", ".join(item.get("evidence_ids") or []),
                }
                for item in history
            ]
        )
        changes = probability_change(history)
        if changes:
            _table(
                [
                    {
                        "From": change["from_stage"],
                        "To": change["to_stage"],
                        "Home Δ": pp_delta(change["home"]),
                        "Draw Δ": pp_delta(change["draw"]),
                        "Away Δ": pp_delta(change["away"]),
                    }
                    for change in changes
                ]
            )

with performance_tab:
    st.subheader("Performance dashboard")
    if mapping_error:
        st.error(f"Probability mapping could not be read: {mapping_error}")
        st.caption(
            "The underlying message is withheld because it can include file paths "
            "or database details."
        )
    else:
        st.write(
            f"Mapping **{mapping.get('mapping_version')}** · "
            f"{mapping.get('mapping_schema_version')} · "
            f"`{mapping.get('mapping_sha256')}`"
        )
        validation = mapping.get("validation") or {}
        if validation:
            # The provenance is in the labels, not only in the caption below:
            # these are the mapping's fit-time figures, and a reader who scans
            # tiles on a page headed "Performance dashboard" otherwise takes
            # them for this app's measured prediction performance.
            st.write("**Probability mapping validation (recorded at fit time)**")
            columns = st.columns(3)
            columns[0].metric(
                "Validation accuracy", fixed(validation.get("accuracy_pct"), 2, "%")
            )
            columns[1].metric(
                "Validation Brier", fixed(validation.get("multiclass_brier"), 4)
            )
            columns[2].metric(
                "Validation log loss", fixed(validation.get("log_loss"), 4)
            )
            st.caption(
                "Held-out validation of the probability mapping: "
                f"{metric(mapping.get('validation_rows'))} matches, "
                f"{period_text(mapping.get('validation_period'))}. Trained on "
                f"{metric(mapping.get('train_rows'))} matches, "
                f"{period_text(mapping.get('train_period'))}. These are the "
                "mapping's recorded figures, not live prediction performance."
            )

    if not database_url:
        st.info(
            "No database is configured, so ledger evaluation is unavailable. Set "
            f"{LAB_DATABASE_URL_ENV} (or the legacy DATABASE_URL Streamlit secret)."
        )
    elif (ledger_state or {}).get("state") == "absent":
        # An unprovisioned ledger and a ledger with no settled rows both load as
        # zero records; only the first is a setup problem, and calling it
        # "zero performance" would be wrong.
        st.warning(
            "The Prediction Lab database has no prediction_ledger table, so there "
            "is nothing to evaluate yet. This is a setup state, not a performance "
            "result of zero."
        )
        st.caption(
            "Provision it with: python scripts/apply_schema_migrations.py "
            "--database-url \"$OPENFOOTY_PREDICTION_DATABASE_URL\" --apply"
        )
    elif ledger_error:
        st.error(
            f"Ledger evaluation failed ({ledger_error}). "
            f"{connection_message(ledger_error_state)}"
        )
        st.caption(
            "The underlying message is withheld because it can include connection "
            "strings or SQL text."
        )
    elif ledger_result:
        sample = ledger_result.get("evaluation_sample_assessment") or {}
        st.metric(
            "Verified unique fixtures",
            metric(sample.get("verified_unique_fixtures")),
        )
        st.caption(sample.get("message") or "")
        sample_status = sample.get("status")
        if sample_status in {"insufficient_sample", "no_verified_results"}:
            st.warning(
                "No accuracy, Brier or log-loss claim is shown while the verified "
                "sample is below the descriptive minimum."
            )
        else:
            model = ledger_result.get("model") or {}
            columns = st.columns(3)
            columns[0].metric("Accuracy", metric(model.get("accuracy_pct"), "%"))
            columns[1].metric("Brier", metric(model.get("multiclass_brier")))
            columns[2].metric("Log loss", metric(model.get("log_loss")))

        by_competition = ledger_result.get("model_metrics_by_competition") or {}
        if by_competition:
            st.write("**By competition**")
            _table(
                [
                    {
                        "Competition": competition,
                        "Matches": metrics.get("matches"),
                        "Sample": metrics.get("sample_status", "unknown"),
                        "Accuracy": metric(metrics.get("accuracy_pct"), "%"),
                        "Brier": metric(metrics.get("multiclass_brier")),
                        "Log loss": metric(metrics.get("log_loss")),
                    }
                    for competition, metrics in by_competition.items()
                ]
            )

        attribution = ledger_result.get("error_attribution") or {}
        categories = attribution.get("categories") or []
        if categories:
            st.write("**Error attribution**")
            st.caption(
                f"{attribution.get('incorrect_forecasts', 0)} incorrect forecasts · "
                f"{attribution.get('sample_status', 'unknown')}"
            )
            _table(
                [
                    {
                        "Category": item.get("category"),
                        "Count": item.get("count"),
                        "Evidence": "; ".join(item.get("reasons") or []),
                    }
                    for item in categories
                ]
            )

        calibration = ledger_result.get("top_outcome_calibration") or {}
        bins = calibration.get("bins") or []
        if bins:
            st.write("**Top-outcome calibration**")
            _table(bins)

        markets = ledger_result.get("market_metrics") or {}
        if markets:
            st.write("**Market metrics**")
            _table(
                [
                    {
                        "Market": name,
                        "Matches": metrics.get("matches"),
                        "Accuracy": metric(metrics.get("accuracy_pct"), "%"),
                        "Brier": metric(metrics.get("brier")),
                        "Log loss": metric(metrics.get("log_loss")),
                    }
                    for name, metrics in markets.items()
                ]
            )

        audit = ledger_result.get("eligibility_audit") or {}
        if audit:
            st.write("**Eligibility audit**")
            _table([{"Metric": key, "Count": value} for key, value in audit.items()])

with health_tab:
    st.subheader("Health")
    ledger_count = (ledger_result or {}).get("records_total")
    verified_fixtures = (
        (ledger_result or {}).get("evaluation_sample_assessment") or {}
    ).get("verified_unique_fixtures")
    health = stage_health(records)
    columns = st.columns(4)
    columns[0].metric("Stages", health["events"])
    columns[1].metric("Fixtures", summary.get("fixture_count", 0))
    columns[2].metric("Ledger rows", metric(ledger_count))
    columns[3].metric("Verified fixtures", metric(verified_fixtures))
    st.write(f"Latest stage: **{summary.get('latest_stage_at_utc') or '—'}**")
    st.write(f"Stage chain: **{summary.get('chain_status')}**")
    if health["summary_failures"]:
        st.error(f"Stage chain failures: {health['summary_failures']}")
    target = health.get("target") or {}
    if target.get("home_team") and target.get("away_team"):
        st.caption(f"Latest target: {target['home_team']} vs {target['away_team']}")
    if summary.get("fixtures"):
        _table(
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
        )
    if mapping_error:
        st.error(f"Probability mapping could not be read: {mapping_error}")
        st.caption(
            "The underlying message is withheld because it can include file paths "
            "or database details."
        )
    else:
        st.write(
            f"Mapping: **{mapping.get('mapping_version')}** · "
            f"`{mapping.get('mapping_sha256')}`"
        )
        st.caption(
            f"Mapping ID: {mapping.get('mapping_version')} · "
            f"stage chains: {summary.get('chain_status')}"
        )
    if not database_url:
        st.info("Database not configured; ledger counts are unavailable.")
    elif ledger_error:
        st.error(
            f"Ledger evaluation failed ({ledger_error}). "
            f"{connection_message(ledger_error_state)}"
        )
        st.caption(
            "The underlying message is withheld because it can include connection "
            "strings or SQL text."
        )
    else:
        st.caption(
            f"Prediction Lab connection supplied by {lab_connection_source or 'an unrecorded setting'}; "
            "reads run in a read-only transaction."
        )

    if dynamic_file.exists():
        try:
            dynamic = load_dynamic_state(dynamic_file)
        except DynamicStateError as error:
            st.warning(f"Dynamic state: {error}")
        else:
            validation = validate_state(dynamic)
            st.write(
                f"Dynamic state: **{validation['state_version']}** · "
                f"valid={validation['valid']} · teams={validation['teams']} · "
                f"age={validation['age_hours']}h"
            )
            if validation["issues"]:
                st.warning("Dynamic state issues: " + ", ".join(validation["issues"]))
    else:
        st.caption("No dynamic state snapshot found at data/dynamic-team-strength.json.")
