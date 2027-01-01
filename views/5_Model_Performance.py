"""Model Performance: mapping provenance, fit-time validation and live metrics.

Two different kinds of number live here and the page never lets them look alike:

- the probability mapping's held-out validation, recorded when the mapping was
  fitted, and
- the retained evaluation ledger's measured performance on verified results,
  withheld entirely while the verified sample is below the descriptive minimum.
"""

from __future__ import annotations

import streamlit as st

from database_connection import environment_prediction_database_url
from navigation_registry import breadcrumb_trail
from prediction_lab_data import (
    DEFAULT_STAGE_STORE_PATH,
    ledger_notice,
    period_text,
    resolve_data_path,
)
from prediction_lab_view import fixed, metric
from prediction_ml_insights import build_ml_insights_report
from ui_shared import (
    display_frame,
    load_lab_snapshot,
    refresh_button,
    show_refresh_feedback,
)
from ui_theme import (
    breadcrumbs,
    definition_list,
    empty_state,
    hero,
    inject,
    note,
    render,
    section,
)

st.set_page_config(page_title="Model Performance — OpenFooty", layout="wide")
inject(st, active="performance", page_key="performance")

render(st, breadcrumbs(breadcrumb_trail("performance")))

render(
    st,
    hero(
        "Model performance",
        "How the probability mapping scored when it was fitted, and how the stored "
        "forecasts have scored on verified results. Every figure is shown with its "
        "sample size and period.",
        eyebrow="Predictions",
    ),
)

database_url = environment_prediction_database_url()
store_file = resolve_data_path(DEFAULT_STAGE_STORE_PATH)

show_refresh_feedback(st)
refresh_button(
    st,
    key="performance_refresh",
    rerun=True,
    help_text="Drop the cached reads and load the ledger again.",
)

with st.spinner("Reading the probability mapping and the evaluation ledger…"):
    snapshot = load_lab_snapshot(st, database_url=database_url, store_file=store_file)

mapping = snapshot.get("mapping") or {}
mapping_error = snapshot.get("mapping_error")
ledger_state = snapshot.get("ledger_state")
ledger = snapshot.get("ledger")
ledger_error = snapshot.get("ledger_error")

section(
    st,
    "Probability mapping",
    "The stored mapping that turns model output into probabilities.",
)
if mapping_error:
    st.error(f"Probability mapping could not be read: {mapping_error}")
    st.caption(
        "The underlying message is withheld because it can include file paths "
        "or database details."
    )
else:
    render(
        st,
        definition_list(
            [
                ("Mapping version", mapping.get("mapping_version")),
                ("Schema version", mapping.get("mapping_schema_version")),
                ("SHA-256", mapping.get("mapping_sha256")),
                ("File", mapping.get("mapping_path")),
                (
                    "Trained on",
                    f"{metric(mapping.get('train_rows'))} matches, "
                    f"{period_text(mapping.get('train_period'))}",
                ),
                (
                    "Validated on",
                    f"{metric(mapping.get('validation_rows'))} matches, "
                    f"{period_text(mapping.get('validation_period'))}",
                ),
            ]
        ),
    )
    validation = mapping.get("validation") or {}
    if validation:
        # The provenance is in the heading and the caption, not only in a footnote:
        # a reader who scans tiles on a page headed "Model performance" otherwise
        # takes these for this app's measured prediction performance.
        section(st, "Probability mapping validation (recorded at fit time)")
        columns = st.columns(3)
        columns[0].metric(
            "Validation accuracy", fixed(validation.get("accuracy_pct"), 2, "%")
        )
        columns[1].metric(
            "Validation Brier", fixed(validation.get("multiclass_brier"), 4)
        )
        columns[2].metric("Validation log loss", fixed(validation.get("log_loss"), 4))
        st.caption(
            "Held-out validation of the probability mapping: "
            f"{metric(mapping.get('validation_rows'))} matches, "
            f"{period_text(mapping.get('validation_period'))}. Trained on "
            f"{metric(mapping.get('train_rows'))} matches, "
            f"{period_text(mapping.get('train_period'))}. These are the "
            "mapping's recorded figures, not live prediction performance."
        )
    else:
        render(
            st,
            note(
                "The mapping carries no recorded validation block, so no fit-time "
                "figure can be shown.",
                "warn",
            ),
        )

section(
    st,
    "Measured forecast performance",
    "Scored on verified results in the retained ledger.",
)
ledger_message = ledger_notice(
    database_url,
    ledger_state,
    ledger_error,
    snapshot.get("ledger_error_state"),
)
if ledger_message:
    level, message = ledger_message
    if level == "error":
        st.error(message)
    elif level == "warning":
        st.warning(message)
    else:
        st.info(message)
    if (ledger_state or {}).get("state") == "absent":
        st.caption(
            "Provision it with: python scripts/apply_schema_migrations.py "
            '--database-url "$OPENFOOTY_PREDICTION_DATABASE_URL" --apply'
        )
    elif ledger_error:
        st.caption(
            "The underlying message is withheld because it can include "
            "connection strings or SQL text."
        )
elif not ledger:
    render(
        st,
        empty_state(
            "No evaluated ledger yet",
            "The ledger is reachable and holds nothing to evaluate, so there is no "
            "measured performance to report. This is not a score of zero.",
        ),
    )
