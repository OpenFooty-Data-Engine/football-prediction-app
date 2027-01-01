"""Read-only ML-insight computations over the prediction surface.

Everything here is pure: it turns already-fetched prediction, stage and
readiness rows into monitoring surfaces (rolling accuracy, calibration
reliability, model-version summaries, lifecycle invariants and input
coverage) without touching a database and without importing Streamlit, so it
stays testable in any environment. The computation is expressly read-only:
the returned report always carries ``boundaries.rows_written = False``.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

ML_INSIGHTS_VERSION = "openfooty-prediction-ml-insights-v1"
OUTCOMES = ("home", "draw", "away")
MIN_GROUP_SAMPLE = 30


def _utc(value: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value)).astimezone(UTC)
    except (TypeError, ValueError):
        return None


def _brier(probabilities: Mapping[str, Any], actual: str) -> float:
    return sum(
        (float(probabilities[label]) - (1.0 if label == actual else 0.0)) ** 2
        for label in OUTCOMES
    )


def _log_loss(probabilities: Mapping[str, Any], actual: str) -> float:
    return -math.log(max(float(probabilities.get(actual, 0.0)), 1e-15))


def model_version_summary(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate settled predictions by model version."""
    by_version: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        version = str(row.get("model_version") or "unknown")
        if row.get("actual_outcome") in OUTCOMES and row.get("probabilities"):
            by_version[version].append(row)
    summary: list[dict[str, Any]] = []
    for version in sorted(by_version):
        entries = by_version[version]
        count = len(entries)
        correct = sum(e["predicted_outcome"] == e["actual_outcome"] for e in entries)
        summary.append(
            {
                "model_version": version,
                "sample_size": count,
                "insufficient_sample": count < MIN_GROUP_SAMPLE,
                "accuracy": correct / count,
                "brier_score": sum(
                    _brier(e["probabilities"], e["actual_outcome"]) for e in entries
                )
                / count,
                "log_loss": sum(
                    _log_loss(e["probabilities"], e["actual_outcome"]) for e in entries
                )
                / count,
            }
        )
    return summary


