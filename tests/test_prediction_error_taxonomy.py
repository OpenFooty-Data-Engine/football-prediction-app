"""Tests for the post-match prediction error taxonomy."""
from __future__ import annotations

import unittest

from prediction_error_taxonomy import (
    ERROR_CATEGORIES,
    classify_prediction_error,
    classify_stage_records,
)


def record(**overrides):
    base = {
        "fixture_id": "fixture-1",
        "probabilities": {"home": 0.6, "draw": 0.25, "away": 0.15},
        "flags": [],
        "blockers": [],
        "component_difference": {"difference": 0.0},
        "kickoff_at_utc": "2026-12-01T19:00:00Z",
    }
    base.update(overrides)
    return base


def classify(payload, *, home=0, away=2, post_match=None):
    return classify_prediction_error(
        payload,
        actual_home_goals=home,
        actual_away_goals=away,
        post_match=post_match,
    )


class PredictionErrorTaxonomyTests(unittest.TestCase):
    def test_nine_categories_are_declared(self):
        self.assertEqual(len(ERROR_CATEGORIES), 9)
        self.assertEqual(len(set(ERROR_CATEGORIES)), 9)

    def test_correct_forecast_has_no_error(self):
        result = classify(record(), home=2, away=0)
        self.assertTrue(result["correct"])
        self.assertEqual(result["status"], "correct")
        self.assertEqual(result["categories"], [])
        self.assertIsNone(result["primary"])

    def test_scores_only_record_has_no_probability(self):
        result = classify(record(probabilities=None))
        self.assertEqual(result["status"], "no_probability")
        self.assertIsNone(result["correct"])
        self.assertEqual(result["categories"], [])

    def test_data_quality_flag_is_the_primary_cause(self):
        result = classify(record(flags=["home:STALE_RESULTS", "home:tactics_provisional"]))
        self.assertFalse(result["correct"])
        self.assertEqual(result["primary"], "data_quality_failure")
        self.assertIn("data_quality_failure", result["categories"])
        self.assertIn("home:STALE_RESULTS", result["reasons"]["data_quality_failure"])

    def test_kickoff_may_move_is_a_schedule_error(self):
        result = classify(record(flags=["KICKOFF_MAY_MOVE"]))
        self.assertEqual(result["primary"], "fixture_or_schedule_error")

    def test_post_match_kickoff_change_is_a_schedule_error(self):
        result = classify(
            record(),
            post_match={"kickoff_at_utc": "2026-12-02T19:00:00Z"},
        )
        self.assertEqual(result["primary"], "fixture_or_schedule_error")

    def test_lineup_change_is_an_unexpected_selection(self):
        result = classify(record(), post_match={"lineup_changed": True})
        self.assertEqual(result["primary"], "unexpected_team_selection")

    def test_unknown_availability_is_a_player_availability_change(self):
        result = classify(record(flags=["away:availability_unknown"]))
        self.assertEqual(result["primary"], "player_availability_changes")

    def test_provisional_tactics_is_a_tactical_mismatch(self):
        result = classify(record(flags=["home:tactics_provisional"]))
        self.assertEqual(result["primary"], "tactical_mismatch")

    def test_limited_rated_opponents_is_an_opponent_strength_error(self):
        result = classify(record(flags=["home:few_rated_opps"]))
        self.assertEqual(result["primary"], "incorrect_opponent_strength_estimate")

    def test_limited_matches_is_a_recent_form_error(self):
        result = classify(record(flags=["home:few_matches"]))
        self.assertEqual(result["primary"], "poor_recent_form_representation")

    def test_reversed_difference_is_a_team_strength_error(self):
        result = classify(record(component_difference={"difference": 25.0}))
        self.assertEqual(result["primary"], "incorrect_team_strength_estimate")

    def test_no_signal_is_random_match_variation(self):
        result = classify(record())
        self.assertEqual(result["primary"], "random_match_variation")
        self.assertEqual(result["categories"], ["random_match_variation"])

    def test_random_variation_is_kept_as_a_residual_with_other_causes(self):
        result = classify(record(flags=["home:few_matches"]))
        self.assertEqual(
            result["categories"],
            ["poor_recent_form_representation", "random_match_variation"],
        )

    def test_classify_stage_records_skips_fixtures_without_results(self):
        classified = classify_stage_records(
            [record(), record(fixture_id="fixture-2")],
            {"fixture-1": {"home_goals": 0, "away_goals": 2}},
        )
        self.assertEqual(len(classified), 1)
        self.assertEqual(classified[0]["fixture_id"], "fixture-1")

    def test_invalid_goals_are_rejected(self):
        with self.assertRaises(ValueError):
            classify(record(), home=-1, away=0)
        with self.assertRaises(ValueError):
            classify(record(), home=True, away=0)

    def test_build_report_classifies_stored_stages(self):
        from scripts.classify_prediction_errors import build_report

        report = build_report(
            [record()],
            {"fixture-1": {"home_goals": 0, "away_goals": 2}},
        )
        self.assertEqual(report["taxonomy_version"], "prediction-error-taxonomy-v1")
        self.assertEqual(report["stages"], 1)
        self.assertEqual(len(report["classified"]), 1)
        self.assertEqual(report["classified"][0]["status"], "incorrect")


if __name__ == "__main__":
    unittest.main()
