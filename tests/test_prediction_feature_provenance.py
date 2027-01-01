"""Tests for canonical feature provenance on prediction stages."""
from __future__ import annotations

import unittest

from payload_hash import canonical_sha256
from prediction_feature_provenance import (
    FeatureProvenanceError,
    extract_feature_snapshot,
    feature_provenance_fields,
    feature_record_digest,
    validate_feature_provenance,
    verify_feature_record,
)
from prediction_stage_store import (
    PredictionStageStoreError,
    stage_record_digest,
    validate_stage_record,
)


def _record(**overrides):
    record = {
        "fixture_id": "fx-1",
        "stage": "final",
        "predicted_at_utc": "2026-12-01T00:00:00Z",
        "kickoff_at_utc": "2026-12-05T20:00:00Z",
        "model_version": "weighted-football-model-v1",
        "mapping_id": "pm:v1:test",
        "mapping_sha256": "a" * 64,
        "feature_schema_version": "openfooty-prediction-data-v2",
        "evidence_ids": ["source:fixture"],
        "status": "READY",
        "probabilities": {"home": 0.5, "draw": 0.3, "away": 0.2},
        "component_scores": {"home": 0.62, "away": 0.48},
        "component_difference": {"goals": 0.14},
        "sources": [{"type": "fixture"}],
    }
    record.update(overrides)
    record.update(feature_provenance_fields(record))
    record["record_sha256"] = stage_record_digest(record)
    return record


class FeatureRecordDigestTests(unittest.TestCase):
    def test_digest_is_deterministic_regardless_of_input_order(self):
        a = _record(component_scores={"home": 0.55, "away": 0.45})
        b = {
            key: value
            for key, value in a.items()
            if key not in ("record_sha256", "feature_record_sha256")
        }
        b["component_difference"] = a["component_difference"]
        b["component_scores"] = a["component_scores"]
        b["sources"] = a["sources"]
        self.assertEqual(feature_record_digest(a), feature_record_digest(b))
        self.assertEqual(feature_record_digest(a), a["feature_record_sha256"])

    def test_changing_a_feature_input_changes_the_digest(self):
        a = _record(component_scores={"home": 0.55, "away": 0.45})
        b = _record(component_scores={"home": 0.60, "away": 0.40})
        self.assertNotEqual(a["feature_record_sha256"], b["feature_record_sha256"])

    def test_digest_matches_the_canonical_encoder(self):
        snapshot = extract_feature_snapshot(_record())
        self.assertEqual(
            feature_record_digest(_record()),
            canonical_sha256(snapshot),
        )

    def test_snapshot_excludes_provenance_and_post_kickoff_metadata(self):
        record = _record(actual_outcome="home", result_source_url="https://example.com")
        snapshot = extract_feature_snapshot(record)
        for field in (
            "feature_record_generated_at_utc",
            "feature_record_sha256",
            "record_sha256",
            "predicted_at_utc",
            "kickoff_at_utc",
            "actual_outcome",
            "result_source_url",
            "evidence_ids",
        ):
            self.assertNotIn(field, snapshot)


class FeatureProvenanceValidationTests(unittest.TestCase):
    def test_valid_record_validates(self):
        self.assertEqual(len(validate_feature_provenance(_record())), 64)

    def test_missing_generation_timestamp_is_rejected(self):
        record = _record()
        record.pop("feature_record_generated_at_utc")
        with self.assertRaisesRegex(FeatureProvenanceError, "generated_at_utc"):
            validate_feature_provenance(record)

    def test_non_utc_generation_timestamp_is_rejected(self):
        record = _record()
        record["feature_record_generated_at_utc"] = "2026-12-01T00:00:00"
        with self.assertRaisesRegex(FeatureProvenanceError, "UTC offset"):
            validate_feature_provenance(record)

    def test_malformed_digest_is_rejected(self):
        record = _record()
        record["feature_record_sha256"] = "not-a-digest"
        with self.assertRaisesRegex(FeatureProvenanceError, "SHA-256"):
            validate_feature_provenance(record)

    def test_uppercase_digest_is_rejected(self):
        record = _record()
        record["feature_record_sha256"] = record["feature_record_sha256"].upper()
        with self.assertRaisesRegex(FeatureProvenanceError, "lowercase SHA-256"):
            validate_feature_provenance(record)

    def test_tampered_feature_snapshot_is_rejected(self):
        record = _record()
        record["component_scores"] = {"home": 0.99, "away": 0.01}  # not re-hashed
        with self.assertRaisesRegex(FeatureProvenanceError, "does not match"):
            validate_feature_provenance(record)

    def test_feature_record_generated_after_forecast_is_rejected(self):
        record = _record()
        record["feature_record_generated_at_utc"] = "2026-12-02T00:00:00Z"
        with self.assertRaisesRegex(FeatureProvenanceError, "after the forecast"):
            validate_feature_provenance(record)

    def test_feature_record_generated_at_kickoff_is_rejected(self):
        record = _record()
        record["feature_record_generated_at_utc"] = "2026-12-05T20:00:00Z"
        with self.assertRaisesRegex(FeatureProvenanceError, "after the forecast"):
            validate_feature_provenance(record)

    def test_verify_feature_record_is_reproducible(self):
        self.assertTrue(verify_feature_record(_record()))
        broken = _record()
        broken["component_difference"] = {"goals": 0.99}  # not re-hashed
        self.assertFalse(verify_feature_record(broken))


class StageStoreProvenanceIntegrationTests(unittest.TestCase):
    def test_store_accepts_a_full_record_with_provenance(self):
        self.assertEqual(
            len(validate_stage_record(_record())), 64
        )

    def test_store_rejects_a_record_without_provenance_fields(self):
        record = _record()
        record.pop("feature_record_sha256")
        record.pop("feature_record_generated_at_utc")
        record["record_sha256"] = stage_record_digest(record)
        with self.assertRaisesRegex(PredictionStageStoreError, "feature_record"):
            validate_stage_record(record)

    def test_store_rejects_a_tampered_snapshot(self):
        tampered = _record()
        tampered["component_difference"] = {"goals": 0.99}  # not re-hashed
        with self.assertRaisesRegex(PredictionStageStoreError, "does not match"):
            validate_stage_record(tampered)


if __name__ == "__main__":
    unittest.main()