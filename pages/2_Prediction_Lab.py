"""Prediction Lab: immutable forecast stages and the retained evaluation ledger.

The page is phone-first: each section keeps the essential forecast visible
without long scrolling. All sources are resolved server-side; the sidebar no
longer accepts free-text paths.
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dynamic_state import (
    DynamicStateError,
    comparison_block,
    load_dynamic_state,
    validate_state,
)
from openfooty_neon_cache import cached_read, clear_cache
from prediction_lab_data import (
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
    probability_change,
    probability_rows,
    provenance_summary,
    readiness_preflight,
    readiness_summary,
    resolve_data_path,
    resolve_fixture_selection,
    stage_health,
    stage_history,
    stage_summary,
)
from utc_time import as_utc

st.set_page_config(page_title="Prediction Lab", page_icon="⚽", layout="centered")
st.title("⚽ Prediction Lab")
st.caption("Immutable forecast stages and measured performance.")


def _parse_utc(value: str | None) -> datetime | None:
    return as_utc(value)


def _safe_error(error: Exception) -> str:
    """The exception class only.

    Database and file errors carry connection strings, absolute paths and SQL
    text in their message; the class name is what a reader can act on.
    """
    return type(error).__name__


def _days_until(value: str | None) -> str:
    kickoff = _parse_utc(value)
    if kickoff is None:
        return "unknown"
    hours = (kickoff - datetime.now(UTC)).total_seconds() / 3600
    if hours < 0:
        return "started"
    if hours < 48:
        return f"{hours:.0f} hours"
    return f"{hours / 24:.1f} days"


def _fixture_label(records, fixture_id: str) -> str:
    record = latest_record(records, fixture_id) or {}
    home = record.get("home_team") or record.get("home_team_name")
    away = record.get("away_team") or record.get("away_team_name")
    if home and away:
        return f"{home} vs {away}"
    kickoff = (record.get("kickoff_at_utc") or "")[:10]
    return f"{fixture_id[:8]} · {kickoff}" if kickoff else fixture_id[:8]


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def _metric(value, suffix: str = "") -> str:
    return "—" if value is None else f"{value}{suffix}"


def _pp_delta(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:+.1f}"


def _fixed(value, digits: int, suffix: str = "") -> str:
    return "—" if value is None else f"{value:.{digits}f}{suffix}"


try:
    database_url = str(st.secrets.get("DATABASE_URL", "") or "").strip()
except Exception:  # noqa: BLE001 - Streamlit secrets are optional
    database_url = ""

try:
    mapping_file = resolve_data_path(DEFAULT_MAPPING_PATH)
    store_file = resolve_data_path(DEFAULT_STAGE_STORE_PATH)
    dynamic_file = resolve_data_path(DEFAULT_DYNAMIC_STATE_PATH)
except PredictionLabPathError as error:
    st.error(str(error))
    st.stop()

with st.sidebar:
    st.header("Data sources")
    st.caption("History: PostgreSQL" if database_url else "History: SQLite fallback (local only)")
    st.caption(f"Mapping: {mapping_file.relative_to(REPO_ROOT)}")
    st.caption(f"Stage store: {store_file.relative_to(REPO_ROOT)}")
    st.caption(f"Dynamic state: {dynamic_file.relative_to(REPO_ROOT)}")
    if not database_url:
        st.info(
            "DATABASE_URL is not configured. The Lab is using the local SQLite "
            "fallback; PostgreSQL is required for production history and ledger "
            "evaluation."
        )
    if st.button("Refresh data", help="Drop the cached reads and reload everything."):
        clear_cache(st)
        st.rerun()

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
    mapping_error = _safe_error(error)

ledger_result = None
ledger_error = None
if database_url:
    try:
        ledger_result = cached_read(
            st,
            database_url,
            "lab_ledger_evaluation",
            lambda: ledger_evaluation(database_url),
        )
    except Exception as error:  # noqa: BLE001 - page boundary
        ledger_error = _safe_error(error)

requested_fixture = st.query_params.get("fixture", "")
if isinstance(requested_fixture, list):
    requested_fixture = requested_fixture[0] if requested_fixture else ""
selected_fixture = resolve_fixture_selection(fixtures, requested_fixture)
if fixtures:
    selected_fixture = st.selectbox(
        "Fixture",
        fixtures,
        index=fixtures.index(selected_fixture),
        format_func=lambda value: _fixture_label(records, value),
        key="lab_fixture",
        help="The URL keeps this fixture, so a forecast can be shared as a link.",
    )
    if selected_fixture != requested_fixture:
        st.query_params["fixture"] = selected_fixture

upcoming_tab, prediction_tab, history_tab, performance_tab, health_tab = st.tabs(
    ["Upcoming", "Prediction", "History", "Performance", "Data health"]
)

with upcoming_tab:
    st.subheader("Upcoming fixtures")
    if not fixtures:
        if database_url:
            st.info(
                "No forecast stages are stored yet. Save an early stage with "
                "`scripts/run_prediction_stage.py --database-url`."
            )
        else:
            st.info(
                "Prediction history is stored in PostgreSQL. Configure DATABASE_URL "
                "in Streamlit Secrets, or use the SQLite fallback for local development."
            )
    else:
        fixture_id = selected_fixture
        record = latest_record(records, fixture_id) or {}
        readiness = readiness_summary(record)
        columns = st.columns(3)
        columns[0].metric("Kickoff", _days_until(record.get("kickoff_at_utc")))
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
            column.metric(label, _percent(value))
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
            st.table(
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
            st.table(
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
                    st.table(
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
        st.table(
            [
                {
                    "Stage": (item.get("stage") or "—").title(),
                    "Predicted": item.get("predicted_at_utc"),
                    "Status": item.get("status"),
                    "Home": _percent((item.get("probabilities") or {}).get("home")),
                    "Draw": _percent((item.get("probabilities") or {}).get("draw")),
                    "Away": _percent((item.get("probabilities") or {}).get("away")),
                    "Mapping": item.get("mapping_id") or item.get("mapping_version"),
                    "Evidence IDs": ", ".join(item.get("evidence_ids") or []),
                }
                for item in history
            ]
        )
        changes = probability_change(history)
        if changes:
            st.table(
                [
                    {
                        "From": change["from_stage"],
                        "To": change["to_stage"],
                        "Home Δ": _pp_delta(change["home"]),
                        "Draw Δ": _pp_delta(change["draw"]),
                        "Away Δ": _pp_delta(change["away"]),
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
            columns = st.columns(3)
            columns[0].metric("Accuracy", _fixed(validation.get("accuracy_pct"), 2, "%"))
            columns[1].metric("Brier", _fixed(validation.get("multiclass_brier"), 4))
            columns[2].metric("Log loss", _fixed(validation.get("log_loss"), 4))

    if not database_url:
        st.info("DATABASE_URL is not configured. Ledger evaluation is unavailable.")
    elif ledger_error:
        st.error(f"Ledger evaluation failed: {ledger_error}")
        st.caption(
            "The underlying message is withheld because it can include connection "
            "strings or SQL text."
        )
    elif ledger_result:
        sample = ledger_result.get("evaluation_sample_assessment") or {}
        st.metric(
            "Verified unique fixtures",
            _metric(sample.get("verified_unique_fixtures")),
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
            columns[0].metric("Accuracy", _metric(model.get("accuracy_pct"), "%"))
            columns[1].metric("Brier", _metric(model.get("multiclass_brier")))
            columns[2].metric("Log loss", _metric(model.get("log_loss")))

        by_competition = ledger_result.get("model_metrics_by_competition") or {}
        if by_competition:
            st.write("**By competition**")
            st.table(
                [
                    {
                        "Competition": competition,
                        "Matches": metrics.get("matches"),
                        "Sample": metrics.get("sample_status", "unknown"),
                        "Accuracy": _metric(metrics.get("accuracy_pct"), "%"),
                        "Brier": _metric(metrics.get("multiclass_brier")),
                        "Log loss": _metric(metrics.get("log_loss")),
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
            st.table(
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
            st.table(bins)

        markets = ledger_result.get("market_metrics") or {}
        if markets:
            st.write("**Market metrics**")
            st.table(
                [
                    {
                        "Market": name,
                        "Matches": metrics.get("matches"),
                        "Accuracy": _metric(metrics.get("accuracy_pct"), "%"),
                        "Brier": _metric(metrics.get("brier")),
                        "Log loss": _metric(metrics.get("log_loss")),
                    }
                    for name, metrics in markets.items()
                ]
            )

        audit = ledger_result.get("eligibility_audit") or {}
        if audit:
            st.write("**Eligibility audit**")
            st.table([{"Metric": key, "Count": value} for key, value in audit.items()])

with health_tab:
    st.subheader("Data health")
    ledger_count = (ledger_result or {}).get("records_total")
    verified_fixtures = (
        (ledger_result or {}).get("evaluation_sample_assessment") or {}
    ).get("verified_unique_fixtures")
    health = stage_health(records)
    columns = st.columns(4)
    columns[0].metric("Stages", health["events"])
    columns[1].metric("Fixtures", summary.get("fixture_count", 0))
    columns[2].metric("Ledger rows", _metric(ledger_count))
    columns[3].metric("Verified fixtures", _metric(verified_fixtures))
    st.write(f"Latest stage: **{summary.get('latest_stage_at_utc') or '—'}**")
    st.write(f"Stage chain: **{summary.get('chain_status')}**")
    if health["summary_failures"]:
        st.error(f"Stage chain failures: {health['summary_failures']}")
    target = health.get("target") or {}
    if target.get("home_team") and target.get("away_team"):
        st.caption(f"Latest target: {target['home_team']} vs {target['away_team']}")
    if summary.get("fixtures"):
        st.table(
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
        st.error(f"Ledger evaluation failed: {ledger_error}")
        st.caption(
            "The underlying message is withheld because it can include connection "
            "strings or SQL text."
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
