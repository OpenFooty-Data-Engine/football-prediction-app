"""Stage timestamps must name the same instant however they are spelled."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from prediction_feature_provenance import feature_provenance_fields
from prediction_stage_store import (
    ImmutableStageConflict,
    PredictionStageStoreError,
    canonical_utc_timestamp,
    load_prediction_stages,
    save_prediction_stage,
    stage_record_digest,
    utc_moment,
    validate_stage_record,
    verify_stage_records,
)

KICKOFF_Z = "2026-12-05T20:00:00Z"
KICKOFF_OFFSET = "2026-12-05T20:00:00+00:00"


def stage_record(
    stage: str = "early",
    *,
    predicted: str = "2026-12-01T12:00:00Z",
    kickoff: str = KICKOFF_Z,
    fixture: str = "fx-1",
    **overrides,
) -> dict:
    record = {
        "fixture_id": fixture,
        "stage": stage,
        "predicted_at_utc": predicted,
        "model_version": "weighted-football-model-v1",
        "mapping_id": "pm:v1:test",
        "mapping_sha256": "a" * 64,
        "feature_schema_version": "openfooty-prediction-data-v2",
        "evidence_ids": ["source:fixture"],
        "status": "READY",
        "kickoff_at_utc": kickoff,
        "probabilities": {"home": 0.5, "draw": 0.3, "away": 0.2},
    }
    record.update(overrides)
    record.update(feature_provenance_fields(record))
    record["record_sha256"] = stage_record_digest(
        {key: value for key, value in record.items() if key != "record_sha256"}
    )
    return record


class CanonicalTimestampTests(unittest.TestCase):
    def test_offsets_collapse_to_one_utc_spelling(self):
        self.assertEqual(canonical_utc_timestamp(KICKOFF_OFFSET), KICKOFF_Z)
        self.assertEqual(canonical_utc_timestamp("2026-12-05T21:00:00+01:00"), KICKOFF_Z)

    def test_fractional_seconds_are_preserved_not_truncated(self):
        self.assertEqual(
            canonical_utc_timestamp("2026-12-05T20:00:00.500000+00:00"),
            "2026-12-05T20:00:00.500000Z",
        )

    def test_unparseable_values_pass_through_for_validation_to_reject(self):
        self.assertEqual(canonical_utc_timestamp("not a time"), "not a time")
        self.assertIsNone(canonical_utc_timestamp(None))

    def test_naive_and_blank_values_have_no_moment(self):
        self.assertIsNone(utc_moment("2026-12-05T20:00:00"))
        self.assertIsNone(utc_moment(""))
        self.assertIsNone(utc_moment(None))
        self.assertIsNotNone(utc_moment(KICKOFF_Z))


class ValidationTests(unittest.TestCase):
    def test_naive_prediction_time_is_rejected(self):
        with self.assertRaises(PredictionStageStoreError) as caught:
            validate_stage_record(stage_record(predicted="2026-12-01T12:00:00"))

        self.assertIn("predicted_at_utc", str(caught.exception))

    def test_naive_kickoff_is_rejected(self):
        with self.assertRaises(PredictionStageStoreError) as caught:
            validate_stage_record(stage_record(kickoff="2026-12-05T20:00:00"))

        self.assertIn("kickoff_at_utc", str(caught.exception))

    def test_offset_spellings_are_accepted(self):
        self.assertTrue(validate_stage_record(stage_record(kickoff=KICKOFF_OFFSET)))


class StoreComparisonTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "stages.sqlite"

    def tearDown(self):
        self.directory.cleanup()

    def test_equivalent_kickoff_spellings_are_not_a_reschedule(self):
        save_prediction_stage(self.path, stage_record("early", kickoff=KICKOFF_Z))

        saved = save_prediction_stage(
            self.path,
            stage_record("updated", predicted="2026-12-02T12:00:00Z", kickoff=KICKOFF_OFFSET),
        )

        self.assertEqual(saved["stage"], "updated")

    def test_z_and_offset_spellings_accept_a_later_stage(self):
        save_prediction_stage(self.path, stage_record("early", predicted="2026-12-01T12:00:00Z"))

        saved = save_prediction_stage(
            self.path,
            stage_record("updated", predicted="2026-12-01T12:30:00+00:00"),
        )

        self.assertEqual(saved["stage"], "updated")

    def test_a_non_utc_offset_cannot_smuggle_in_an_earlier_stage(self):
        # 13:00+01:00 is 12:00 UTC, i.e. *before* the saved 12:30Z stage, but it
        # sorts after it as text. The old string comparison accepted it.
        save_prediction_stage(self.path, stage_record("early", predicted="2026-12-01T12:30:00Z"))

        with self.assertRaises(ImmutableStageConflict):
            save_prediction_stage(
                self.path,
                stage_record("updated", predicted="2026-12-01T13:00:00+01:00"),
            )

    def test_a_non_utc_offset_later_stage_is_accepted(self):
        save_prediction_stage(self.path, stage_record("early", predicted="2026-12-01T13:00:00+01:00"))

        saved = save_prediction_stage(
            self.path,
            stage_record("updated", predicted="2026-12-01T12:30:00Z"),
        )

        self.assertEqual(saved["stage"], "updated")

    def test_a_genuinely_earlier_stage_is_still_rejected(self):
        save_prediction_stage(self.path, stage_record("updated", predicted="2026-12-01T12:30:00Z"))

        with self.assertRaises(ImmutableStageConflict):
            save_prediction_stage(
                self.path,
                stage_record("early", predicted="2026-12-01T12:00:00+00:00"),
            )

    def test_load_orders_by_instant_across_a_non_utc_offset(self):
        save_prediction_stage(self.path, stage_record("early", predicted="2026-12-01T13:00:00+01:00"))
        save_prediction_stage(self.path, stage_record("updated", predicted="2026-12-01T12:30:00Z"))

        stages = [record["stage"] for record in load_prediction_stages(self.path)]

        self.assertEqual(stages, ["early", "updated"])

    def test_load_returns_chronological_order_across_spellings(self):
        save_prediction_stage(self.path, stage_record("early", predicted="2026-12-01T12:00:00Z"))
        save_prediction_stage(
            self.path,
            stage_record("updated", predicted="2026-12-01T12:30:00+00:00"),
        )

        stages = [record["stage"] for record in load_prediction_stages(self.path)]

        self.assertEqual(stages, ["early", "updated"])


class VerifyTests(unittest.TestCase):
    def test_mixed_spellings_in_order_verify(self):
        result = verify_stage_records(
            [
                stage_record("early", predicted="2026-12-01T12:00:00Z"),
                stage_record("updated", predicted="2026-12-01T12:30:00+00:00", kickoff=KICKOFF_OFFSET),
            ],
            fixture_id="fx-1",
        )

        self.assertEqual(result["stages"], ["early", "updated"])

    def test_naive_timestamp_fails_verification(self):
        with self.assertRaises(PredictionStageStoreError):
            verify_stage_records(
                [stage_record("early", predicted="2026-12-01T12:00:00")],
                fixture_id="fx-1",
            )

    def test_out_of_order_records_still_fail(self):
        with self.assertRaises(PredictionStageStoreError):
            verify_stage_records(
                [
                    stage_record("updated", predicted="2026-12-01T12:30:00Z"),
                    stage_record("early", predicted="2026-12-01T12:00:00+00:00"),
                ],
                fixture_id="fx-1",
            )


if __name__ == "__main__":
    unittest.main()
