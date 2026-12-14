"""Offline tests for the OpenFooty v3 compatibility bridge."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from openfooty_feature_adapter import adapt_openfooty_response_to_model_profiles
from openfooty_v3_compatibility import adapt_openfooty_v3_response_to_model_profiles
from tests.test_openfooty_v2_compatibility import REQUEST_ID as V2_REQUEST_ID
from tests.test_openfooty_v2_compatibility import payload as v2_payload

EXAMPLE_PATH = (
    Path(__file__).parents[1]
    / "contracts"
    / "examples"
    / "prediction-data-response.v3.example.json"
)


def example() -> dict:
    return json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))


def adapt_v3() -> dict:
    payload = example()
    return adapt_openfooty_v3_response_to_model_profiles(
        payload, expected_request_id=payload["request_correlation_id"]
    )


class OpenFootyV3CompatibilityTests(unittest.TestCase):
    def test_coverage_is_passed_through_without_recalculation(self):
        payload = example()
        mapped = adapt_v3()
        for side in ("home", "away"):
            self.assertEqual(
                mapped["profiles"][side]["evidence_coverage"],
                payload["team_profiles"][side]["evidence_coverage"],
            )

    def test_unknown_availability_is_never_treated_as_available(self):
        mapped = adapt_v3()
        for side in ("home", "away"):
            availability = mapped["profiles"][side]["availability_evidence"]
            self.assertEqual(availability["status"], "unknown")
            self.assertEqual(availability["players"], [])

    def test_opponent_strength_is_preserved_on_matches(self):
        mapped = adapt_v3()
        matches = mapped["profiles"]["home"]["matches"]
        self.assertTrue(matches)
        for match in matches:
            self.assertIn("opponent_strength", match)
            self.assertIn("opponent_strength_status", match)
            self.assertIn("opponent_strength_basis", match)
            self.assertIn("opponent_strength_unavailable_reason", match)

    def test_tactics_block_is_preserved(self):
        mapped = adapt_v3()
        self.assertEqual(mapped["profiles"]["home"]["tactics"]["assessment_basis"], "unavailable")

    def test_v3_payload_routes_to_v3_adapter(self):
        mapped = adapt_openfooty_response_to_model_profiles(
            example(),
            expected_request_id=example()["request_correlation_id"],
        )
        self.assertEqual(mapped["adapter_version"], "openfooty-model-evidence-adapter-v3")

    def test_v2_payload_still_routes_to_v2_adapter(self):
        mapped = adapt_openfooty_response_to_model_profiles(
            v2_payload(), expected_request_id=V2_REQUEST_ID
        )
        self.assertEqual(mapped["adapter_version"], "openfooty-model-evidence-adapter-v2")

    def test_all_execution_flags_remain_false(self):
        mapped = adapt_v3()
        self.assertFalse(mapped["prediction_execution_enabled"])
        self.assertFalse(mapped["prediction_executed"])
        self.assertFalse(mapped["ledger_write_performed"])
        self.assertFalse(mapped["missing_data_imputed"])
        self.assertFalse(mapped["weights_redistributed"])


if __name__ == "__main__":
    unittest.main()
