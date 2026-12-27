"""Prediction History: every fixture with a stored stage, and its timeline.

The Lab answers "what does the model say about this match". This page answers
"what has been predicted at all, and did the stored chain survive" — a portfolio
view over the same immutable stage records.
"""
from __future__ import annotations

import streamlit as st

from navigation_registry import breadcrumb_trail

from database_connection import environment_prediction_database_url
from prediction_lab_data import (
    DEFAULT_STAGE_STORE_PATH,
    PredictionLabPathError,
    empty_history_notice,
    fixture_ids,
    ledger_notice,
    probability_change,
    resolve_data_path,
    stage_history,
    stage_summary,
)
from prediction_lab_view import fixture_label
from ui_predictions import change_rows, history_rows, probability_cell
from ui_shared import display_frame, load_lab_snapshot, refresh_button, show_refresh_feedback
from ui_theme import (
    breadcrumbs,
    definition_list,
    empty_state,
    hero,
    inject,
    note,
    render,
    section,
    status_pill,
    timeline_step,
)

st.set_page_config(page_title="Prediction History — OpenFooty", layout="wide")
inject(st, active="history", page_key="history")

render(st, breadcrumbs(breadcrumb_trail("history")))

render(
    st,
    hero(
        "Prediction history",
        "Every fixture with a stored forecast stage, newest activity first, with the "
        "integrity of each stage chain. Stages are immutable: a new stage is added, "
        "never edited.",
        eyebrow="Predictions",
    ),
)

database_url = environment_prediction_database_url()
try:
    store_file = resolve_data_path(DEFAULT_STAGE_STORE_PATH)
except PredictionLabPathError as error:
    st.error(str(error))
    st.stop()

show_refresh_feedback(st)
refresh_button(
    st,
    key="history_refresh",
    rerun=True,
    help_text="Drop the cached reads and load the store again.",
)

with st.spinner("Reading stored prediction stages…"):
    snapshot = load_lab_snapshot(st, database_url=database_url, store_file=store_file)

records = snapshot.get("records") or []
if snapshot.get("records_error"):
    st.error(
        f"Prediction history could not be loaded ({snapshot['records_error']}). The "
        "underlying message is withheld because it can include connection strings."
    )

if not database_url:
    st.warning(
        "No Prediction Lab database is configured, so this page can only report the "
        "local SQLite fallback, which is empty on a deployment. Set "
        "OPENFOOTY_PREDICTION_DATABASE_URL to the Prediction Lab store."
    )

summary = stage_summary(records, database_url=database_url or None)

if not records:
    level, message = empty_history_notice(database_url)
    if level == "error":
        st.error(message)
    elif level == "warning":
        st.warning(message)
    else:
        st.info(message)
    render(
        st,
        empty_state(
            "No stored stage to show",
            "Nothing has been predicted into this store yet, so there is no history. "
            "The catalogue still shows which fixtures carry the inputs a forecast needs.",
            action_href="/Upcoming_Fixtures",
            action_label="Browse upcoming fixtures",
        ),
    )
    st.stop()

chain_status = str(summary.get("chain_status") or "unknown")
render(
    st,
    definition_list(
        [
            ("Stored stages", summary.get("stage_count", 0)),
            ("Fixtures with a stage", summary.get("fixture_count", 0)),
            ("Latest stage (UTC)", summary.get("latest_stage_at_utc") or "—"),
            ("Stage chain", chain_status),
        ]
    ),
)
render(
    st,
    '<div class="of-fixture__meta">'
    + status_pill(
        "Chain intact" if chain_status == "ok" else f"Chain {chain_status}",
        "ok" if chain_status == "ok" else "err",
    )
    + "</div>",
)

section(st, "Fixtures with a stored stage", "Newest activity first.")
fixtures = summary.get("fixtures") or []
st.dataframe(
    display_frame(
        [
            {
                "Fixture": fixture_label(records, item["fixture_id"]),
                "Stages": ", ".join(item.get("stages") or []),
                "Latest": item.get("latest_stage"),
                "Predicted (UTC)": item.get("latest_predicted_at_utc"),
                "Chain": item.get("chain_status"),
                "Mapping": item.get("mapping_id"),
            }
            for item in sorted(
                fixtures,
                key=lambda item: str(item.get("latest_predicted_at_utc") or ""),
                reverse=True,
            )
        ]
    ),
    width="stretch",
    hide_index=True,
)

section(st, "One fixture's timeline", "Pick a fixture to see every stage it has.")
ids = fixture_ids(records)
selected = st.selectbox(
    "Fixture",
    ids,
    format_func=lambda value: fixture_label(records, value),
    key="history_fixture",
)
history = stage_history(records, selected)
ordered = sorted(
    history,
    key=lambda item: str(item.get("predicted_at_utc") or item.get("stage") or ""),
)
steps = []
for item in ordered:
    probabilities = item.get("probabilities") or {}
    triple = " · ".join(
        f"{label} {probability_cell(probabilities.get(key))}"
        for label, key in (("Home", "home"), ("Draw", "draw"), ("Away", "away"))
    )
    steps.append(
        timeline_step(
            str(item.get("stage") or "unknown").title(),
            f"{item.get('predicted_at_utc') or 'time unknown'} · {triple}",
        )
    )
if steps:
    render(st, '<div class="of-timeline">' + "".join(steps) + "</div>")
st.dataframe(display_frame(history_rows(ordered)), width="stretch", hide_index=True)
changes = probability_change(history)
if changes:
    st.caption("Movement between stages, in percentage points.")
    st.dataframe(display_frame(change_rows(changes)), width="stretch", hide_index=True)
else:
    render(
        st,
        note("A single stage has nothing to compare against, so no movement is shown.", "info"),
    )

section(st, "Evaluation ledger", "What happened, once a result is verified.")
ledger_message = ledger_notice(
    database_url,
    snapshot.get("ledger_state"),
    snapshot.get("ledger_error"),
    None,
)
if ledger_message:
    level, message = ledger_message
    if level == "error":
        st.error(message)
    elif level == "warning":
        st.warning(message)
    else:
        st.info(message)
    if (snapshot.get("ledger_state") or {}).get("state") == "absent":
        st.caption(
            "Provision it with: python scripts/apply_schema_migrations.py "
            '--database-url "$OPENFOOTY_PREDICTION_DATABASE_URL" --apply'
        )
elif snapshot.get("ledger"):
    sample = snapshot["ledger"].get("evaluation_sample_assessment") or {}
    st.metric("Verified unique fixtures", sample.get("verified_unique_fixtures", "—"))
    if sample.get("message"):
        st.caption(sample["message"])
    st.caption("Model Performance reports the measured figures for this ledger.")

st.divider()
st.caption(
    "Reads run in a read-only transaction. This page never writes a prediction, never "
    "edits a stage and never recomputes a stored forecast."
)