def accuracy_over_chronology(
    rows: Sequence[Mapping[str, Any]],
    *,
    window_size: int = 30,
) -> list[dict[str, Any]]:
    """Rolling accuracy across fixtures ordered by kickoff time."""
    if not isinstance(window_size, int) or window_size < 1:
        raise ValueError("window_size must be an integer >= 1")
    ordered = sorted(
        (
            row
            for row in rows
            if row.get("kickoff_utc") and row.get("actual_outcome") in OUTCOMES
        ),
        key=lambda row: str(row.get("kickoff_utc")),
    )
    if not ordered:
        return []
    windows: list[dict[str, Any]] = []
    for index in range(
        min(window_size, len(ordered)) - 1, len(ordered), max(1, window_size // 3)
    ):
        window = ordered[max(0, index - window_size + 1) : index + 1]
        correct = sum(w["predicted_outcome"] == w["actual_outcome"] for w in window)
        windows.append(
            {
                "window_end_kickoff_utc": window[-1]["kickoff_utc"],
                "window_size": len(window),
                "accuracy": correct / len(window),
                "sample_insufficient": len(window) < window_size,
            }
        )
    return windows


def calibration_reliability(
    rows: Sequence[Mapping[str, Any]],
    *,
    deciles: int = 10,
) -> dict[str, Any]:
    """Decile bins of predicted max probability vs observed win rate."""
    if not isinstance(deciles, int) or isinstance(deciles, bool) or deciles < 2:
        raise ValueError("deciles must be an integer >= 2")
    bins: list[list[Mapping[str, Any]]] = [[] for _ in range(deciles)]
    for row in rows:
        if row.get("actual_outcome") not in OUTCOMES or not row.get("probabilities"):
            continue
        max_probability = max(row["probabilities"].values())
        index = min(
            deciles - 1, max(0, math.floor(float(max_probability) * deciles))
        )
        bins[index].append(row)
    reliability: list[dict[str, Any]] = []
    for index, entries in enumerate(bins):
        if not entries:
            reliability.append(
                {
                    "bin_index": index,
                    "sample_size": 0,
                    "insufficient_sample": True,
                    "mean_predicted_max_probability": None,
                    "observed_win_rate": None,
                }
            )
            continue
        mean_predicted = sum(
            max(row["probabilities"].values()) for row in entries
        ) / len(entries)
        observed = sum(
            row["predicted_outcome"] == row["actual_outcome"] for row in entries
        ) / len(entries)
        reliability.append(
            {
                "bin_index": index,
                "sample_size": len(entries),
                "insufficient_sample": len(entries) < MIN_GROUP_SAMPLE,
                "mean_predicted_max_probability": mean_predicted,
                "observed_win_rate": observed,
                "absolute_calibration_error": abs(mean_predicted - observed),
            }
        )
    return {
        "method": "max_probability_deciles",
        "decile_count": deciles,
        "bins": reliability,
    }


def lifecycle_summary(stages: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate lifecycle invariants over stored prediction-stage records."""
    by_fixture: dict[str, set[str]] = defaultdict(set)
    findings: Counter[str] = Counter()
    model_counts: Counter[str] = Counter()
    for stage in stages:
        fixture_id = str(stage.get("fixture_id") or "")
        stage_name = str(stage.get("stage") or "")
        by_fixture[fixture_id].add(stage_name)
        model_counts[str(stage.get("model_version") or "unknown")] += 1
        predicted_at = _utc(stage.get("predicted_at_utc"))
        kickoff = _utc(stage.get("kickoff_at_utc"))
        if predicted_at is not None and kickoff is not None and predicted_at >= kickoff:
            findings["forecast_at_or_after_kickoff"] += 1
        if stage_name == "final" and not stage.get("evidence_ids"):
            findings["final_stage_without_evidence_ids"] += 1
    missing_final = sum(1 for present in by_fixture.values() if "final" not in present)
    return {
        "stages_audited": len(stages),
        "fixtures_with_stages": len(by_fixture),
        "fixtures_missing_final_stage": missing_final,
        "model_version_counts": dict(
            sorted(model_counts.items(), key=lambda item: item[0])
        ),
        "finding_counts": dict(sorted(findings.items(), key=lambda item: item[0])),
    }


def input_coverage_summary(
    assessments: Sequence[Mapping[str, Any]],
    *,
    max_blocked_fraction: float = 0.20,
) -> dict[str, Any]:
    """Three-class readiness coverage plus the most common missing inputs."""
    counts: Counter[str] = Counter()
    missing: Counter[str] = Counter()
    for row in assessments:
        classification = str(row.get("classification") or "UNKNOWN")
        counts[classification] += 1
        for item in row.get("missing_inputs") or []:
            missing[str(item)] += 1
    total = max(sum(counts.values()), 1)
    blocked_fraction = counts.get("BLOCKED", 0) / total
    return {
        "fixtures_assessed": sum(counts.values()),
        "classification_counts": dict(sorted(counts.items(), key=lambda item: item[0])),
        "blocked_fraction": blocked_fraction,
        "blocked_fraction_alerted": blocked_fraction > max_blocked_fraction,
        "max_blocked_fraction": max_blocked_fraction,
        "top_missing_inputs": dict(missing.most_common(5)),
    }


def build_ml_insights_report(
    *,
    predictions: Sequence[Mapping[str, Any]] = (),
    stages: Sequence[Mapping[str, Any]] = (),
    assessments: Sequence[Mapping[str, Any]] = (),
    confidence_deciles: int = 10,
) -> dict[str, Any]:
    """Combine all read-only surfaces into a single ML-insights report."""
    report = {
        "schema_version": ML_INSIGHTS_VERSION,
        "prediction_surface": {
            "settled_prediction_count": sum(
                1 for row in predictions if row.get("actual_outcome") in OUTCOMES
            ),
            "model_version_summaries": model_version_summary(predictions),
            "rolling_accuracy": accuracy_over_chronology(predictions),
            "calibration_reliability": calibration_reliability(
                predictions, deciles=confidence_deciles
            ),
        },
        "lifecycle": lifecycle_summary(stages),
        "input_coverage": input_coverage_summary(assessments),
        "boundaries": {
            "rows_written": False,
            "model_weights_changed": False,
            "calibration_parameters_changed": False,
        },
    }
    return report


def _record_prediction(record: Mapping[str, Any]) -> dict[str, Any]:
    """Defensively map one stored stage record to a prediction-surface row."""
    return {
        "fixture_id": record.get("fixture_id"),
        "model_version": record.get("model_version"),
        "kickoff_utc": record.get("kickoff_at_utc") or record.get("kickoff_utc"),
        "probabilities": record.get("probabilities")
        or record.get("prediction_probabilities")
        or {},
        "predicted_outcome": record.get("predicted_outcome"),
        "actual_outcome": record.get("actual_outcome"),
    }


def _record_assessment(record: Mapping[str, Any]) -> dict[str, Any]:
    """Defensively map one stored stage record to a readiness assessment."""
    return {
        "fixture_id": record.get("fixture_id"),
        "classification": record.get("readiness") or record.get("classification"),
        "missing_inputs": record.get("missing_inputs") or [],
    }


def build_model_performance_sections(
    records: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compute the read-only render plan for the Model Performance section.

    Returns every derived value the view needs (metrics, finding text, version
    rows, coverage numbers) so rendering can be tested without Streamlit. The
    plan is pure and defensive: it tolerates missing optional record fields and
    always carries ``boundaries.rows_written=False``. ``present`` is False for
    an empty record set, and no section is signalled as renderable then.
    """
    records = list(records or [])
    report = build_ml_insights_report(
        predictions=[_record_prediction(record) for record in records],
        stages=records,
        assessments=[_record_assessment(record) for record in records],
    )
    lifecycle = report["lifecycle"]
    coverage = report["input_coverage"]
    findings = lifecycle["finding_counts"]
    version_counts = lifecycle["model_version_counts"]
    return {
        "present": bool(records),
        "record_count": len(records),
        "boundaries": report["boundaries"],
        "lifecycle": {
            "stages_audited": lifecycle["stages_audited"],
            "fixtures_with_stages": lifecycle["fixtures_with_stages"],
            "fixtures_missing_final_stage": lifecycle["fixtures_missing_final_stage"],
            "has_findings": bool(findings),
            "finding_text": ", ".join(
                f"{name} × {count}" for name, count in findings.items()
            )
            or None,
            "finding_counts": findings,
            "model_version_counts": version_counts,
            "version_rows": [
                {"Model version": version, "Stages": count}
                for version, count in version_counts.items()
            ],
        },
        "input_coverage": {
            "show": bool(coverage["fixtures_assessed"]),
            "fixtures_assessed": coverage["fixtures_assessed"],
            "classification_counts": coverage["classification_counts"],
            "blocked_fraction": coverage["blocked_fraction"],
            "max_blocked_fraction": coverage["max_blocked_fraction"],
            "alerted": coverage["blocked_fraction_alerted"],
            "top_missing_inputs": coverage["top_missing_inputs"],
            "missing_input_rows": [
                {"Missing input": name, "Fixtures": count}
                for name, count in coverage["top_missing_inputs"].items()
            ],
        },
    }
