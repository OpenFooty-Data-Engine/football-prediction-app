"""Tests for the app-to-engine V1 feed adapter."""
from __future__ import annotations

import unittest

from prediction_evidence_consumer import MODEL_VERSION as APP_MODEL_VERSION
from prediction_feed_adapter import (
    ENGINE_MODEL_VERSION,
    ENGINE_WEIGHT_CONFIG_ID,
    MALFORMED_PROBABILITIES,
    MISSING_PROVENANCE,
    REDUCED_BASIS_STAGE,
    SCORES_ONLY_STAGE,
    UNSET_MODEL_VERSION,
    FeedAdapterError,
    adapt_stage_to_evaluation_row,
    build_feed_input,
    latest_version_associations,
    map_baseline_result,
)
from prediction_result_association import ResultAssociation

KICKOFF = "2026-12-18T19:45:00Z"
PREDICTED = "2026-12-18T19:15:00Z"
FEATURE_AT = "2026-12-18T19:14:00Z"
START = "2026-12-13T19:00:00Z"
END = "2027-01-01T00:00:00Z"
AS_OF = "2026-12-19T00:00:00Z"
FEATURE_SHA = "a" * 64
RECORD_SHA = "b" * 64


def _stage(**extra):
    record = {
        "fixture_id": "fx-1",
        "stage": "updated",
        "competition_id": "comp-1",
        "season_id": "2026",
        "home_team_id": "home-1",
        "away_team_id": "away-1",
        "model_version": APP_MODEL_VERSION,
        "mapping_version": "probability-mapping-v1",
        "predicted_at_utc": PREDICTED,
        "kickoff_at_utc": KICKOFF,
        "status": "FULL",
        "probabilities": {"home": 0.5, "draw": 0.3, "away": 0.2},
        "feature_record_sha256": FEATURE_SHA,
        "feature_record_generated_at_utc": FEATURE_AT,
        "record_sha256": RECORD_SHA,
        "component_difference": {
            "missing_components": [],
            "weight_total_used": 1.0,
            "weights_redistributed": False,
            "availability_flags": [],
        },
        "weights_redistributed": False,
        "missing_data_imputed": False,
    }
    record.update(extra)
    return record


def _association():
    return ResultAssociation(
        fixture_id="fx-1",
        stage="updated",
        fixture_key="fx-1|2026-12-18T19:45:00+00:00",
        result_version=1,
        actual_outcome="home",
        home_goals=2,
        away_goals=1,
        result_source_id="src:fx-1",
        result_source_url="https://example.invalid/fx-1",
        result_record_hash="c" * 64,
        result_observed_at_utc=AS_OF,
    )


def _adapted(stage=None, association=None):
    return adapt_stage_to_evaluation_row(
        stage or _stage(),
        association or _association(),
        evaluation_start_utc=START,
        evaluation_end_utc=END,
        as_of_utc=AS_OF,
    )


class AdaptStageTests(unittest.TestCase):
    def test_maps_app_v1_to_frozen_engine_identifiers(self):
        row = _adapted()
        self.assertEqual(row["model_version"], ENGINE_MODEL_VERSION)
        self.assertEqual(row["weight_config_id"], ENGINE_WEIGHT_CONFIG_ID)
        self.assertEqual(row["feature_record_prediction_ready"], True)
        self.assertEqual(row["prediction_ready"], True)
        self.assertIn("openfooty-weighted-model-scoring-v1", ENGINE_MODEL_VERSION)
        self.assertIn("openfooty-original-model-weights-v1", ENGINE_WEIGHT_CONFIG_ID)
        self.assertEqual(row["probabilities"], {"home": 0.5, "draw": 0.3, "away": 0.2})
        self.assertEqual(row["actual_result"]["home_goals"], 2)
        self.assertEqual(row["actual_result"]["away_goals"], 1)
        self.assertEqual(row["actual_result"]["source_id"], "src:fx-1")
        self.assertEqual(len(row["feature_record_sha256"]), 64)

    def test_rejects_non_v1_model_version(self):
        with self.assertRaises(FeedAdapterError) as error:
            _adapted(_stage(model_version="V1-B"))
        self.assertIn(UNSET_MODEL_VERSION, error.exception.reasons)

    def test_rejects_reduced_basis_stage(self):
        stage = _stage()
        stage["component_difference"]["missing_components"] = ["player_availability"]
        with self.assertRaises(FeedAdapterError) as error:
            _adapted(stage)
        self.assertIn(REDUCED_BASIS_STAGE, error.exception.reasons)

    def test_rejects_weight_redistribution(self):
        stage = _stage(weights_redistributed=True)
        with self.assertRaises(FeedAdapterError) as error:
            _adapted(stage)
        self.assertIn(REDUCED_BASIS_STAGE, error.exception.reasons)

    def test_rejects_missing_provenance(self):
        with self.assertRaises(FeedAdapterError) as error:
            _adapted(_stage(feature_record_generated_at_utc=""))
        self.assertIn(MISSING_PROVENANCE, error.exception.reasons)

    def test_rejects_provenance_after_forecast(self):
        with self.assertRaises(FeedAdapterError) as error:
            _adapted(_stage(feature_record_generated_at_utc="2026-12-18T19:16:00Z"))
        self.assertIn("FEATURE_AFTER_FORECAST", error.exception.reasons)

    def test_rejects_malformed_or_missing_probabilities(self):
        with self.assertRaises(FeedAdapterError) as error:
            _adapted(_stage(probabilities=None))
        self.assertIn(MALFORMED_PROBABILITIES, error.exception.reasons)
        with self.assertRaises(FeedAdapterError) as error:
            _adapted(_stage(probabilities={"home": 0.9, "draw": 0.1, "away": 0.2}))
        self.assertIn(MALFORMED_PROBABILITIES, error.exception.reasons)

    def test_rejects_scores_only_stage(self):
        with self.assertRaises(FeedAdapterError) as error:
            _adapted(_stage(status="SCORES_ONLY"))
        self.assertIn(SCORES_ONLY_STAGE, error.exception.reasons)

    def test_rejects_forecast_after_kickoff(self):
        with self.assertRaises(FeedAdapterError) as error:
            _adapted(_stage(predicted_at_utc="2026-12-18T20:00:00Z"))
        self.assertIn("FORECAST_AT_OR_AFTER_KICKOFF", error.exception.reasons)

    def test_outer_window_kickoff_is_rejected(self):
        with self.assertRaises(FeedAdapterError) as error:
            _adapted(_stage(kickoff_at_utc="2027-03-01T20:00:00Z"))
        self.assertIn("NOT_WITHIN_WINDOW", error.exception.reasons)


