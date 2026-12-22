"""V1 conformance to the Combined §2.12 contract (M2).

Pins the frozen weights, the 60/40 recency split, the tactical caps, the
no-silent-zero rule, the refusal to renormalise, and the golden numbers for a
complete fixture.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from engine import (
    TACTICAL_WEIGHTS,
    WEIGHTS,
    _rating,
    _tactical_rating,
    _team_components,
    _weighted_recent,
    component_difference,
    predict_match,
)
from prediction_evidence_consumer import consume_prediction_evidence_package
from prediction_stage_store import (
    ImmutableStageConflict,
    save_prediction_stage,
)
from probability_mapping import build_probability_mapper, load_probability_mapping

ROOT = Path(__file__).parent.parent
SAMPLE = ROOT / "tests" / "data" / "sample_teams.json"
PACKAGE = Path(__file__).parent / "fixtures" / "prediction_evidence_package_v1.json"
MAPPING = ROOT / "data" / "probability-mapping-v1.json"


class V1SpecConformanceTests(unittest.TestCase):
    def test_weights_sum_to_one_and_match_the_specification(self):
        self.assertAlmostEqual(sum(WEIGHTS.values()), 1.0, places=9)
        self.assertEqual(
            WEIGHTS,
            {
                "recent_form": 0.20,
                "goals_scored": 0.10,
                "goals_conceded": 0.10,
                "home_away": 0.10,
                "strength_of_schedule": 0.15,
                "player_availability": 0.05,
                "tactical": 0.30,
            },
        )

    def test_tactical_caps_are_6_7_7_10(self):
        self.assertEqual(
            TACTICAL_WEIGHTS,
            {
                "playing_style": 0.06,
                "defensive_structure": 0.07,
                "attacking_approach": 0.07,
                "tactical_compatibility": 0.10,
            },
        )
        self.assertAlmostEqual(sum(TACTICAL_WEIGHTS.values()), 0.30, places=9)

    def test_recency_split_is_60_40(self):
        latest_five = _weighted_recent([1, 1, 1, 1, 1, 0, 0, 0, 0, 0])
        previous_five = _weighted_recent([0, 0, 0, 0, 0, 1, 1, 1, 1, 1])
        self.assertAlmostEqual(latest_five, 0.6, places=9)
        self.assertAlmostEqual(previous_five, 0.4, places=9)

    def test_missing_components_are_omitted_not_zeroed(self):
        team = {
            "name": "A",
            "matches": [{"goals_for": 1, "goals_against": 0}],
            "home_rating": 60.0,
            "player_availability": None,
        }
        components = _team_components(team, "home_rating")
        self.assertIn("home_away", components)
        self.assertNotIn("player_availability", components)
        self.assertNotIn("strength_of_schedule", components)

    def test_rating_refuses_an_incomplete_profile(self):
        with self.assertRaisesRegex(ValueError, "redistribut"):
            _rating({"recent_form": 60.0}, None)
        complete = {
            "recent_form": 60.0,
            "goals_scored": 60.0,
            "goals_conceded": 60.0,
            "home_away": 60.0,
            "strength_of_schedule": 60.0,
            "player_availability": 60.0,
        }
        self.assertAlmostEqual(_rating(complete, 60.0), 60.0, places=9)

    def test_partial_tactical_set_does_not_carry_the_full_weight(self):
        rating, known = _tactical_rating(
            {"playing_style": 60, "defensive_structure": 70, "attacking_approach": 80}, None
        )
        self.assertIsNone(rating)
        self.assertEqual(set(known), {"playing_style", "defensive_structure", "attacking_approach"})

    def test_difference_never_redistributes(self):
        home = {
            "name": "H", "matches": [{"goals_for": 2, "goals_against": 0}],
            "home_rating": 70.0, "player_availability": None,
            "playing_style": 60, "defensive_structure": 60,
            "attacking_approach": 60, "tactical_compatibility": 60,
        }
        away = {
            "name": "A", "matches": [{"goals_for": 1, "goals_against": 1}],
            "away_rating": 50.0, "player_availability": None,
            "playing_style": 50, "defensive_structure": 50,
            "attacking_approach": 50, "tactical_compatibility": 50,
        }
        difference = component_difference(home, away)
        self.assertFalse(difference["weights_redistributed"])
        self.assertIsNone(difference["terms"]["player_availability"])
        self.assertLess(difference["weight_total_used"], 1.0)

    def test_golden_complete_fixture_numbers_are_unchanged(self):
        teams = json.loads(SAMPLE.read_text(encoding="utf-8"))
        result = predict_match(dict(teams["Arsenal"]), dict(teams["Chelsea"]))
        self.assertEqual(result["home_rating"], 80.3)
        self.assertEqual(result["away_rating"], 67.3)
        self.assertEqual(result["home_expected_goals"], 1.71)
        self.assertEqual(result["away_expected_goals"], 0.93)
        self.assertEqual(result["probabilities"]["home_win"], 55.7)
        self.assertEqual(result["probabilities"]["draw"], 23.9)
        self.assertEqual(result["probabilities"]["away_win"], 20.4)

    def test_frozen_mapping_probabilities_sum_to_one(self):
        mapper = build_probability_mapper(load_probability_mapping(MAPPING))
        probabilities = mapper({"difference": 12.5})
        self.assertAlmostEqual(sum(probabilities.values()), 1.0, places=9)
        self.assertTrue(all(0.0 <= value <= 1.0 for value in probabilities.values()))

    def test_stage_records_are_immutable_and_versioned(self):
        package = json.loads(PACKAGE.read_text(encoding="utf-8"))
        response = package["response_v2"]
        response["prediction_action_ready"] = True
        response["model_readiness"] = {
            "status": "approved",
            "approved_evidence_ref": "test-only:approved-model-input-contract",
            "blockers": [],
        }
        body = {key: value for key, value in package.items() if key != "package_sha256"}
        package["package_sha256"] = hashlib.sha256(
            json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        mapping = load_probability_mapping(MAPPING)
        base = dict(
            stage="early",
            expected_fixture_id=package["fixture"]["fixture_id"],
            probability_mapping=mapping,
        )
        first = consume_prediction_evidence_package(
            package, predicted_at_utc="2026-11-30T12:00:00Z", **base
        )
        second = consume_prediction_evidence_package(
            package, predicted_at_utc="2026-11-29T12:00:00Z", **base
        )
        self.assertEqual(first["model_version"], "V1")
        self.assertTrue(first["mapping_version"].startswith("pm:v1:"))
        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "stages.sqlite3")
            save_prediction_stage(store, first)
            with self.assertRaises(ImmutableStageConflict):
                save_prediction_stage(store, second)


if __name__ == "__main__":
    unittest.main()
