"""Gate behaviour for an Engine model-component evidence artefact.

The Engine owns component scoring. These tests pin both halves of that
contract: an approved, fixture-bound artefact clears the score block, and
everything short of that keeps the standard prediction disabled with a reason
the operator can act on. No test expects the app to derive a score.
"""
from __future__ import annotations

import copy
import unittest

from openfooty_prediction_gate import (
    COMPONENT_EVIDENCE_SCORE_BLOCKERS,
    assess_openfooty_prediction_action,
)
from tests.test_openfooty_v2_compatibility import FIXTURE_ID, REQUEST_ID, payload

LIMITS = {"fixture": 100, "availability": 100, "history": 100}

WEIGHTS = {
    "recent_form": 20,
    "goals_scored": 10,
    "goals_conceded": 10,
    "home_away": 10,
    "strength_of_schedule": 15,
    "player_availability": 5,
    "playing_style": 6,
    "defensive_structure": 7,
    "attacking_approach": 7,
    "tactical_compatibility": 10,
}


def approved_response():
    """A v2 response whose Engine-side model readiness and action are approved."""
    response = payload()
    response["fixture_readiness"] = {"selection_ready": True, "blockers": []}
    response["model_readiness"] = {
        "status": "approved",
        "approved_evidence_ref": "model-component-evidence-v1:fixture-1",
        "blockers": [],
    }
    response["prediction_action_ready"] = True
    return response


def component(weight, status="approved", **overrides):
    entry = {
        "weight_percent": weight,
        "status": status,
        "score": 0.5 if status == "approved" else None,
        "score_unit": "normalised_0_1" if status == "approved" else None,
        "algorithm_version": "openfooty-v1-frozen" if status == "approved" else None,
        "evidence_refs": ["evidence:match-history"] if status == "approved" else [],
        "blockers": [],
    }
    entry.update(overrides)
    return entry


def artefact(response, *, scoring_enabled=True, blockers=None):
    fixture = response["fixture"]
    identity = fixture["canonical_identity"]
    return {
        "contract_version": "openfooty-model-component-evidence-v1",
        "weight_config_id": "openfooty-original-model-weights-v1",
        "generated_at_utc": "2026-11-29T10:00:00Z",
        "scoring_enabled": scoring_enabled,
        "target_fixture": {
            "canonical_fixture_id": identity["fixture_id"],
            "canonical_home_team_id": identity["home_team_id"],
            "canonical_away_team_id": identity["away_team_id"],
            "competition_id": fixture["competition_id"],
            "season_id": fixture["season_id"],
            "kickoff_at_utc": fixture["kickoff"]["kickoff_at_utc"],
        },
        "components": {name: component(weight) for name, weight in WEIGHTS.items()},
        "blockers": [] if blockers is None else blockers,
    }


def data_result(response=None, evidence=None):
    response = approved_response() if response is None else response
    result = {
        "preflight_response": {
            "request_id": REQUEST_ID,
            "request_status": "BLOCKED_NOT_PREDICTION_READY",
            "data_returned": False,
            "prediction_ready": False,
            "provider_requests_attempted": 0,
        },
        "data_response": response,
        "workflow_run": {"conclusion": "success"},
    }
    if evidence is not None:
        result["model_component_evidence"] = evidence
    return result


def assess(result, selected=FIXTURE_ID):
    return assess_openfooty_prediction_action(
        fixture_provider="openfooty",
        selected_fixture_id=selected,
        data_result=result,
        freshness_limits_hours=LIMITS,
    )


class ApprovedArtefactEnablesTheActionTests(unittest.TestCase):
    def test_approved_artefact_clears_the_score_block(self):
        response = approved_response()
        assessed = assess(data_result(response, artefact(response)))
        self.assertEqual(assessed["blockers"], [])
        self.assertTrue(assessed["prediction_action_enabled"])
        self.assertEqual(assessed["status"], "eligible")
        self.assertEqual(assessed["model_component_evidence_status"], "approved")

    def test_gate_never_claims_to_have_run_the_model(self):
        response = approved_response()
        assessed = assess(data_result(response, artefact(response)))
        self.assertFalse(assessed["model_invoked"])
        self.assertFalse(assessed["ledger_write_performed"])
        self.assertFalse(assessed["missing_data_imputed"])
        self.assertFalse(assessed["weights_redistributed"])


