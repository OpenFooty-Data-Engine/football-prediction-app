"""Tests for per-competition sample gates and error attribution."""
from __future__ import annotations

import unittest
import uuid

from prediction_evaluation import (
    OPENFOOTY_RESULT_VERIFICATION,
    build_prediction_record,
    evaluate_prediction_ledger,
)


def openfooty_row(index: int = 1, *, flags=None):
    fixture_id = str(uuid.UUID(int=index))
    home_id = str(uuid.UUID(int=1000 + index))
    away_id = str(uuid.UUID(int=2000 + index))
    row = build_prediction_record(
        competition="Premier League",
        country="England",
        season="2026/27",
        home_team="Arsenal",
        away_team="Chelsea",
        fixture_id=fixture_id,
        fixture_provider="openfooty",
        probabilities={"home_win": 60, "draw": 25, "away_win": 15},
        predicted_at="2026-11-01T10:00:00+00:00",
        kickoff_at="2026-11-01T12:00:00+00:00",
        league_id="eng-pl",
        season_id="eng-pl:2026-27",
        home_team_id=home_id,
        away_team_id=away_id,
    )
    row.update({
        "flags": list(flags or []),
        "actual_home_goals": "0",
        "actual_away_goals": "2",
        "actual_result_provider": "openfooty",
        "actual_result_fixture_id": fixture_id,
        "actual_result_verified_at": "2026-11-01T14:00:00+00:00",
        "actual_result_recorded_at": "2026-11-01T14:00:00+00:00",
        "actual_result_evidence_id": "evidence-1",
        "actual_result_competition_id": "eng-pl",
        "actual_result_season_id": "eng-pl:2026-27",
        "actual_result_home_team_id": home_id,
        "actual_result_away_team_id": away_id,
        "actual_result_verification": OPENFOOTY_RESULT_VERIFICATION,
    })
    return row


class CalibrationGateTests(unittest.TestCase):
    def test_small_competition_sample_has_no_metric_claim(self):
        report = evaluate_prediction_ledger([openfooty_row()])
        metrics = report["model_metrics_by_competition"]["Premier League"]
        self.assertEqual(metrics["matches"], 1)
        self.assertEqual(metrics["sample_status"], "insufficient_sample")
        self.assertIsNone(metrics["accuracy_pct"])
        self.assertIsNone(metrics["multiclass_brier"])
        self.assertIsNone(metrics["log_loss"])

    def test_thirty_verified_fixtures_are_labelled_eligible(self):
        rows = [openfooty_row(index) for index in range(1, 31)]
        report = evaluate_prediction_ledger(rows)
        metrics = report["model_metrics_by_competition"]["Premier League"]
        self.assertEqual(metrics["matches"], 30)
        self.assertEqual(metrics["sample_status"], "eligible")
        self.assertIsNotNone(metrics["accuracy_pct"])

    def test_error_attribution_cites_the_supporting_field(self):
        report = evaluate_prediction_ledger([openfooty_row(flags=["home:few_matches"])])
        attribution = report["error_attribution"]
        self.assertEqual(attribution["incorrect_forecasts"], 1)
        categories = {item["category"]: item for item in attribution["categories"]}
        self.assertIn("poor_recent_form_representation", categories)
        self.assertIn(
            "recent-match coverage was limited",
            " ".join(categories["poor_recent_form_representation"]["reasons"]),
        )


if __name__ == "__main__":
    unittest.main()
