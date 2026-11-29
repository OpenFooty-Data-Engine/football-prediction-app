"""Tests for the OpenFooty standard-prediction action gate."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from openfooty_prediction_gate import assess_openfooty_prediction_action

GOLDEN = (
    Path(__file__).parents[1]
    / "contracts"
    / "examples"
    / "prediction-data-response.v1.example.json"
)


def data_result():
    payload = json.loads(GOLDEN.read_text(encoding="utf-8"))
    return {
        "preflight_response": {
            "request_id": payload["request_id"],
            "request_status": "BLOCKED_NOT_PREDICTION_READY",
            "data_returned": False,
            "prediction_ready": False,
            "provider_requests_attempted": 0,
        },
        "data_response": payload,
        "workflow_run": {"conclusion": "success"},
    }


LIMITS = {"fixture": 10000, "availability": 10000, "history": 10000}


class OpenFootyPredictionGateTests(unittest.TestCase):
    def test_other_fixture_providers_are_not_affected(self):
        result = assess_openfooty_prediction_action(
            fixture_provider="sportmonks",
            selected_fixture_id="fixture-12345678",
            data_result=None,
            freshness_limits_hours={},
        )
        self.assertFalse(result["applicable"])
        self.assertEqual(result["status"], "not_applicable")

    def test_openfooty_provider_without_response_is_blocked(self):
        result = assess_openfooty_prediction_action(
            fixture_provider="openfooty",
            selected_fixture_id="fixture-12345678",
            data_result=None,
            freshness_limits_hours=LIMITS,
        )
        self.assertFalse(result["prediction_action_enabled"])
        self.assertIn("openfooty_data_response_missing", result["blockers"])

    def test_unexpected_preflight_activity_is_blocked(self):
        result_data = data_result()
        result_data["preflight_response"]["data_returned"] = True
        result_data["workflow_run"] = {"conclusion": "success"}
        fixture_id = result_data["data_response"]["fixture"]["fixture_id"]
        result = assess_openfooty_prediction_action(
            fixture_provider="openfooty",
            selected_fixture_id=fixture_id,
            data_result=result_data,
            freshness_limits_hours=LIMITS,
            now_utc="2026-11-29T23:59:00Z",
        )
        self.assertIn("openfooty_preflight_indicates_unexpected_activity", result["blockers"])
        self.assertFalse(result["prediction_action_enabled"])
    def test_fixture_identity_mismatch_blocks_before_prediction(self):
        result_data = data_result()
        response_fixture_id = result_data["data_response"]["fixture"]["fixture_id"]
        result = assess_openfooty_prediction_action(
            fixture_provider="openfooty",
            selected_fixture_id="different-fixture",
            data_result=result_data,
            freshness_limits_hours=LIMITS,
            now_utc="2026-11-29T23:59:00Z",
        )
        self.assertEqual(result["response_fixture_id"], response_fixture_id)
        self.assertIn("openfooty_fixture_identity_mismatch", result["blockers"])
        self.assertFalse(result["prediction_action_enabled"])
        self.assertFalse(result["model_invoked"])
        self.assertFalse(result["ledger_write_performed"])

    def test_matching_fixture_still_blocks_until_approved_scores_exist(self):
        result_data = data_result()
        fixture_id = result_data["data_response"]["fixture"]["fixture_id"]
        result = assess_openfooty_prediction_action(
            fixture_provider="openfooty",
            selected_fixture_id=fixture_id,
            data_result=result_data,
            freshness_limits_hours=LIMITS,
            now_utc="2026-11-29T23:59:00Z",
        )
        self.assertIn(
            "approved_model_component_scores_not_supplied_by_openfooty_v1",
            result["blockers"],
        )
        self.assertFalse(result["prediction_action_enabled"])
        self.assertFalse(result["missing_data_imputed"])
        self.assertFalse(result["weights_redistributed"])

    def test_wrong_request_correlation_is_blocked(self):
        result_data = data_result()
        result_data["preflight_response"]["request_id"] = "wrong-request-id-000"
        fixture_id = result_data["data_response"]["fixture"]["fixture_id"]
        result = assess_openfooty_prediction_action(
            fixture_provider="openfooty",
            selected_fixture_id=fixture_id,
            data_result=result_data,
            freshness_limits_hours=LIMITS,
            now_utc="2026-11-29T23:59:00Z",
        )
        self.assertIn("openfooty_readiness_validation_failed:OpenFootyContractError", result["blockers"])
        self.assertFalse(result["prediction_action_enabled"])

    def test_stale_or_unspecified_freshness_cannot_enable_prediction(self):
        result_data = data_result()
        fixture_id = result_data["data_response"]["fixture"]["fixture_id"]
        result = assess_openfooty_prediction_action(
            fixture_provider="openfooty",
            selected_fixture_id=fixture_id,
            data_result=result_data,
            freshness_limits_hours={},
            now_utc="2026-11-29T23:59:00Z",
        )
        self.assertFalse(result["prediction_action_enabled"])
        self.assertTrue(any("freshness_policy_not_supplied" in item for item in result["blockers"]))

    def test_gate_does_not_mutate_response(self):
        result_data = data_result()
        before = copy.deepcopy(result_data)
        fixture_id = result_data["data_response"]["fixture"]["fixture_id"]
        assess_openfooty_prediction_action(
            fixture_provider="openfooty",
            selected_fixture_id=fixture_id,
            data_result=result_data,
            freshness_limits_hours=LIMITS,
            now_utc="2026-11-29T23:59:00Z",
        )
        self.assertEqual(result_data, before)


if __name__ == "__main__":
    unittest.main()
