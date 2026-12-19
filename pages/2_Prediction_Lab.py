"""Prediction Lab: engine evidence, immutable forecast stages and performance.

The page is phone-first: each section keeps the essential forecast visible
without long scrolling, and the sidebar only configures the evidence paths.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dynamic_state import DynamicStateError, comparison_block, load_dynamic_state, validate_state
from prediction_lab_data import (
    component_rows,
    evaluation_summary,
    fixture_ids,
    latest_record,
    load_stage_records,
    mapping_summary,
    probability_change,
    probability_rows,
    readiness_summary,
    resolve_fixture_selection,
    snapshot_health,
    stage_history,
)

st.set_page_config(page_title="Prediction Lab", page_icon="⚽", layout="centered")
st.title("⚽ Prediction Lab")
st.caption("Engine evidence, immutable forecast stages and measured performance.")


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _days_until(value: str | None) -> str:
    kickoff = _parse_utc(value)
    if kickoff is None:
        return "unknown"
    hours = (kickoff - datetime.now(timezone.utc)).total_seconds() / 3600
    if hours < 0:
        return "started"
    if hours < 48:
        return f"{hours:.0f} hours"
    return f"{hours / 24:.1f} days"


def _fixture_label(records, fixture_id: str, target: dict) -> str:
    record = latest_record(records, fixture_id) or {}
    if target and record.get("kickoff_at_utc") == target.get("kickoff_utc"):
        return f"{target.get('home_team')} vs {target.get('away_team')}"
    kickoff = (record.get("kickoff_at_utc") or "")[:10]
    return f"{fixture_id[:8]} · {kickoff}"


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


try:
    database_url = str(st.secrets.get("DATABASE_URL", "") or "").strip()
except Exception:
    database_url = ""

with st.sidebar:
    st.header("Evidence")
    snapshot_dir = st.text_input("Snapshot directory", "data/espn_snapshot_2024_25")
    store_path = st.text_input(
        "SQLite fallback store",
        "data/prediction-stages.sqlite3",
        help=(
            "Local development only. When DATABASE_URL is configured, forecast "
            "history is read from PostgreSQL and this path is ignored."
        ),
    )
    mapping_path = st.text_input("Probability mapping", "data/probability-mapping-v1.json")
    dataset_path = st.text_input("Evaluation dataset", "data/espn_snapshot_2024_25/component-dataset.json")
    dynamic_path = st.text_input(
        "Dynamic state", "data/espn_snapshot_2024_25/dynamic-team-strength.json"
    )
    st.caption(
        "History source: PostgreSQL"
        if database_url
        else "History source: SQLite fallback (local only)"
    )

try:
    records = load_stage_records(store_path, database_url=database_url or None)
except Exception as error:
    st.error(
        "Prediction history could not be loaded from PostgreSQL: "
        f"{type(error).__name__}"
    )
    records = []
fixtures = fixture_ids(records)
health = snapshot_health(snapshot_dir)
target = health.get("target") or {}

requested_fixture = st.query_params.get("fixture", "")
if isinstance(requested_fixture, list):
    requested_fixture = requested_fixture[0] if requested_fixture else ""
selected_fixture = resolve_fixture_selection(fixtures, requested_fixture)
if fixtures:
    selected_fixture = st.selectbox(
        "Fixture",
        fixtures,
        index=fixtures.index(selected_fixture),
        format_func=lambda value: _fixture_label(records, value, target),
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
        summary = readiness_summary(record)
        columns = st.columns(3)
        columns[0].metric("Kickoff", _days_until(record.get("kickoff_at_utc")))
        columns[1].metric("Stage", (record.get("stage") or "—").title())
        columns[2].metric("Readiness", summary.get("status") or "—")
        if target:
            st.write(f"**{target.get('home_team')} vs {target.get('away_team')}**")
            st.write(f"{target.get('competition_name')} · {target.get('kickoff_utc')}")
            st.write(f"Venue: {target.get('venue') or 'unknown'}")
        if summary.get("flags"):
            st.warning("Limited evidence: " + ", ".join(summary["flags"]))
        if summary.get("blockers"):
            st.error("Blocked: " + ", ".join(summary["blockers"]))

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
        st.caption(
            f"{record.get('model_version')} · {record.get('mapping_version')} · "
            f"{record.get('stage')} · {record.get('predicted_at_utc')}"
        )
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
        summary = readiness_summary(record)
        if summary.get("flags"):
            st.warning("Missing or limited evidence: " + ", ".join(summary["flags"]))

        if Path(dynamic_path).exists():
            try:
                dynamic = load_dynamic_state(dynamic_path)
            except DynamicStateError as error:
                st.warning(f"Dynamic state ignored: {error}")
            else:
                static_difference = record.get("component_difference")
                block = comparison_block(
                    dynamic,
                    home_team_id=str(target.get("home_team_id") or ""),
                    away_team_id=str(target.get("away_team_id") or ""),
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
                    "Mapping": item.get("mapping_version"),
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
                        "Home Δ": f"{change['home'] * 100:+.1f}",
                        "Draw Δ": f"{change['draw'] * 100:+.1f}",
                        "Away Δ": f"{change['away'] * 100:+.1f}",
                    }
                    for change in changes
                ]
            )

with performance_tab:
    st.subheader("Performance dashboard")
    mapping = mapping_summary(mapping_path)
    st.write(f"Mapping **{mapping.get('mapping_version')}** · {mapping.get('mapping_schema_version')}")
    validation = mapping.get("validation") or {}
    if validation:
        columns = st.columns(3)
        columns[0].metric("Accuracy", f"{validation.get('accuracy_pct', 0):.2f}%")
        columns[1].metric("Brier", f"{validation.get('multiclass_brier', 0):.4f}")
        columns[2].metric("Log loss", f"{validation.get('log_loss', 0):.4f}")
    if Path(dataset_path).exists():
        comparison = []
        for label, path in (
            ("Frozen", "data/probability-mapping-v1.json"),
            ("v2 component", "data/probability-mapping-v2.json"),
            ("v3 tactical", "data/probability-mapping-v2-tactical.json"),
        ):
            if Path(path).exists():
                summary = evaluation_summary(dataset_path, path)
                model = summary["model"]
                comparison.append(
                    {
                        "Mapping": label,
                        "Rows": summary["rows"],
                        "Accuracy": f"{model.get('accuracy_pct', 0):.2f}%",
                        "Brier": f"{model.get('multiclass_brier', 0):.4f}",
                        "Log loss": f"{model.get('log_loss', 0):.4f}",
                    }
                )
        if comparison:
            st.table(comparison)

with health_tab:
    st.subheader("Data health")
    if health:
        columns = st.columns(3)
        columns[0].metric("Events", health.get("events") or 0)
        columns[1].metric("Completed", health.get("completed") or 0)
        columns[2].metric("Stat rows", health.get("statistic_rows") or 0)
        st.write(
            f"Generated {health.get('generated_at_utc')} · "
            f"{health.get('summary_failures')} summary failures"
        )
        st.write(
            f"Results: {health.get('result_retrieval_basis')} · "
            f"Fixtures: {health.get('fixture_retrieval_basis')}"
        )
    else:
        st.warning("No snapshot report found at the configured directory.")
    st.write(f"Stored forecast stages: **{len(records)}**")
    st.write(f"Distinct fixtures: **{len(fixtures)}**")
    st.write(f"Mapping: **{mapping_summary(mapping_path).get('mapping_version')}**")
    if Path(dynamic_path).exists():
        try:
            dynamic = load_dynamic_state(dynamic_path)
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
        st.caption("No dynamic state snapshot found.")
