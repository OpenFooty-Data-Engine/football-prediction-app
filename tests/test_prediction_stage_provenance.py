"""Tests for required stage provenance and cross-mapping protection."""
from __future__ import annotations

import unittest

from prediction_feature_provenance import feature_provenance_fields
from prediction_stage_store import (
    PredictionStageStoreError,
    stage_record_digest,
    validate_stage_record,
    verify_stage_records,
)


def record(stage="early", mapping_id="pm:v1:test", **overrides):
    payload = {
        "fixture_id": "fixture-1",
        "stage": stage,
        "predicted_at_utc": "2026-12-01T00:00:00Z",
        "kickoff_at_utc": "2026-12-05T20:00:00Z",
        "model_version": "V1",
        "mapping_id": mapping_id,
        "mapping_sha256": "a" * 64,
        "feature_schema_version": "openfooty-prediction-data-v2",
        "evidence_ids": ["source:fixture"],
        "status": "LIMITED",
    }
    payload.update(overrides)
    payload.update(feature_provenance_fields(payload))
    payload["record_sha256"] = stage_record_digest(payload)
    return payload


class StageProvenanceTests(unittest.TestCase):
    def test_missing_mapping_id_is_rejected(self):
        payload = record()
        payload.pop("mapping_id")
        payload["record_sha256"] = stage_record_digest(payload)
        with self.assertRaisesRegex(PredictionStageStoreError, "mapping_id"):
            validate_stage_record(payload)

    def test_uppercase_mapping_sha256_is_rejected(self):
        payload = record(mapping_sha256="A" * 64)
        with self.assertRaisesRegex(PredictionStageStoreError, "lowercase"):
            validate_stage_record(payload)

    def test_missing_evidence_ids_is_rejected(self):
        payload = record(evidence_ids=[])
        with self.assertRaisesRegex(PredictionStageStoreError, "evidence_ids"):
            validate_stage_record(payload)

    def test_cross_mapping_chain_is_refused_unless_labelled(self):
        early = record("early", mapping_id="pm:v1:test")
        updated = record("updated", mapping_id="pm:v2:other", predicted_at_utc="2026-12-02T00:00:00Z")
        with self.assertRaisesRegex(PredictionStageStoreError, "cross-mapping"):
            verify_stage_records([early, updated], fixture_id="fixture-1")
        chain = verify_stage_records(
            [early, updated], fixture_id="fixture-1", allow_cross_mapping=True
        )
        self.assertTrue(chain["cross_mapping"])
        self.assertIsNone(chain["mapping_id"])

    def test_legacy_missing_mapping_id_is_not_cross_mapping(self):
        early = record("early")
        legacy = record(
            "updated",
            mapping_id=None,
            predicted_at_utc="2026-12-02T00:00:00Z",
        )
        chain = verify_stage_records([early, legacy], fixture_id="fixture-1")
        self.assertFalse(chain["cross_mapping"])
        self.assertIsNone(chain["mapping_id"])

    def test_same_mapping_chain_reports_mapping_id(self):
        early = record("early")
        updated = record("updated", predicted_at_utc="2026-12-02T00:00:00Z")
        chain = verify_stage_records([early, updated], fixture_id="fixture-1")
        self.assertEqual(chain["mapping_id"], "pm:v1:test")
        self.assertFalse(chain["cross_mapping"])


if __name__ == "__main__":
    unittest.main()
