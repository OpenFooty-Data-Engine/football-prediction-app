import pytest

from prediction_ml_insights import (
    accuracy_over_chronology,
    build_ml_insights_report,
    calibration_reliability,
    input_coverage_summary,
    lifecycle_summary,
    model_version_summary,
)


def _prediction(
    index,
    actual="home",
    model_version="openfooty-weighted-model-scoring-v1",
    kickoff=None,
):
    probabilities = (
        {"home": 0.7, "draw": 0.2, "away": 0.1}
        if actual == "home"
        else (
            {"home": 0.2, "draw": 0.7, "away": 0.1}
            if actual == "draw"
            else {"home": 0.1, "draw": 0.2, "away": 0.7}
        )
    )
    return {
        "prediction_id": f"p-{index}",
        "fixture_id": f"fx-{index}",
        "model_version": model_version,
        "kickoff_utc": kickoff or f"2026-11-{10 + index:02d}T15:00:00Z",
        "probabilities": probabilities,
        "predicted_outcome": max(probabilities, key=probabilities.get),
        "actual_outcome": actual,
    }


def _stage(
    fixture_id="f1",
    stage="final",
    model_version="m1",
    predicted="2026-11-09T10:00:00Z",
    kickoff="2026-11-10T15:00:00Z",
    evidence_ids=False,
):
    return {
        "fixture_id": fixture_id,
        "stage": stage,
        "predicted_at_utc": predicted,
        "kickoff_at_utc": kickoff,
        "model_version": model_version,
        "evidence_ids": [] if evidence_ids else ["evidence-1"],
    }


def test_model_version_summary_per_version_metrics():
    rows = [_prediction(i) for i in range(20)] + [
        _prediction(30, actual="draw", model_version="openfooty-challenger-a-v1")
        for _ in range(5)
    ]
    summary = model_version_summary(rows)
    versions = {entry["model_version"] for entry in summary}
    assert "openfooty-weighted-model-scoring-v1" in versions
    assert "openfooty-challenger-a-v1" in versions
    entry = next(
        e
        for e in summary
        if e["model_version"] == "openfooty-weighted-model-scoring-v1"
    )
    assert entry["sample_size"] == 20
    assert 0.0 <= entry["accuracy"] <= 1.0
    assert entry["brier_score"] > 0


def test_accuracy_over_chronology_windows_respect_window_size():
    rows = [
        _prediction(i, kickoff=f"2026-11-{11 + i:02d}T15:00:00Z") for i in range(40)
    ]
    windows = accuracy_over_chronology(rows, window_size=10)
    assert windows
    assert all(w["window_size"] <= 10 for w in windows)
    assert windows[0]["window_end_kickoff_utc"] <= windows[-1]["window_end_kickoff_utc"]


def test_accuracy_over_chronology_rejects_bad_window():
    with pytest.raises(ValueError, match="window_size"):
        accuracy_over_chronology([], window_size=0)


def test_calibration_reliability_deciles_high_confidence_correct():
    rows = [_prediction(i, actual="home") for i in range(10)]
    reliability = calibration_reliability(rows, deciles=10)
    assert reliability["decile_count"] == 10
    top_bin = max(
        (b for b in reliability["bins"] if b["sample_size"] > 0),
        key=lambda b: b["mean_predicted_max_probability"],
    )
    assert top_bin["observed_win_rate"] == pytest.approx(1.0)


def test_calibration_reliability_validates_deciles():
    with pytest.raises(ValueError, match="deciles"):
        calibration_reliability([], deciles=1)


def test_lifecycle_summary_counts_violations():
    stages = [
        _stage("f1", "final"),
        _stage("f2", "early"),
        _stage("f3", "final", predicted="2026-11-10T16:00:00Z"),  # at/after kickoff
        _stage("f4", "final", evidence_ids=True),  # no evidence
    ]
    summary = lifecycle_summary(stages)
    assert summary["stages_audited"] == 4
    assert summary["fixtures_missing_final_stage"] == 1  # f2
    assert summary["finding_counts"]["forecast_at_or_after_kickoff"] == 1
    assert summary["finding_counts"]["final_stage_without_evidence_ids"] == 1


def test_input_coverage_summary_alerts_on_blocked_fraction():
    assessments = [
        {
            "fixture_id": f"f{i}",
            "classification": "BLOCKED" if i % 2 else "READY",
            "missing_inputs": ["away_statistics"] if i % 2 else [],
        }
        for i in range(10)
    ]
    summary = input_coverage_summary(assessments, max_blocked_fraction=0.1)
    assert summary["blocked_fraction_alerted"] is True
    assert "away_statistics" in summary["top_missing_inputs"]


def test_build_ml_insights_report_is_read_only():
    report = build_ml_insights_report(
        predictions=[_prediction(i) for i in range(12)],
        stages=[_stage("f1", "final")],
        assessments=[
            {"fixture_id": "f1", "classification": "READY", "missing_inputs": []}
        ],
    )
    assert report["schema_version"] == "openfooty-prediction-ml-insights-v1"
    assert report["prediction_surface"]["settled_prediction_count"] == 12
    assert report["boundaries"]["rows_written"] is False
    assert report["boundaries"]["model_weights_changed"] is False
