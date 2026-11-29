"""Tests for v2 OpenFooty prediction action gating."""
from __future__ import annotations

import copy
import unittest

from openfooty_prediction_gate import assess_openfooty_prediction_action
from tests.test_openfooty_v2_compatibility import payload, REQUEST_ID, FIXTURE_ID

LIMITS = {"fixture": 100, "availability": 100, "history": 100}


def result():
    return {
        "preflight_response": {
            "request_id": REQUEST_ID,
            "request_status": "BLOCKED_NOT_PREDICTION_READY",
            "data_returned": False,
            "prediction_ready": False,
            "provider_requests_attempted": 0,
        },
        "data_response": payload(),
        "workflow_run": {"conclusion": "success"},
    }


class OpenFootyV2GateTests(unittest.TestCase):
    def assess(self, data=None, selected=FIXTURE_ID):
        return assess_openfooty_prediction_action(
            fixture_provider="openfooty", selected_fixture_id=selected,
            data_result=data if data is not None else result(),
            freshness_limits_hours=LIMITS,
        )

    def test_canonical_fixture_identity_matches_and_selection_can_be_ready(self):
        assessed = self.assess()
        self.assertTrue(assessed["fixture_selection_ready"])
        self.assertEqual(assessed["response_fixture_id"], FIXTURE_ID)
        self.assertFalse(assessed["prediction_action_enabled"])

    def test_prediction_remains_blocked_without_approved_model_evidence(self):
        assessed = self.assess()
        self.assertIn("openfooty_v2_model_component_scores_not_supplied", assessed["blockers"])
        self.assertFalse(assessed["model_invoked"])
        self.assertFalse(assessed["ledger_write_performed"])

    def test_selected_source_native_id_is_not_accepted_as_canonical_id(self):
        assessed = self.assess(selected="native-123")
        self.assertIn("openfooty_fixture_identity_mismatch", assessed["blockers"])
        self.assertFalse(assessed["fixture_selection_ready"])

    def test_v2_selection_blocker_prevents_selection_ready(self):
        data = result()
        data["data_response"]["fixture_readiness"] = {
            "selection_ready": False, "blockers": ["fixture_identity_unresolved"],
        }
        assessed = self.assess(data)
        self.assertFalse(assessed["fixture_selection_ready"])
        self.assertIn("fixture_identity_unresolved", assessed["blockers"])

    def test_diagnostic_conflicts_block_fixture_selection(self):
        data = result()
        data["data_response"]["diagnostics"]["conflicts"] = [
            {"field": "fixture.kickoff", "reason": "source disagreement"}
        ]
        assessed = self.assess(data)
        self.assertFalse(assessed["fixture_selection_ready"])
        self.assertIn("openfooty_v2_diagnostics_contain_conflicts", assessed["blockers"])

    def test_wrong_data_correlation_is_blocked(self):
        data = result()
        data["data_response"]["request_correlation_id"] = "different-request"
        assessed = self.assess(data)
        self.assertIn(
            "openfooty_v2_contract_validation_failed:OpenFootyV2ContractError",
            assessed["blockers"],
        )

    def test_missing_preflight_id_and_unsuccessful_workflow_are_blocked(self):
        data = result()
        data["preflight_response"]["request_id"] = ""
        data["workflow_run"]["conclusion"] = "failure"
        assessed = self.assess(data)
        self.assertIn("openfooty_preflight_request_id_missing", assessed["blockers"])
        self.assertIn("openfooty_workflow_run_not_confirmed_success", assessed["blockers"])

    def test_gate_does_not_mutate_v2_payload(self):
        data = result()
        before = copy.deepcopy(data)
        self.assess(data)
        self.assertEqual(data, before)


if __name__ == "__main__":
    unittest.main()
