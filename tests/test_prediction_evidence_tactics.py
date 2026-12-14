"""Tests that Engine tactical sub-scores replace App-side tactical re-scoring."""
from __future__ import annotations

import unittest

from prediction_evidence_consumer import _team_profile


def _profile(**tactics):
    return {
        "canonical_team_id": "team-home",
        "team_name": "Home",
        "recent_matches": [],
        "tactics": tactics,
    }


class EngineTacticsTests(unittest.TestCase):
    def test_rule_scored_tactics_are_used_without_app_reanalysis(self):
        profile = _profile(
            assessment_basis="rule_scored",
            matches_reviewed=10,
            rules_version="tactical-rank-rules-v1",
            cross_division=False,
            playing_style=61.0,
            defensive_structure=72.0,
            attacking_approach=58.0,
            tactical_compatibility=66.5,
        )
        team = _team_profile("home", profile, None)
        self.assertEqual(team["playing_style"], 61.0)
        self.assertEqual(team["defensive_structure"], 72.0)
        self.assertEqual(team["attacking_approach"], 58.0)
        self.assertEqual(team["tactical_compatibility"], 66.5)
        self.assertEqual(team["tactical_evidence"]["basis"], "rule_scored")
        self.assertEqual(team["tactical_evidence"]["source"], "engine_rule_score")
        self.assertNotIn("fallback", team["tactical_evidence"])

    def test_incomplete_engine_tactics_fail_closed_without_app_reanalysis(self):
        profile = _profile(
            assessment_basis="rule_scored",
            matches_reviewed=10,
            playing_style=61.0,
            defensive_structure=None,
            attacking_approach=58.0,
            tactical_compatibility=66.5,
        )
        team = _team_profile("home", profile, None)
        self.assertIsNone(team["tactical_compatibility"])
        self.assertIsNone(team["playing_style"])
        self.assertEqual(team["tactical_evidence"]["basis"], "unavailable")
        self.assertEqual(team["tactical_evidence"]["source"], "engine")
        self.assertNotIn("fallback", team["tactical_evidence"])

    def test_unavailable_tactics_are_not_replaced_by_app_fallback(self):
        profile = _profile(
            assessment_basis="unavailable",
            matches_reviewed=0,
            reason="missing tactical metrics: shot_share",
            playing_style=None,
            defensive_structure=None,
            attacking_approach=None,
            tactical_compatibility=None,
        )
        team = _team_profile("away", profile, None)
        self.assertIsNone(team["playing_style"])
        self.assertEqual(team["tactical_evidence"]["basis"], "unavailable")
        self.assertNotIn("fallback", team["tactical_evidence"])

    def test_legacy_profile_without_tactics_uses_flagged_app_fallback(self):
        team = _team_profile(
            "home",
            {"canonical_team_id": "team-home", "team_name": "Home", "recent_matches": []},
            None,
        )
        self.assertEqual(team["tactical_evidence"]["basis"], "app_fallback")
        self.assertTrue(team["tactical_evidence"]["fallback"])


if __name__ == "__main__":
    unittest.main()
