"""Tests for the v3 branch of the OpenFooty standard-prediction gate."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from openfooty_prediction_gate import assess_openfooty_prediction_action
from tests.test_prediction_stage_evidence import _ready_team

EXAMPLE = (
    Path(__file__).parents[1]
    / "contracts"
    / "examples"
    / "prediction-data-response.v3.example.json"
)


def data_result():
    payload = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    return {
        "preflight_response": {
            "request_id": payload["request_correlation_id"],
            "request_status": "BLOCKED_NOT_PREDICTION_READY",
            "data_returned": False,
            "prediction_ready": False,
            "provider_requests_attempted": 0,
        },
        "data_response": payload,
        "workflow_run": {"conclusion": "success"},
    }


def fixture_id(result_data):
    return result_data["data_response"]["fixture"]["canonical_identity"]["fixture_id"]


def gate(result_data, *, stage="early", now_utc="2026-11-23T12:00:00Z", selected=None, mapping_fitted=False):
    return assess_openfooty_prediction_action(
        fixture_provider="openfooty",
        selected_fixture_id=selected if selected is not None else fixture_id(result_data),
        data_result=result_data,
        freshness_limits_hours={},
        now_utc=now_utc,
        stage=stage,
        mapping_fitted=mapping_fitted,
    )


class OpenFootyV3GateTests(unittest.TestCase):
    def test_v3_payload_reports_stage_readiness_and_keeps_execution_disabled(self):
        result = gate(data_result())
        self.assertEqual(result["response_contract_version"], "openfooty-prediction-data-v3")
        self.assertEqual(result["stage"], "early")
        self.assertFalse(result["prediction_action_enabled"])
        self.assertIn("openfooty_v3_probability_mapping_not_supplied", result["blockers"])
        self.assertEqual(result["stage_readiness"]["status"], "BLOCKED")
        self.assertIn("home:NO_TACTICS", result["stage_readiness"]["blockers"])

    def test_v3_identity_mismatch_blocks(self):
        result = gate(data_result(), selected="different-fixture")
        self.assertIn("openfooty_fixture_identity_mismatch", result["blockers"])

    def test_v3_final_stage_requires_confirmed_xi(self):
        result = gate(
            data_result(),
            stage="final",
            now_utc="2026-11-30T18:00:00Z",
        )
        self.assertEqual(result["stage"], "final")
        self.assertIn("NO_CONFIRMED_XI", result["stage_readiness"]["blockers"])

    def test_v3_invalid_payload_fails_closed(self):
        result_data = data_result()
        result_data["data_response"]["request_correlation_id"] = "other-request"
        result = gate(result_data)
        self.assertFalse(result["prediction_action_enabled"])
        self.assertTrue(
            any(
                blocker.startswith("openfooty_v3_contract_validation_failed")
                for blocker in result["blockers"]
            )
        )

    def test_fitted_mapping_removes_the_mapping_blocker(self):
        result_data = data_result()
        result = gate(result_data, mapping_fitted=True)
        self.assertNotIn(
            "openfooty_v3_probability_mapping_not_supplied", result["blockers"]
        )
        self.assertFalse(result["prediction_action_enabled"])
        self.assertIn("openfooty_v3_prediction_action_not_approved", result["blockers"])

    def test_ready_fixture_with_fitted_mapping_enables_the_action(self):
        result_data = data_result()
        payload = result_data["data_response"]
        payload["prediction_action_ready"] = True
        payload["model_readiness"] = {
            "status": "approved",
            "approved_evidence_ref": "evidence:test-approved-model",
            "blockers": [],
        }
        for side in ("home", "away"):
            profile = payload["team_profiles"][side]
            _ready_team(profile)
            for match in profile["recent_matches"]:
                match["opponent_strength"] = 50.0
                match["opponent_strength_status"] = "rated"
                match["opponent_strength_basis"] = "ppg38_x100"
                match["opponent_strength_unavailable_reason"] = None
            profile["evidence_coverage"]["rated_opponents"]["status"] = "full"
        result = gate(result_data, mapping_fitted=True)
        self.assertEqual(result["stage_readiness"]["status"], "FULL")
        self.assertEqual(result["blockers"], [])
        self.assertTrue(result["prediction_action_enabled"])
        self.assertTrue(result["mapping_fitted"])
        self.assertFalse(result["model_invoked"])
        self.assertFalse(result["ledger_write_performed"])


if __name__ == "__main__":
    unittest.main()
