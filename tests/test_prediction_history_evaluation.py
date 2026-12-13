"""Tests for the historical prediction evaluation adapter."""
from pathlib import Path

from prediction_history_evaluation import build_ledger, evaluate_dataset
from probability_mapping import load_probability_mapping

MAPPING_PATH = Path(__file__).resolve().parents[1] / "data" / "probability-mapping-v1.json"
V2_MAPPING_PATH = Path(__file__).resolve().parents[1] / "data" / "probability-mapping-v2.json"


def _rows() -> list[dict[str, object]]:
    return [
        {
            "fixture_id": "1001",
            "competition_id": "eng-pl",
            "season_id": "eng-pl:2025-26",
            "home_team": "Arsenal",
            "away_team": "Chelsea",
            "kickoff_at": "2026-01-01T15:00:00Z",
            "predicted_at": "2026-01-01T14:00:00Z",
            "difference": 20.0,
            "home_score": 2,
            "away_score": 0,
            "result_retrieved_at": "2026-01-01T18:00:00Z",
        },
        {
            "fixture_id": "1002",
            "competition_id": "eng-pl",
            "season_id": "eng-pl:2025-26",
            "home_team": "Everton",
            "away_team": "Fulham",
            "kickoff_at": "2026-01-02T15:00:00Z",
            "predicted_at": "2026-01-02T14:00:00Z",
            "difference": -15.0,
            "home_score": 0,
            "away_score": 1,
            "result_retrieved_at": "2026-01-02T18:00:00Z",
        },
    ]


def _v2_rows() -> list[dict[str, object]]:
    return [
        dict(row, terms={
            "recent_form": 10.0,
            "goals_scored": 3.0,
            "goals_conceded": -2.0,
            "home_away": 4.0,
            "strength_of_schedule": 1.0,
            "tactical": 5.0,
            "player_availability": None,
        })
        for row in _rows()
    ]


def test_build_ledger_keeps_probabilities_and_verification() -> None:
    mapping = load_probability_mapping(MAPPING_PATH)
    ledger = build_ledger(_rows(), mapping)
    assert len(ledger) == 2
    for row in ledger:
        assert row["fixture_provider"] == "espn"
        assert row["actual_result_verification"] == (
            "exact_provider_fixture_team_competition_season_and_90_minute_score"
        )
        total = row["model_home_win"] + row["model_draw"] + row["model_away_win"]
        assert abs(total - 100.0) < 1e-6


def test_evaluate_dataset_scores_completed_rows() -> None:
    mapping = load_probability_mapping(MAPPING_PATH)
    evaluation = evaluate_dataset(_rows(), mapping)
    assert evaluation["eligibility_audit"]["valid_pre_kickoff_records"] == 2
    assert evaluation["model"]["matches"] == 2
    assert evaluation["model"]["multiclass_brier"] is not None
    assert evaluation["model"]["log_loss"] is not None


def test_v2_component_mapping_evaluates_the_dataset() -> None:
    mapping = load_probability_mapping(V2_MAPPING_PATH)
    ledger = build_ledger(_v2_rows(), mapping)
    assert len(ledger) == 2
    for row in ledger:
        total = row["model_home_win"] + row["model_draw"] + row["model_away_win"]
        assert abs(total - 100.0) < 1e-6
    evaluation = evaluate_dataset(_v2_rows(), mapping)
    assert evaluation["model"]["matches"] == 2
