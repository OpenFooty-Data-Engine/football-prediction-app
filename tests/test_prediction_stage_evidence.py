"""Tests for the v3 -> stage-readiness evidence mapper."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from prediction_stage_evidence import build_stage_readiness_evidence
from prediction_stage_readiness import assess_stage_readiness

EXAMPLE = (
    Path(__file__).parents[1]
    / "contracts"
    / "examples"
    / "prediction-data-response.v3.example.json"
)
FIXTURE_ID = "20000000-0000-4000-8000-000000000001"


def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def _ready_team(
    profile,
    *,
    basis="measured",
    reviewed=5,
    availability="confirmed_available",
    starters=11,
):
    profile["evidence_coverage"]["rated_opponents"]["count"] = 10
    profile["tactics"] = {
        "assessment_basis": basis,
        "matches_reviewed": reviewed,
        "playing_style": 70.0,
        "defensive_structure": 70.0,
        "attacking_approach": 70.0,
        "tactical_compatibility": 70.0,
    }
    profile["availability"] = {
        "status": availability,
        "players": [{"starting": True}] * starters,
        "as_of_utc": "2026-11-30T17:00:00Z",
        "source_provenance": [],
    }


def evidence_for(payload, *, stage="early", mapping_fitted=True, predicted_at=None):
    return build_stage_readiness_evidence(
        payload,
        stage=stage,
        predicted_at_utc=predicted_at or "2026-11-23T12:00:00Z",
        mapping_fitted=mapping_fitted,
        selected_fixture_id=FIXTURE_ID,
    )


class PredictionStageEvidenceTests(unittest.TestCase):
    def test_example_maps_coverage_and_unknowns_without_inventing(self):
        evidence = evidence_for(example())
        self.assertTrue(evidence["fixture_ok"])
        self.assertEqual(evidence["kickoff"], "2026-11-30T19:00:00Z")
        self.assertEqual(evidence["lifecycle_status"], "scheduled")
        self.assertFalse(evidence["kickoff_may_move"])
        self.assertEqual(evidence["home"]["matches"], 10)
        self.assertEqual(evidence["home"]["venue"], 10)
        self.assertEqual(evidence["home"]["rated_opps"], 4)
        self.assertIsNone(evidence["home"]["tactics"])
        self.assertIsNone(evidence["home"]["availability"])
        self.assertFalse(evidence["home"]["xi"])

    def test_example_is_blocked_for_every_stage(self):
        for stage in ("early", "updated", "final"):
            result = assess_stage_readiness(evidence_for(example(), stage=stage), stage=stage)
            self.assertEqual(result["status"], "BLOCKED")
            self.assertIn("home:NO_TACTICS", result["blockers"])
            self.assertIn("home:rated_opps", result["blockers"])
        final = assess_stage_readiness(
            evidence_for(example(), stage="final", predicted_at="2026-11-30T18:00:00Z"),
            stage="final",
        )
        self.assertIn("NO_CONFIRMED_XI", final["blockers"])

    def test_full_evidence_with_measured_tactics_and_xi_is_full(self):
        payload = example()
        for side in ("home", "away"):
            _ready_team(payload["team_profiles"][side])
        result = assess_stage_readiness(
            evidence_for(payload, stage="final", predicted_at="2026-11-30T18:00:00Z"),
            stage="final",
        )
        self.assertEqual(result["status"], "FULL")
        self.assertEqual(result["blockers"], [])

    def test_provisional_tactics_and_unknown_availability_are_limited(self):
        payload = example()
        for side in ("home", "away"):
            _ready_team(
                payload["team_profiles"][side],
                basis="provisional",
                reviewed=3,
                availability="unknown",
                starters=0,
            )
        result = assess_stage_readiness(evidence_for(payload), stage="early")
        self.assertEqual(result["status"], "LIMITED")
        self.assertIn("home:tactics_provisional", result["flags"])
        self.assertIn("home:availability_unknown", result["flags"])

    def test_rule_scored_tactics_count_as_measured(self):
        payload = example()
        for side in ("home", "away"):
            _ready_team(
                payload["team_profiles"][side],
                basis="rule_scored",
                reviewed=10,
            )
        evidence = evidence_for(payload)
        self.assertEqual(evidence["home"]["tactics"], "rule_scored")
        result = assess_stage_readiness(evidence, stage="early")
        self.assertEqual(result["status"], "FULL")
        self.assertNotIn("home:tactics_provisional", result["flags"])

    def test_unfitted_mapping_is_scores_only(self):
        payload = example()
        for side in ("home", "away"):
            _ready_team(payload["team_profiles"][side])
        result = assess_stage_readiness(
            evidence_for(payload, mapping_fitted=False), stage="early"
        )
        self.assertEqual(result["status"], "SCORES_ONLY")

    def test_postponed_fixture_is_blocked(self):
        payload = example()
        payload["fixture"]["lifecycle"]["confirmed_status"] = "postponed"
        result = assess_stage_readiness(evidence_for(payload), stage="early")
        self.assertIn("FIXTURE_POSTPONED", result["blockers"])

    def test_identity_mismatch_is_not_fixture_ok(self):
        evidence = build_stage_readiness_evidence(
            example(),
            stage="early",
            predicted_at_utc="2026-11-23T12:00:00Z",
            selected_fixture_id="other-fixture",
        )
        self.assertFalse(evidence["fixture_ok"])
        self.assertIn("FIXTURE", assess_stage_readiness(evidence, stage="early")["blockers"])

    def test_unconfirmed_kickoff_is_unknown_and_may_move(self):
        payload = example()
        payload["fixture"]["kickoff"]["evidence_status"] = "kickoff_timezone_missing"
        payload["fixture"]["kickoff"]["kickoff_at_utc"] = None
        evidence = evidence_for(payload)
        self.assertIsNone(evidence["kickoff"])
        self.assertTrue(evidence["kickoff_may_move"])
        result = assess_stage_readiness(evidence, stage="early")
        self.assertIn("FIXTURE_KICKOFF_UNKNOWN", result["blockers"])
        self.assertIn("KICKOFF_MAY_MOVE", result["flags"])


if __name__ == "__main__":
    unittest.main()
