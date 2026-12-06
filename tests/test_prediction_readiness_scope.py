import unittest

from scripts.prediction_readiness_agent.readiness import assess


def _fixture():
    matches = [
        {"goals_for": 1, "goals_against": 0, "opponent_strength": 0.6}
        for _ in range(10)
    ]
    team = {
        "completed_matches": matches,
        "tactical_evidence": {
            "playing_style": "verified",
            "defensive_structure": "verified",
            "attacking_approach": "verified",
            "tactical_compatibility": "verified",
        },
        "player_availability": {"status": "unknown_with_reason"},
    }
    return {
        "fixture": {
            "canonical_fixture_id": "fixture-1",
            "competition_id": "competition-1",
            "season_id": "season-1",
            "status": "scheduled",
            "kickoff_utc": "2099-01-01T12:00:00Z",
        },
        "teams": {
            "home": {**team, "canonical_team_id": "team-home"},
            "away": {**team, "canonical_team_id": "team-away"},
        },
        "engine_gate": {"prediction_ready": True, "blockers": []},
        "app_contract": {"compatible": True, "read_only": True},
    }


def _reports():
    return {
        name: {"status": "current"}
        for name in (
            "competition_readiness",
            "layer2_history_parity",
            "learning_governance",
            "provider_identity_parity",
            "engine_bridge",
        )
    }


def _workstreams():
    return {f"workstream-{index}": {"status": "current"} for index in range(6)}


def _payloads():
    good_diagnostics = {
        "history_integrity_status": "ok",
        "statistics_conflict_count": 0,
        "statistics_invalid_value_count": 0,
        "opponent_statistics_conflict_count": 0,
        "matches_with_complete_core_statistics": 10,
    }
    poor_diagnostics = {
        "history_integrity_status": "conflict",
        "statistics_conflict_count": 2,
        "statistics_invalid_value_count": 0,
        "opponent_statistics_conflict_count": 1,
        "matches_with_complete_core_statistics": 3,
    }
    return {
        "competition_readiness": {
            "summary": {"prediction_ready": 1},
            "competitions": [
                {
                    "competition_id": "competition-1",
                    "season_id": "season-1",
                    "readiness": {"prediction_ready": True},
                },
                {
                    "competition_id": "competition-2",
                    "season_id": "season-2",
                    "readiness": {"prediction_ready": False},
                },
            ],
        },
        "layer2_history_parity": {
            "teams": [
                {
                    "canonical_team_id": "team-home",
                    "canonical_history_count": 10,
                    "canonical_history_diagnostics": good_diagnostics,
                },
                {
                    "canonical_team_id": "team-away",
                    "canonical_history_count": 10,
                    "canonical_history_diagnostics": good_diagnostics,
                },
                {
                    "canonical_team_id": "unrelated-team",
                    "canonical_history_count": 2,
                    "canonical_history_diagnostics": poor_diagnostics,
                },
            ],
        },
        "provider_identity_parity": {"providers": [{"provider": "independent-source"}]},
        "learning_governance": {"safety": {}},
    }


class SelectedFixtureReadinessScopeTests(unittest.TestCase):
    def test_one_provider_is_sufficient_without_cross_source_corroboration(self):
        payloads = _payloads()
        payloads["provider_identity_parity"]["providers"] = [
            {"provider": "single-authoritative-source"}
        ]
        result = assess(payloads, _reports(), _workstreams(), _fixture())
        self.assertEqual(len(payloads["provider_identity_parity"]["providers"]), 1)
        self.assertNotIn("provider_identity_evidence_missing", result["blockers"])
        self.assertEqual(result["blockers"], [])

    def test_unrelated_competition_and_team_gaps_do_not_block_selected_fixture(self):
        result = assess(_payloads(), _reports(), _workstreams(), _fixture())
        self.assertEqual(result["status"], "PARTIALLY_READY")
        self.assertEqual(result["blockers"], [])
        self.assertIn("non_selected_competition_seasons_not_prediction_ready", result["limitations"])
        self.assertIn("non_selected_team_history_or_statistics_gaps", result["limitations"])

    def test_selected_competition_not_ready_still_blocks(self):
        payloads = _payloads()
        payloads["competition_readiness"]["competitions"][0]["readiness"]["prediction_ready"] = False
        result = assess(payloads, _reports(), _workstreams(), _fixture())
        self.assertIn("selected_competition_season_not_prediction_ready", result["blockers"])
        self.assertEqual(result["status"], "BLOCKED")

    def test_selected_team_statistics_conflict_still_blocks(self):
        payloads = _payloads()
        payloads["layer2_history_parity"]["teams"][0]["canonical_history_diagnostics"]["statistics_conflict_count"] = 1
        result = assess(payloads, _reports(), _workstreams(), _fixture())
        self.assertIn("layer2_statistics_or_opponent_evidence_conflicts", result["blockers"])
        self.assertEqual(result["status"], "BLOCKED")

    def test_missing_exact_selected_team_identity_still_blocks(self):
        fixture = _fixture()
        fixture["teams"]["away"].pop("canonical_team_id")
        result = assess(_payloads(), _reports(), _workstreams(), fixture)
        self.assertIn("layer2_fixture_team_identity_missing", result["blockers"])
        self.assertEqual(result["status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
