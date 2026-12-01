"""Offline tests for the read-only OpenFooty feature-evidence snapshot."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

import jsonschema

from openfooty_evidence_snapshot import (
    OpenFootyEvidenceSnapshotError,
    build_openfooty_evidence_snapshot,
)
from tests.test_openfooty_feature_bundle import bundle_for_response
from tests.test_openfooty_v2_compatibility import (
    FIXTURE_ID,
    REQUEST_ID,
    payload as v2_payload,
)

V1_GOLDEN = (
    Path(__file__).parents[1]
    / "contracts"
    / "examples"
    / "prediction-data-response.v1.example.json"
)
CAPTURED_AT = "2026-12-02T10:00:00Z"
SCHEMA_PATH = (
    Path(__file__).parents[1]
    / "contracts"
    / "openfooty-model-evidence-snapshot.v1.schema.json"
)


def v1_payload():
    return json.loads(V1_GOLDEN.read_text(encoding="utf-8"))


class OpenFootyEvidenceSnapshotTests(unittest.TestCase):
    def assert_snapshot_schema(self, snapshot):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.validate(instance=snapshot, schema=schema)

    def test_v1_snapshot_preserves_history_identity_and_blocks_scores(self):
        source = v1_payload()
        snapshot = build_openfooty_evidence_snapshot(
            source,
            expected_request_id=source["request_id"],
            selected_fixture_id=source["fixture"]["fixture_id"],
            captured_at_utc=CAPTURED_AT,
        )
        self.assert_snapshot_schema(snapshot)
        self.assertEqual(snapshot["schema_version"], "openfooty-model-evidence-snapshot-v1")
        self.assertEqual(snapshot["status"], "EVIDENCE_SNAPSHOT_CREATED")
        self.assertEqual(
            snapshot["prediction_feature_snapshot"]["teams"]["home"]["recent_matches"][0]["identity"]["status"],
            "identified",
        )
        self.assertIsNone(snapshot["component_scores"]["home"]["home_rating"])
        self.assertEqual(snapshot["prediction_feature_snapshot"]["calculated"], {})
        self.assertFalse(snapshot["prediction_execution_enabled"])
        self.assertFalse(snapshot["prediction_executed"])
        self.assertFalse(snapshot["ledger_write_performed"])
        self.assertFalse(snapshot["missing_data_imputed"])
        self.assertFalse(snapshot["weights_redistributed"])

    def test_v2_source_fixture_id_and_utc_kickoff_map_to_model_snapshot_aliases(self):
        source = v2_payload()
        snapshot = build_openfooty_evidence_snapshot(
            source,
            expected_request_id=REQUEST_ID,
            selected_fixture_id=FIXTURE_ID,
            captured_at_utc=CAPTURED_AT,
        )
        model_match = snapshot["model_profiles"]["home"]["matches"][0]
        self.assertEqual(model_match["fixture_id"], "history-1")
        self.assertEqual(model_match["kickoff_at"], "2026-11-10T15:00:00Z")
        identity = snapshot["prediction_feature_snapshot"]["teams"]["home"]["recent_matches"][0]["identity"]
        self.assertEqual(identity["fixture_id"], "history-1")
        self.assertEqual(identity["kickoff_at"], "2026-11-10T15:00:00Z")
        self.assertEqual(identity["status"], "identified")
        self.assert_snapshot_schema(snapshot)
        self.assertEqual(snapshot["contract_version"], "openfooty-prediction-data-v2")

    def test_embedded_statistics_availability_and_provenance_are_retained(self):
        source = v2_payload()
        source["team_profiles"]["home"]["recent_matches"][0]["statistics"] = {
            "shots": 12
        }
        snapshot = build_openfooty_evidence_snapshot(
            source,
            expected_request_id=REQUEST_ID,
            selected_fixture_id=FIXTURE_ID,
            captured_at_utc=CAPTURED_AT,
        )
        match = snapshot["model_profiles"]["home"]["matches"][0]
        self.assertEqual(match["statistics"], {"shots": 12})
        self.assertEqual(
            match["source_provenance"],
            source["team_profiles"]["home"]["recent_matches"][0]["source_provenance"],
        )
        self.assertIsNone(snapshot["model_profiles"]["home"]["availability_evidence"])
        self.assertEqual(
            snapshot["source_evidence"]["embedded_player_availability"]["home"]["status"],
            "NOT_SUPPLIED",
        )
        self.assertEqual(
            snapshot["source_evidence"]["embedded_history_statistics"]["status"],
            "SCHEMA_VALIDATED_WITH_RESPONSE",
        )

    def test_missing_optional_contracts_are_explicit_not_imputed(self):
        source = v2_payload()
        snapshot = build_openfooty_evidence_snapshot(
            source,
            expected_request_id=REQUEST_ID,
            selected_fixture_id=FIXTURE_ID,
            captured_at_utc=CAPTURED_AT,
        )
        contracts = snapshot["source_evidence"]["optional_contracts"]
        self.assertEqual(
            {key: value["status"] for key, value in contracts.items()},
            {
                "strength_of_schedule": "NOT_SUPPLIED",
                "standings_reconstruction": "NOT_SUPPLIED",
                "official_standings_comparison": "NOT_SUPPLIED",
                "table_ranking": "NOT_SUPPLIED",
            },
        )
        self.assertIn("strength_of_schedule_contract_not_supplied", snapshot["blockers"])
        self.assertIn("feature_bundle_not_supplied", snapshot["blockers"])
        self.assertFalse(snapshot["prediction_action_ready"])

    def test_invalid_optional_contract_is_recorded_and_keeps_snapshot_blocked(self):
        source = v2_payload()
        snapshot = build_openfooty_evidence_snapshot(
            source,
            expected_request_id=REQUEST_ID,
            selected_fixture_id=FIXTURE_ID,
            captured_at_utc=CAPTURED_AT,
            feature_contracts={"table_ranking": {}},
        )
        self.assertEqual(
            snapshot["source_evidence"]["optional_contracts"]["table_ranking"]["status"],
            "INVALID",
        )
        self.assertIn("table_ranking_contract_invalid", snapshot["blockers"])
        self.assertFalse(snapshot["prediction_action_ready"])

    def test_unknown_optional_contract_is_rejected(self):
        source = v2_payload()
        with self.assertRaises(OpenFootyEvidenceSnapshotError):
            build_openfooty_evidence_snapshot(
                source,
                expected_request_id=REQUEST_ID,
                selected_fixture_id=FIXTURE_ID,
                captured_at_utc=CAPTURED_AT,
                feature_contracts={"unversioned_stats": {}},
            )

    def test_fixture_mismatch_is_rejected(self):
        source = v2_payload()
        with self.assertRaisesRegex(OpenFootyEvidenceSnapshotError, "does not match"):
            build_openfooty_evidence_snapshot(
                source,
                expected_request_id=REQUEST_ID,
                selected_fixture_id="different-fixture",
                captured_at_utc=CAPTURED_AT,
            )

    def test_snapshot_hash_is_deterministic_for_same_input_and_capture_time(self):
        source = v2_payload()
        first = build_openfooty_evidence_snapshot(
            source,
            expected_request_id=REQUEST_ID,
            selected_fixture_id=FIXTURE_ID,
            captured_at_utc=CAPTURED_AT,
        )
        second = build_openfooty_evidence_snapshot(
            source,
            expected_request_id=REQUEST_ID,
            selected_fixture_id=FIXTURE_ID,
            captured_at_utc=CAPTURED_AT,
        )
        self.assertEqual(first["snapshot_sha256"], second["snapshot_sha256"])

    def test_snapshot_builder_does_not_mutate_source_payload(self):
        source = v2_payload()
        before = copy.deepcopy(source)
        build_openfooty_evidence_snapshot(
            source,
            expected_request_id=REQUEST_ID,
            selected_fixture_id=FIXTURE_ID,
            captured_at_utc=CAPTURED_AT,
        )
        self.assertEqual(source, before)


    def test_mismatched_feature_bundle_forces_fail_closed_snapshot(self):
        source = v2_payload()
        bundle = bundle_for_response(source)
        bundle["fixture_identity"]["fixture_id"] = "different-fixture"
        unsigned = {key: value for key, value in bundle.items() if key != "bundle_sha256"}
        import hashlib
        import json
        bundle["bundle_sha256"] = hashlib.sha256(
            json.dumps(
                unsigned, sort_keys=True, separators=(",", ":"),
                ensure_ascii=False, allow_nan=False,
            ).encode("utf-8")
        ).hexdigest()
        snapshot = build_openfooty_evidence_snapshot(
            source,
            expected_request_id=REQUEST_ID,
            selected_fixture_id=FIXTURE_ID,
            captured_at_utc=CAPTURED_AT,
            feature_bundle=bundle,
        )
        self.assertIn("feature_bundle_invalid_or_mismatched", snapshot["blockers"])
        self.assertFalse(snapshot["prediction_action_ready"])

    def test_non_available_response_produces_blocked_snapshot_without_profiles(self):
        source = v2_payload()
        source["response_status"] = "DATA_INCOMPLETE"
        source["fixture"] = None
        source["team_profiles"] = {"home": None, "away": None}
        source["fixture_readiness"] = {"selection_ready": False, "blockers": []}
        source["prediction_action_ready"] = False
        snapshot = build_openfooty_evidence_snapshot(
            source,
            expected_request_id=REQUEST_ID,
            selected_fixture_id=FIXTURE_ID,
            captured_at_utc=CAPTURED_AT,
        )
        self.assert_snapshot_schema(snapshot)
        self.assertEqual(snapshot["status"], "BLOCKED_RESPONSE")
        self.assertIsNone(snapshot["prediction_feature_snapshot"])
        self.assertIsNone(snapshot["model_profiles"]["home"])
        self.assertFalse(snapshot["prediction_execution_enabled"])


    def test_cross_source_registry_is_taken_from_validated_feature_bundle(self):
        source = v2_payload()
        bundle = bundle_for_response(source)
        snapshot = build_openfooty_evidence_snapshot(
            source,
            expected_request_id=REQUEST_ID,
            selected_fixture_id=FIXTURE_ID,
            captured_at_utc=CAPTURED_AT,
            feature_bundle=bundle,
        )
        self.assertEqual(
            snapshot["source_evidence"]["feature_bundle"]["cross_source_fixture_identity_registry"],
            bundle["cross_source_fixture_identity_registry"],
        )

    def test_external_cross_source_registry_cannot_override_bundle_registry(self):
        source = v2_payload()
        bundle = bundle_for_response(source)
        other_registry = {
            "registry_version": "openfooty-cross-source-fixture-identity-v1",
            "generated_at_utc": "2026-12-02T00:00:00Z",
            "links": [{"unapproved": "different"}],
        }
        with self.assertRaisesRegex(OpenFootyEvidenceSnapshotError, "does not match the validated bundle"):
            build_openfooty_evidence_snapshot(
                source,
                expected_request_id=REQUEST_ID,
                selected_fixture_id=FIXTURE_ID,
                captured_at_utc=CAPTURED_AT,
                feature_bundle=bundle,
                cross_source_identity_registry=other_registry,
            )


    def test_external_feature_contracts_cannot_override_validated_bundle_payloads(self):
        source = v2_payload()
        bundle = bundle_for_response(source)
        with self.assertRaisesRegex(OpenFootyEvidenceSnapshotError, "do not match the validated bundle"):
            build_openfooty_evidence_snapshot(
                source,
                expected_request_id=REQUEST_ID,
                selected_fixture_id=FIXTURE_ID,
                captured_at_utc=CAPTURED_AT,
                feature_bundle=bundle,
                feature_contracts={"table_ranking": {}},
            )


if __name__ == "__main__":
    unittest.main()