else:
    sample = ledger.get("evaluation_sample_assessment") or {}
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
        model = ledger.get("model") or {}
        columns = st.columns(3)
        columns[0].metric("Accuracy", metric(model.get("accuracy_pct"), "%"))
        columns[1].metric("Brier", metric(model.get("multiclass_brier")))
        columns[2].metric("Log loss", metric(model.get("log_loss")))

    by_competition = ledger.get("model_metrics_by_competition") or {}
    if by_competition:
        section(
            st, "By competition", "Each row carries its own sample size and status."
        )
        st.dataframe(
            display_frame(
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
            ),
            width="stretch",
            hide_index=True,
        )

    attribution = ledger.get("error_attribution") or {}
    categories = attribution.get("categories") or []
    if categories:
        section(st, "Error attribution", "Why the incorrect forecasts were incorrect.")
        st.caption(
            f"{attribution.get('incorrect_forecasts', 0)} incorrect forecasts · "
            f"{attribution.get('sample_status', 'unknown')}"
        )
        st.dataframe(
            display_frame(
                [
                    {
                        "Category": item.get("category"),
                        "Count": item.get("count"),
                        "Evidence": "; ".join(item.get("reasons") or []),
                    }
                    for item in categories
                ]
            ),
            width="stretch",
            hide_index=True,
        )

    calibration = ledger.get("top_outcome_calibration") or {}
    bins = calibration.get("bins") or []
    if bins:
        section(
            st,
            "Top-outcome calibration",
            "Predicted probability against observed rate.",
        )
        st.dataframe(display_frame(bins), width="stretch", hide_index=True)

    markets = ledger.get("market_metrics") or {}
    if markets:
        section(st, "Market metrics", "One row per market the ledger evaluates.")
        st.dataframe(
            display_frame(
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
            ),
            width="stretch",
            hide_index=True,
        )

    audit = ledger.get("eligibility_audit") or {}
    if audit:
        section(st, "Eligibility audit", "How many rows were eligible, and why.")
        st.dataframe(
            display_frame(
                [{"Metric": key, "Count": value} for key, value in audit.items()]
            ),
            width="stretch",
            hide_index=True,
        )

records = snapshot.get("records") or []
if records:
    report = build_ml_insights_report(
        predictions=[
            {
                "fixture_id": record.get("fixture_id"),
                "model_version": record.get("model_version"),
                "kickoff_utc": record.get("kickoff_at_utc")
                or record.get("kickoff_utc"),
                "probabilities": record.get("probabilities")
                or record.get("prediction_probabilities"),
                "predicted_outcome": record.get("predicted_outcome"),
                "actual_outcome": record.get("actual_outcome"),
            }
            for record in records
        ],
        stages=records,
        assessments=[
            {
                "fixture_id": record.get("fixture_id"),
                "classification": record.get("readiness")
                or record.get("classification"),
                "missing_inputs": record.get("missing_inputs") or [],
            }
            for record in records
        ],
    )

    section(
        st,
        "Lifecycle & coverage",
        "Read-only, ad-hoc checks over the stored immutable stage records. These "
        "do not alter the ledger or any stage row.",
    )
    columns = st.columns(3)
    lifecycle = report["lifecycle"]
    columns[0].metric("Stage records audited", lifecycle["stages_audited"])
    columns[1].metric("Fixtures with stages", lifecycle["fixtures_with_stages"])
    columns[2].metric(
        "Fixtures missing a final stage", lifecycle["fixtures_missing_final_stage"]
    )
    lifecycle_findings = lifecycle["finding_counts"]
    if lifecycle_findings:
        st.warning(
            "Lifecycle invariants flagged (read-only, no action taken): "
            + ", ".join(
                f"{name} × {count}" for name, count in lifecycle_findings.items()
            )
        )
    else:
        st.success(
            "No lifecycle invariant violations found in the stored stage records."
        )

    version_counts = lifecycle["model_version_counts"]
    if version_counts:
        section(st, "Forecasts by model version", "Count of stored stages per version.")
        st.dataframe(
            display_frame(
                [
                    {"Model version": version, "Stages": count}
                    for version, count in version_counts.items()
                ]
            ),
            width="stretch",
            hide_index=True,
        )

    coverage = report["input_coverage"]
    if coverage["fixtures_assessed"]:
        section(st, "Input coverage", "Three-class readiness across assessed fixtures.")
        st.caption(
            f"Blocked fraction is {coverage['blocked_fraction']:.0%} against a "
            f"{coverage['max_blocked_fraction']:.0%} alert threshold."
        )
        if coverage["blocked_fraction_alerted"]:
            st.warning("Blocked fraction exceeds the pre-registered alert threshold.")
        if coverage["top_missing_inputs"]:
            st.dataframe(
                display_frame(
                    [
                        {"Missing input": name, "Fixtures": count}
                        for name, count in coverage["top_missing_inputs"].items()
                    ]
                ),
                width="stretch",
                hide_index=True,
            )

st.divider()
st.caption(
    "No figure on this page is estimated. A missing measurement is shown as a dash with "
    "its reason, never as zero."
)
