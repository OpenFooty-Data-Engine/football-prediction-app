from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from prediction_stage_readiness import assess_stage_readiness, readiness


KICKOFF = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)


def team(
    *,
    matches=10,
    venue=5,
    rated_opps=10,
    tactics="measured",
    reviewed=5,
    availability={"status": "known"},
    xi=True,
    missing_results=False,
):
    return {
        "matches": matches,
        "venue": venue,
        "rated_opps": rated_opps,
        "tactics": tactics,
        "tactics_matches_reviewed": reviewed,
        "availability": availability,
        "xi": xi,
        "missing_results": missing_results,
    }


def evidence(**overrides):
    base = {
        "fixture_ok": True,
        "kickoff": KICKOFF.isoformat(),
        "predicted_at": (KICKOFF - timedelta(days=7)).isoformat(),
        "kickoff_may_move": False,
        "lifecycle_status": "scheduled",
        "mapping_fitted": True,
        "home": team(),
        "away": team(),
    }
    base.update(overrides)
    return base


class StageReadinessTests(unittest.TestCase):
    def test_full_evidence_at_t7_is_full(self):
        result = readiness(evidence(), stage="early")
        self.assertEqual(result["status"], "FULL")
        self.assertEqual(result["blockers"], [])
        self.assertEqual(result["flags"], [])
        self.assertEqual(result["evidence_level"], "full")

    def test_t7_with_unknown_availability_is_limited_not_blocked(self):
        result = readiness(
            evidence(home=team(availability=None), away=team(availability=None)),
            stage="early",
        )
        self.assertEqual(result["status"], "LIMITED")
        self.assertIn("home:availability_unknown", result["flags"])
        self.assertIn("away:availability_unknown", result["flags"])
        self.assertEqual(result["blockers"], [])

    def test_t7_with_provisional_tactics_is_limited(self):
        result = readiness(
            evidence(home=team(tactics="provisional", reviewed=3)),
            stage="early",
        )
        self.assertEqual(result["status"], "LIMITED")
        self.assertIn("home:tactics_provisional", result["flags"])

    def test_provisional_tactics_below_three_reviewed_matches_blocks(self):
        result = readiness(
            evidence(home=team(tactics="provisional", reviewed=2)),
            stage="early",
        )
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("home:tactics_insufficient_review", result["blockers"])

    def test_six_match_history_is_limited_and_ten_is_full(self):
        six = readiness(evidence(home=team(matches=6)), stage="early")
        self.assertEqual(six["status"], "LIMITED")
        self.assertIn("home:few_matches", six["flags"])

        ten = readiness(evidence(home=team(matches=10)), stage="early")
        self.assertEqual(ten["status"], "FULL")

    def test_fewer_than_six_matches_blocks(self):
        result = readiness(evidence(away=team(matches=5)), stage="early")
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("away:matches", result["blockers"])

    def test_missing_results_blocks_as_stale(self):
        result = readiness(evidence(home=team(missing_results=True)), stage="early")
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("home:STALE_RESULTS", result["blockers"])

    def test_unknown_kickoff_blocks(self):
        result = readiness(evidence(kickoff=None), stage="early")
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("FIXTURE_KICKOFF_UNKNOWN", result["blockers"])

    def test_postponed_fixture_blocks(self):
        result = readiness(evidence(lifecycle_status="postponed"), stage="updated")
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("FIXTURE_POSTPONED", result["blockers"])

    def test_final_without_confirmed_xi_blocks(self):
        result = readiness(evidence(home=team(xi=False)), stage="final")
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("NO_CONFIRMED_XI", result["blockers"])

    def test_final_with_confirmed_xi_is_full(self):
        result = readiness(evidence(), stage="final")
        self.assertEqual(result["status"], "FULL")

    def test_final_unknown_availability_is_flagged_not_blocked(self):
        result = readiness(evidence(home=team(availability=None)), stage="final")
        self.assertEqual(result["status"], "LIMITED")
        self.assertIn("home:availability_unknown", result["flags"])
        self.assertEqual(result["blockers"], [])

    def test_unfitted_mapping_returns_scores_only(self):
        result = readiness(evidence(mapping_fitted=False), stage="early")
        self.assertEqual(result["status"], "SCORES_ONLY")
        self.assertEqual(result["evidence_level"], "limited")

    def test_kickoff_may_move_is_a_warning_not_a_block(self):
        result = readiness(evidence(kickoff_may_move=True), stage="early")
        self.assertEqual(result["status"], "LIMITED")
        self.assertIn("KICKOFF_MAY_MOVE", result["flags"])
        self.assertEqual(result["blockers"], [])

    def test_unknown_stage_is_rejected(self):
        with self.assertRaises(ValueError):
            assess_stage_readiness(evidence(), stage="matchday")


if __name__ == "__main__":
    unittest.main()
