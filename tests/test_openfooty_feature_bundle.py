from __future__ import annotations

import hashlib
import json
import unittest

from openfooty_feature_bundle import (
    OpenFootyFeatureBundleError,
    feature_contract_payloads,
    validate_openfooty_feature_bundle,
)
from tests.test_openfooty_v2_compatibility import REQUEST_ID, payload as v2_payload


def bundle_for_response(response):
    fixture = response.get("fixture")
    identity = None
    status = "BLOCKED_RESPONSE"
    if response.get("response_status") == "DATA_AVAILABLE" and isinstance(fixture, dict):
        canonical = fixture.get("canonical_identity") or {}
        kickoff = fixture.get("kickoff") or {}
        source = fixture.get("source_identity") or {}
        identity = {
            "fixture_id": canonical.get("fixture_id"),
            "competition_id": fixture.get("competition_id"),
            "season_id": fixture.get("season_id"),
            "home_team_id": canonical.get("home_team_id"),
            "away_team_id": canonical.get("away_team_id"),
            "kickoff_at_utc": kickoff.get("kickoff_at_utc"),
            "source_id": source.get("source_id"),
            "source_fixture_id": source.get("source_fixture_id"),
        }
        status = "BUNDLE_AVAILABLE"
    entry = {
        "status": "NOT_SUPPLIED",
        "binding_status": "NOT_CHECKED",
        "contract_version": None,
        "feature_eligible": False,
        "binding": None,
        "payload": None,
        "payload_sha256": None,
        "validation_errors": [],
    }
    bundle = {
        "schema_version": "openfooty-prediction-feature-bundle-v1",
        "request_correlation_id": response["request_correlation_id"],
        "generated_at_utc": response["generated_at_utc"],
        "response_status": response["response_status"],
        "bundle_status": status,
        "fixture_identity": identity,
        "cross_source_fixture_identity_registry": {
            "registry_version": "openfooty-cross-source-fixture-identity-v1",
            "generated_at_utc": "2026-12-02T00:00:00Z",
            "links": [],
        },
        "contracts": {
            name: dict(entry) for name in (
                "strength_of_schedule", "standings_reconstruction",
                "official_standings_comparison", "table_ranking",
            )
        },
    }
    digest = hashlib.sha256(json.dumps(
        bundle, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")).hexdigest()
    bundle["bundle_sha256"] = digest
    return bundle


def expected_identity(response):
    fixture = response["fixture"]
    canonical = fixture["canonical_identity"]
    kickoff = fixture["kickoff"]
    return {
        "fixture_id": canonical["fixture_id"],
        "competition_id": fixture["competition_id"],
        "season_id": fixture["season_id"],
        "home_team_id": canonical["home_team_id"],
        "away_team_id": canonical["away_team_id"],
        "kickoff_at_utc": kickoff["kickoff_at_utc"],
        "source_id": response["fixture"]["source_identity"]["source_id"],
        "source_fixture_id": response["fixture"]["source_identity"]["source_fixture_id"],
    }


class OpenFootyFeatureBundleTests(unittest.TestCase):
    def test_bundle_validator_accepts_exact_fixture_and_request_binding(self):
        response = v2_payload()
        bundle = bundle_for_response(response)
        validated = validate_openfooty_feature_bundle(
            bundle,
            expected_request_id=REQUEST_ID,
            expected_fixture_identity=expected_identity(response),
        )
        self.assertEqual(validated["bundle_sha256"], bundle["bundle_sha256"])
        self.assertEqual(
            set(feature_contract_payloads(validated)),
            set(bundle["contracts"]),
        )

    def test_bundle_validator_rejects_request_mismatch(self):
        response = v2_payload()
        with self.assertRaisesRegex(OpenFootyFeatureBundleError, "request ID"):
            validate_openfooty_feature_bundle(
                bundle_for_response(response),
                expected_request_id="different-request",
                expected_fixture_identity=expected_identity(response),
            )

    def test_bundle_validator_rejects_fixture_mismatch(self):
        response = v2_payload()
        wrong = dict(expected_identity(response))
        wrong["fixture_id"] = "different-fixture"
        with self.assertRaisesRegex(OpenFootyFeatureBundleError, "fixture identity mismatch"):
            validate_openfooty_feature_bundle(
                bundle_for_response(response),
                expected_request_id=REQUEST_ID,
                expected_fixture_identity=wrong,
            )

    def test_bundle_validator_rejects_tampered_content_hash(self):
        response = v2_payload()
        bundle = bundle_for_response(response)
        bundle["contracts"]["table_ranking"]["status"] = "INVALID"
        with self.assertRaisesRegex(OpenFootyFeatureBundleError, "SHA-256"):
            validate_openfooty_feature_bundle(
                bundle,
                expected_request_id=REQUEST_ID,
                expected_fixture_identity=expected_identity(response),
            )


    def test_bundle_validator_rejects_payload_hash_mismatch(self):
        response = v2_payload()
        bundle = bundle_for_response(response)
        entry = bundle["contracts"]["table_ranking"]
        entry["payload"] = {"contract_version": "openfooty-table-ranking-v1"}
        # Deliberately retain the null payload digest while recomputing the envelope hash.
        unsigned = {key: value for key, value in bundle.items() if key != "bundle_sha256"}
        bundle["bundle_sha256"] = hashlib.sha256(json.dumps(
            unsigned, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")).hexdigest()
        with self.assertRaisesRegex(OpenFootyFeatureBundleError, "payload SHA-256"):
            validate_openfooty_feature_bundle(
                bundle,
                expected_request_id=REQUEST_ID,
                expected_fixture_identity=expected_identity(response),
            )

    def test_bundle_validator_rejects_validated_entry_without_payload(self):
        response = v2_payload()
        bundle = bundle_for_response(response)
        entry = bundle["contracts"]["table_ranking"]
        entry.update(
            status="VALIDATED",
            binding_status="MATCHED",
            contract_version="openfooty-table-ranking-v1",
        )
        unsigned = {key: value for key, value in bundle.items() if key != "bundle_sha256"}
        bundle["bundle_sha256"] = hashlib.sha256(json.dumps(
            unsigned, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")).hexdigest()
        with self.assertRaisesRegex(OpenFootyFeatureBundleError, "VALIDATED without a bound payload"):
            validate_openfooty_feature_bundle(
                bundle,
                expected_request_id=REQUEST_ID,
                expected_fixture_identity=expected_identity(response),
            )

    def test_blocked_response_requires_bundle_without_fixture_identity(self):
        response = v2_payload()
        response["response_status"] = "DATA_INCOMPLETE"
        bundle = bundle_for_response(response)
        validated = validate_openfooty_feature_bundle(
            bundle,
            expected_request_id=REQUEST_ID,
            expected_fixture_identity=None,
        )
        self.assertEqual(validated["bundle_status"], "BLOCKED_RESPONSE")
        with self.assertRaisesRegex(OpenFootyFeatureBundleError, "Available v2 response"):
            validate_openfooty_feature_bundle(
                bundle,
                expected_request_id=REQUEST_ID,
                expected_fixture_identity=expected_identity(v2_payload()),
            )


    def test_bundle_validator_rejects_invalid_embedded_cross_source_registry(self):
        response = v2_payload()
        bundle = bundle_for_response(response)
        bundle["cross_source_fixture_identity_registry"]["registry_version"] = "wrong"
        unsigned = {key: value for key, value in bundle.items() if key != "bundle_sha256"}
        bundle["bundle_sha256"] = hashlib.sha256(json.dumps(
            unsigned, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")).hexdigest()
        with self.assertRaisesRegex(OpenFootyFeatureBundleError, "schema validation failed"):
            validate_openfooty_feature_bundle(
                bundle,
                expected_request_id=REQUEST_ID,
                expected_fixture_identity=expected_identity(response),
            )


if __name__ == "__main__":
    unittest.main()