class IncompleteEvidenceStaysBlockedTests(unittest.TestCase):
    def assert_blocked(self, assessed, reason):
        self.assertFalse(assessed["prediction_action_enabled"])
        self.assertEqual(assessed["status"], "blocked")
        self.assertIn(COMPONENT_EVIDENCE_SCORE_BLOCKERS["v2"], assessed["blockers"])
        self.assertIn(reason, assessed["blockers"])

    def test_missing_artefact_keeps_the_legacy_blocker(self):
        assessed = assess(data_result(approved_response()))
        self.assert_blocked(assessed, "openfooty_model_component_evidence_not_supplied")
        self.assertEqual(assessed["model_component_evidence_status"], "not_supplied")

    def test_unapproved_component_keeps_the_action_blocked(self):
        response = approved_response()
        evidence = artefact(response)
        evidence["components"]["recent_form"] = component(20, status="observations_only")
        assessed = assess(data_result(response, evidence))
        self.assert_blocked(assessed, "openfooty_model_component_evidence_invalid:OpenFootyModelComponentEvidenceError")

    def test_wrong_weight_keeps_the_action_blocked(self):
        response = approved_response()
        evidence = artefact(response)
        evidence["components"]["recent_form"] = component(25)
        assessed = assess(data_result(response, evidence))
        self.assert_blocked(assessed, "openfooty_model_component_evidence_invalid:OpenFootyModelComponentEvidenceError")

    def test_identity_mismatch_keeps_the_action_blocked(self):
        response = approved_response()
        evidence = artefact(response)
        evidence["target_fixture"]["canonical_home_team_id"] = "99999999-0000-4000-8000-000000000009"
        assessed = assess(data_result(response, evidence))
        self.assert_blocked(assessed, "openfooty_model_component_evidence_invalid:OpenFootyModelComponentEvidenceError")

    def test_scoring_disabled_keeps_the_action_blocked(self):
        response = approved_response()
        evidence = artefact(response, scoring_enabled=False)
        for name, weight in WEIGHTS.items():
            evidence["components"][name] = component(weight, status="observations_only")
        assessed = assess(data_result(response, evidence))
        self.assert_blocked(assessed, "openfooty_model_component_evidence_scoring_not_enabled")

    def test_artefact_blockers_keep_the_action_blocked(self):
        response = approved_response()
        evidence = artefact(response, scoring_enabled=False, blockers=["tactical_compatibility_not_validated"])
        for name, weight in WEIGHTS.items():
            evidence["components"][name] = component(weight, status="observations_only")
        assessed = assess(data_result(response, evidence))
        self.assert_blocked(assessed, "openfooty_model_component_evidence_scoring_not_enabled")

    def test_engine_model_readiness_still_blocks_an_approved_artefact(self):
        response = approved_response()
        response["model_readiness"] = {
            "status": "blocked",
            "approved_evidence_ref": None,
            "blockers": ["approved_model_component_evidence_missing"],
        }
        response["prediction_action_ready"] = False
        assessed = assess(data_result(response, artefact(response)))
        self.assertFalse(assessed["prediction_action_enabled"])
        self.assertIn("openfooty_v2_prediction_action_not_approved", assessed["blockers"])
        self.assertNotIn(COMPONENT_EVIDENCE_SCORE_BLOCKERS["v2"], assessed["blockers"])

    def test_identity_unavailable_keeps_the_action_blocked(self):
        response = approved_response()
        response["fixture"]["kickoff"] = {}
        evidence = artefact(approved_response())
        assessed = assess(data_result(response, evidence))
        self.assert_blocked(assessed, "openfooty_model_component_evidence_identity_unavailable")

    def test_a_supplied_score_vector_is_not_mutated(self):
        response = approved_response()
        evidence = artefact(response)
        original = copy.deepcopy(evidence)
        assess(data_result(response, evidence))
        self.assertEqual(evidence, original)


if __name__ == "__main__":
    unittest.main()
