"""Offline tests for the pinned OpenFooty prediction response v3 contract."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from openfooty_v3_contract import (
    OpenFootyV3ContractError,
    validate_openfooty_v3_response,
)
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


class OpenFootyV3ContractTests(unittest.TestCase):
    def test_example_validates(self):
        payload = example()
        validated = validate_openfooty_v3_response(
            payload, expected_request_id=payload["request_correlation_id"]
        )
        self.assertEqual(validated["contract_version"], "openfooty-prediction-data-v3")
        self.assertEqual(validated["policy_version"], "pdf-minimum-v1")

    def test_wrong_request_id_is_rejected(self):
        payload = example()
        with self.assertRaises(OpenFootyV3ContractError):
            validate_openfooty_v3_response(payload, expected_request_id="request:other")

    def test_coverage_count_mismatch_is_rejected(self):
        payload = example()
        payload["team_profiles"]["home"]["evidence_coverage"]["recent_matches"]["count"] = 9
        with self.assertRaisesRegex(OpenFootyV3ContractError, "coverage count"):
            validate_openfooty_v3_response(
                payload, expected_request_id=payload["request_correlation_id"]
            )

    def test_rated_status_requires_numeric_strength(self):
        payload = example()
        match = next(
            item for item in payload["team_profiles"]["home"]["recent_matches"]
            if item["opponent_strength_status"] == "rated"
        )
        match["opponent_strength"] = None
        with self.assertRaisesRegex(OpenFootyV3ContractError, "rated opponent strength"):
            validate_openfooty_v3_response(
                payload, expected_request_id=payload["request_correlation_id"]
            )

    def test_null_strength_requires_reason(self):
        payload = example()
        match = next(
            item for item in payload["team_profiles"]["home"]["recent_matches"]
            if item["opponent_strength_status"] == "unrated"
        )
        match["opponent_strength_unavailable_reason"] = None
        with self.assertRaisesRegex(OpenFootyV3ContractError, "unavailable reason"):
            validate_openfooty_v3_response(
                payload, expected_request_id=payload["request_correlation_id"]
            )

    def test_unknown_availability_with_players_is_rejected(self):
        payload = example()
        payload["team_profiles"]["home"]["availability"]["players"] = [{"player_id": "p1"}]
        with self.assertRaisesRegex(OpenFootyV3ContractError, "unknown availability"):
            validate_openfooty_v3_response(
                payload, expected_request_id=payload["request_correlation_id"]
            )

    def test_unavailable_tactics_with_sub_scores_is_rejected(self):
        payload = example()
        payload["team_profiles"]["home"]["tactics"]["playing_style"] = 55.0
        with self.assertRaisesRegex(OpenFootyV3ContractError, "unavailable tactics"):
            validate_openfooty_v3_response(
                payload, expected_request_id=payload["request_correlation_id"]
            )

    def _rule_scored_tactics(self):
        return {
            "assessment_basis": "rule_scored",
            "matches_reviewed": 10,
            "playing_style": 65.0,
            "defensive_structure": 70.0,
            "attacking_approach": 75.0,
            "tactical_compatibility": 68.4,
            "rules_version": "tactical-rank-rules-v1",
            "cross_division": False,
        }

    def test_rule_scored_tactics_are_accepted(self):
        payload = example()
        payload["team_profiles"]["home"]["tactics"] = self._rule_scored_tactics()
        validated = validate_openfooty_v3_response(
            payload, expected_request_id=payload["request_correlation_id"]
        )
        self.assertEqual(
            validated["team_profiles"]["home"]["tactics"]["assessment_basis"],
            "rule_scored",
        )

    def test_rule_scored_tactics_require_a_rules_version(self):
        payload = example()
        tactics = self._rule_scored_tactics()
        tactics["rules_version"] = None
        payload["team_profiles"]["home"]["tactics"] = tactics
        with self.assertRaisesRegex(OpenFootyV3ContractError, "rules version"):
            validate_openfooty_v3_response(
                payload, expected_request_id=payload["request_correlation_id"]
            )

    def test_rule_scored_tactics_require_numeric_sub_scores(self):
        payload = example()
        tactics = self._rule_scored_tactics()
        tactics["tactical_compatibility"] = None
        payload["team_profiles"]["home"]["tactics"] = tactics
        with self.assertRaisesRegex(OpenFootyV3ContractError, "numeric tactical_compatibility"):
            validate_openfooty_v3_response(
                payload, expected_request_id=payload["request_correlation_id"]
            )

    def test_rule_scored_tactics_require_three_reviewed_matches(self):
        payload = example()
        tactics = self._rule_scored_tactics()
        tactics["matches_reviewed"] = 2
        payload["team_profiles"]["home"]["tactics"] = tactics
        with self.assertRaisesRegex(OpenFootyV3ContractError, "three reviewed matches"):
            validate_openfooty_v3_response(
                payload, expected_request_id=payload["request_correlation_id"]
            )

    def test_v2_payload_is_rejected(self):
        payload = v2_payload()
        with self.assertRaises(OpenFootyV3ContractError):
            validate_openfooty_v3_response(payload, expected_request_id=V2_REQUEST_ID)


if __name__ == "__main__":
    unittest.main()