class BuildFeedInputTests(unittest.TestCase):
    def test_picks_latest_version_per_fixture_stage(self):
        first = _association()
        second = ResultAssociation(
            fixture_id="fx-1", stage="updated", fixture_key="fx-1|key", result_version=2,
            actual_outcome="draw", home_goals=1, away_goals=1,
            result_source_id="src:fx-1", result_source_url="https://example.invalid/fx-1",
            result_record_hash="d" * 64, result_observed_at_utc=AS_OF,
        )
        associations = latest_version_associations([first, second])
        self.assertEqual([a.result_version for a in associations], [2])

    def test_build_feed_input_filters_reduced_basis_rows(self):
        stage = _stage()
        stage["component_difference"]["weight_total_used"] = 0.84
        feed = build_feed_input(
            [_association()],
            {("fx-1", "updated"): stage},
            evaluation_start_utc=START,
            evaluation_end_utc=END,
            as_of_utc=AS_OF,
        )
        self.assertEqual(len(feed["predictions"]), 0)
        self.assertIn(REDUCED_BASIS_STAGE, feed["exclusions"]["fx-1"])

    def test_build_feed_input_admits_conforming_row(self):
        feed = build_feed_input(
            [_association()],
            {("fx-1", "updated"): _stage()},
            evaluation_start_utc=START,
            evaluation_end_utc=END,
            as_of_utc=AS_OF,
        )
        self.assertEqual(len(feed["predictions"]), 1)
        self.assertEqual(feed["predictions"][0]["fixture_id"], "fx-1")


class BaselineMappingTests(unittest.TestCase):
    def test_map_baseline_requires_strictly_pre_start(self):
        result = {
            "fixture_id": "fx-0",
            "kickoff_utc": "2026-12-10T20:00:00Z",
            "home_goals": 1,
            "away_goals": 2,
            "result_observed_at_utc": "2026-12-10T22:00:00Z",
            "source_id": "src:fx-0",
            "source_url": "https://example.invalid/fx-0",
            "record_hash": "e" * 64,
        }
        row = map_baseline_result(result, evaluation_start_utc=START)
        self.assertEqual(row["fixture_id"], "fx-0")
        self.assertEqual(row["home_goals"], 1)

    def test_map_baseline_rejects_result_within_window(self):
        result = {
            "fixture_id": "fx-0",
            "kickoff_utc": "2026-12-20T20:00:00Z",
            "home_goals": 1,
            "away_goals": 2,
            "result_observed_at_utc": "2026-12-20T22:00:00Z",
            "source_id": "src:fx-0",
            "source_url": "https://example.invalid/fx-0",
            "record_hash": "e" * 64,
        }
        with self.assertRaises(FeedAdapterError) as error:
            map_baseline_result(result, evaluation_start_utc=START)
        self.assertIn("NOT_WITHIN_WINDOW", error.exception.reasons)


if __name__ == "__main__":
    unittest.main()