"""A saved stage must be a real, pre-kickoff forecast."""
from __future__ import annotations

import unittest

from prediction_feature_provenance import feature_provenance_fields
from prediction_stage_store import (
    PROBABILITY_SUM_TOLERANCE,
    PredictionStageStoreError,
    stage_record_digest,
    validate_forecast_moment,
    validate_probabilities,
)

KICKOFF = "2026-12-05T20:00:00Z"


def record(**overrides):
    body = {
        "fixture_id": "fx-1",
        "stage": "early",
        "predicted_at_utc": "2026-12-01T00:00:00Z",
        "kickoff_at_utc": KICKOFF,
        "model_version": "weighted-football-model-v1",
        "mapping_id": "pm:v1:test",
        "mapping_sha256": "a" * 64,
        "feature_schema_version": "openfooty-prediction-data-v2",
        "evidence_ids": ["source:fixture"],
        "status": "READY",
    }
    body.update(overrides)
    body.update(feature_provenance_fields(body))
    body["record_sha256"] = stage_record_digest(body)
    return body


class ProbabilityValidationTests(unittest.TestCase):
    def test_a_normalised_triple_is_accepted(self):
        self.assertEqual(
            validate_probabilities({"home": 0.5, "draw": 0.3, "away": 0.2}),
            {"home": 0.5, "draw": 0.3, "away": 0.2},
        )

    def test_the_win_draw_win_spelling_is_accepted(self):
        self.assertEqual(
            validate_probabilities({"home_win": 0.5, "draw": 0.25, "away_win": 0.25}),
            {"home_win": 0.5, "draw": 0.25, "away_win": 0.25},
        )

    def test_a_triple_that_does_not_sum_to_one_is_rejected(self):
        with self.assertRaises(PredictionStageStoreError):
            validate_probabilities({"home": 0.5, "draw": 0.3, "away": 0.3})

    def test_percentage_scaled_probabilities_are_rejected(self):
        # 60/25/15 belongs to the engine's score form, not to a probability field.
        with self.assertRaises(PredictionStageStoreError):
            validate_probabilities({"home_win": 60, "draw": 25, "away_win": 15})

    def test_out_of_range_and_non_numeric_values_are_rejected(self):
        for triple in (
            {"home": -0.1, "draw": 0.6, "away": 0.5},
            {"home": 1.2, "draw": -0.1, "away": -0.1},
            {"home": "0.5", "draw": 0.3, "away": 0.2},
            {"home": True, "draw": 0.0, "away": 0.0},
            {"home": float("nan"), "draw": 0.5, "away": 0.5},
        ):
            with self.assertRaises(PredictionStageStoreError, msg=str(triple)):
                validate_probabilities(triple)

    def test_a_missing_or_misnamed_key_is_rejected(self):
        for triple in ({"home": 0.5, "draw": 0.5}, {"home": 0.5, "draw": 0.25, "away_win": 0.25}, {}):
            with self.assertRaises(PredictionStageStoreError, msg=str(triple)):
                validate_probabilities(triple)
        with self.assertRaises(PredictionStageStoreError):
            validate_probabilities(["home", "draw", "away"])

    def test_the_tolerance_matches_the_precomputed_batch_gate(self):
        self.assertAlmostEqual(PROBABILITY_SUM_TOLERANCE, 0.006)
        near = {"home": 0.5005, "draw": 0.3, "away": 0.2}
        validate_probabilities(near)


class ForecastMomentTests(unittest.TestCase):
    def test_a_forecast_before_kickoff_is_accepted(self):
        validate_forecast_moment("2026-12-05T19:59:59Z", KICKOFF)

    def test_a_forecast_at_or_after_kickoff_is_rejected(self):
        for predicted in (KICKOFF, "2026-12-05T20:00:01Z", "2026-12-05T21:00:00+01:00"):
            with self.assertRaises(PredictionStageStoreError, msg=predicted):
                validate_forecast_moment(predicted, KICKOFF)

    def test_the_comparison_is_by_instant_not_by_text(self):
        # 19:00Z on the same wall clock is before 20:00Z even though "19" sorts
        # before "20" only by luck; the offset form must still be read as an instant.
        validate_forecast_moment("2026-12-05T20:30:00+01:00", KICKOFF)

    def test_unparseable_moments_are_left_to_the_field_validator(self):
        validate_forecast_moment("", KICKOFF)
        validate_forecast_moment(KICKOFF, "not-a-time")


class StageRecordGateTests(unittest.TestCase):
    def test_a_valid_record_passes(self):
        from prediction_stage_store import validate_stage_record

        self.assertEqual(len(validate_stage_record(record(probabilities={"home": 0.5, "draw": 0.3, "away": 0.2}))), 64)

    def test_a_post_kickoff_record_is_refused(self):
        from prediction_stage_store import validate_stage_record

        with self.assertRaises(PredictionStageStoreError):
            validate_stage_record(record(predicted_at_utc="2026-12-05T20:30:00Z"))

    def test_an_unnormalised_record_is_refused(self):
        from prediction_stage_store import validate_stage_record

        with self.assertRaises(PredictionStageStoreError):
            validate_stage_record(record(probabilities={"home": 0.5, "draw": 0.4, "away": 0.4}))

    def test_a_record_without_probabilities_still_passes(self):
        from prediction_stage_store import validate_stage_record

        validate_stage_record(record())


if __name__ == "__main__":
    unittest.main()
