import unittest
from pathlib import Path

from standard_prediction_gate import assess_standard_prediction_action

ROOT = Path(__file__).resolve().parents[1]


NOW = "2026-11-07T12:00:00Z"
KICKOFF = "2026-11-08T15:00:00Z"
FETCHED = "2026-11-07T11:30:00Z"


def valid_inputs(provider="sportmonks"):
    fixture = {
        "id": 123 if provider == "sportmonks" else "football_data_org:456",
        "starting_at": KICKOFF,
    }
    readiness = {
        "verified": True,
        "status": "verified",
        "fixture_id": 123,
        "kickoff_utc": KICKOFF,
        "source_fetched_at": FETCHED,
        "source_freshness": "fresh",
    }
    diagnostic = None
    selected_id = "sportmonks:123"
    if provider != "sportmonks":
        selected_id = "football_data_org:456"
        diagnostic = {
            "verified": True,
            "selected_fixture_id": selected_id,
            "canonical_team_season_match": True,
            "sportmonks_kickoff_corroborated_within_5_minutes": True,
            "sportmonks_fixture_id": 123,
        }
    quality = {
        "prediction_allowed": True,
        "teams": {
            side: {
                "checks": [
                    {"check": "history_evidence_freshness", "status": "pass"}
                ]
            }
            for side in ("home", "away")
        },
    }
    return {
        "fixture_provider": provider,
        "selected_fixture_id": selected_id,
        "prediction_fixture": fixture,
        "fixture_readiness": readiness,
        "selected_match_diagnostic": diagnostic,
        "input_quality_report": quality,
        "component_readiness": {"eligible": True},
        "engine_competition_gate": {"prediction_ready": True, "status": "prediction_ready"},
        "now_utc": NOW,
    }


class StandardPredictionActionGateTests(unittest.TestCase):
    def assess(self, **overrides):
        args = valid_inputs()
        args.update(overrides)
        return assess_standard_prediction_action(**args)

    def test_exact_fresh_future_sportmonks_fixture_can_pass_gate(self):
        result = self.assess()
        self.assertTrue(result["prediction_action_enabled"])
        self.assertEqual(result["status"], "eligible")
        self.assertEqual(result["blockers"], [])

    def test_missing_explicit_fixture_selection_blocks(self):
        result = self.assess(selected_fixture_id=None)
        self.assertIn("explicit_fixture_selection_missing", result["blockers"])

    def test_conflicting_selected_and_prediction_fixture_ids_block(self):
        result = self.assess(selected_fixture_id="sportmonks:999")
        self.assertIn("selected_prediction_fixture_identity_mismatch", result["blockers"])


    def test_fixture_ids_with_different_provider_namespaces_do_not_match(self):
        args = valid_inputs("football_data_org")
        args["selected_fixture_id"] = "provider-a:456"
        args["prediction_fixture"] = {
            "id": "provider-b:456",
            "starting_at": KICKOFF,
        }
        result = assess_standard_prediction_action(**args)
        self.assertIn("selected_prediction_fixture_identity_mismatch", result["blockers"])

    def test_sportmonks_prefix_matches_its_own_unprefixed_native_id(self):
        result = self.assess()
        self.assertTrue(result["prediction_action_enabled"])


    def test_fixture_readiness_identity_mismatch_blocks(self):
        readiness = valid_inputs()["fixture_readiness"]
        readiness["fixture_id"] = 999
        result = self.assess(fixture_readiness=readiness)
        self.assertIn("sportmonks_fixture_identity_mismatch", result["blockers"])

    def test_missing_verified_fixture_id_blocks(self):
        readiness = valid_inputs()["fixture_readiness"]
        readiness["fixture_id"] = None
        result = self.assess(fixture_readiness=readiness)
        self.assertIn("verified_fixture_id_missing", result["blockers"])

    def test_unverified_fixture_blocks(self):
        readiness = valid_inputs()["fixture_readiness"]
        readiness["verified"] = False
        result = self.assess(fixture_readiness=readiness)
        self.assertIn("exact_fixture_identity_or_schedule_not_verified", result["blockers"])

    def test_stale_fixture_snapshot_blocks(self):
        readiness = valid_inputs()["fixture_readiness"]
        readiness["source_freshness"] = "stale"
        result = self.assess(fixture_readiness=readiness)
        self.assertIn("fixture_source_stale", result["blockers"])

    def test_unknown_fixture_snapshot_freshness_blocks(self):
        readiness = valid_inputs()["fixture_readiness"]
        readiness["source_freshness"] = "unknown"
        result = self.assess(fixture_readiness=readiness)
        self.assertIn("fixture_source_freshness_unknown", result["blockers"])

    def test_missing_fixture_detail_fetch_timestamp_blocks(self):
        readiness = valid_inputs()["fixture_readiness"]
        readiness["source_fetched_at"] = None
        result = self.assess(fixture_readiness=readiness)
        self.assertIn("fixture_detail_fetch_timestamp_missing_or_invalid", result["blockers"])

    def test_naive_fixture_fetch_timestamp_blocks(self):
        readiness = valid_inputs()["fixture_readiness"]
        readiness["source_fetched_at"] = "2026-11-07T11:30:00"
        result = self.assess(fixture_readiness=readiness)
        self.assertIn("fixture_detail_fetch_timestamp_missing_or_invalid", result["blockers"])

    def test_future_fixture_fetch_timestamp_blocks(self):
        readiness = valid_inputs()["fixture_readiness"]
        readiness["source_fetched_at"] = "2026-11-07T12:00:01Z"
        result = self.assess(fixture_readiness=readiness)
        self.assertIn("fixture_detail_fetch_timestamp_in_future", result["blockers"])

    def test_stale_fixture_fetch_timestamp_blocks_even_if_flag_says_fresh(self):
        readiness = valid_inputs()["fixture_readiness"]
        readiness["source_fetched_at"] = "2026-11-06T11:59:59Z"
        result = self.assess(fixture_readiness=readiness)
        self.assertIn("fixture_detail_fetch_timestamp_stale", result["blockers"])

    def test_naive_fixture_kickoff_blocks(self):
        fixture = valid_inputs()["prediction_fixture"]
        fixture["starting_at"] = "2026-11-08T15:00:00"
        result = self.assess(prediction_fixture=fixture)
        self.assertIn("selected_fixture_kickoff_invalid_or_timezone_missing", result["blockers"])

    def test_naive_verified_kickoff_blocks(self):
        readiness = valid_inputs()["fixture_readiness"]
        readiness["kickoff_utc"] = "2026-11-08T15:00:00"
        result = self.assess(fixture_readiness=readiness)
        self.assertIn("verified_fixture_kickoff_invalid_or_timezone_missing", result["blockers"])

    def test_past_kickoff_blocks(self):
        fixture = valid_inputs()["prediction_fixture"]
        fixture["starting_at"] = "2026-11-06T15:00:00Z"
        result = self.assess(prediction_fixture=fixture)
        self.assertIn("selected_fixture_kickoff_not_future", result["blockers"])

    def test_selected_and_verified_kickoff_conflict_blocks(self):
        fixture = valid_inputs()["prediction_fixture"]
        fixture["starting_at"] = "2026-11-08T16:00:00Z"
        result = self.assess(prediction_fixture=fixture)
        self.assertIn(
            "selected_fixture_kickoff_conflicts_with_verified_fixture",
            result["blockers"],
        )

    def test_cross_provider_fixture_requires_exact_corroboration(self):
        args = valid_inputs("football_data_org")
        result = assess_standard_prediction_action(**args)
        self.assertTrue(result["prediction_action_enabled"])

    def test_cross_provider_missing_selected_id_in_diagnostic_blocks(self):
        args = valid_inputs("football_data_org")
        diagnostic = dict(args["selected_match_diagnostic"])
        diagnostic["selected_fixture_id"] = None
        result = assess_standard_prediction_action(
            **{**args, "selected_match_diagnostic": diagnostic}
        )
        self.assertIn("cross_provider_selected_fixture_identity_missing", result["blockers"])

    def test_cross_provider_identity_conflict_blocks(self):
        args = valid_inputs("football_data_org")
        diagnostic = dict(args["selected_match_diagnostic"])
        diagnostic["sportmonks_fixture_id"] = 999
        result = assess_standard_prediction_action(
            **{**args, "selected_match_diagnostic": diagnostic}
        )
        self.assertIn("cross_provider_corroborating_fixture_identity_mismatch", result["blockers"])

    def test_cross_provider_kickoff_not_corroborated_blocks(self):
        args = valid_inputs("football_data_org")
        diagnostic = dict(args["selected_match_diagnostic"])
        diagnostic["sportmonks_kickoff_corroborated_within_5_minutes"] = False
        result = assess_standard_prediction_action(
            **{**args, "selected_match_diagnostic": diagnostic}
        )
        self.assertIn(
            "cross_provider_kickoff_not_corroborated_within_5_minutes",
            result["blockers"],
        )

    def test_cross_provider_selected_fixture_identity_mismatch_blocks(self):
        args = valid_inputs("football_data_org")
        diagnostic = dict(args["selected_match_diagnostic"])
        diagnostic["selected_fixture_id"] = "football_data_org:999"
        result = assess_standard_prediction_action(
            **{**args, "selected_match_diagnostic": diagnostic}
        )
        self.assertIn("cross_provider_selected_fixture_identity_mismatch", result["blockers"])

    def test_missing_history_freshness_blocks(self):
        quality = valid_inputs()["input_quality_report"]
        quality["teams"]["away"]["checks"] = []
        result = self.assess(input_quality_report=quality)
        self.assertIn("away_history_evidence_freshness_not_verified", result["blockers"])

    def test_history_quality_failure_blocks(self):
        quality = valid_inputs()["input_quality_report"]
        quality["prediction_allowed"] = False
        result = self.assess(input_quality_report=quality)
        self.assertIn("prediction_input_quality_gate_blocked", result["blockers"])

    def test_missing_model_component_blocks(self):
        result = self.assess(component_readiness={"eligible": False})
        self.assertIn("model_component_readiness_not_eligible", result["blockers"])

    def test_app_enforces_gate_before_model_and_ledger_actions(self):
        app_source = (ROOT / "app.py").read_text(encoding="utf-8")
        gate_position = app_source.index(
            "standard_prediction_gate = assess_standard_prediction_action("
        )
        gate_check_position = app_source.index(
            'if not standard_prediction_gate["prediction_action_enabled"]:',
            gate_position,
        )
        model_position = app_source.index(
            "result=predict_match(home,away,tactical_compatibility=overrides)",
            gate_position,
        )
        ledger_position = app_source.index(
            'st.session_state["prediction_ledger"] = merge_prediction_records(',
            model_position,
        )
        self.assertLess(gate_position, gate_check_position)
        self.assertLess(gate_check_position, model_position)
        self.assertLess(model_position, ledger_position)
        self.assertIn("st.stop()", app_source[gate_check_position:model_position])

    def test_engine_competition_season_not_ready_blocks(self):
        result = self.assess(
            engine_competition_gate={
                "prediction_ready": False,
                "status": "not_ready",
                "blockers": ["engine_global_model_readiness_not_prediction_ready"],
            }
        )
        self.assertIn("engine_competition_season_not_prediction_ready", result["blockers"])

    def test_missing_engine_competition_gate_blocks(self):
        result = self.assess(engine_competition_gate=None)
        self.assertIn("engine_competition_season_not_prediction_ready", result["blockers"])

    def test_blocked_gate_never_claims_model_or_ledger_action(self):
        result = self.assess(selected_fixture_id=None)
        self.assertFalse(result["model_invoked"])
        self.assertFalse(result["ledger_write_performed"])
        self.assertFalse(result["missing_data_imputed"])
        self.assertFalse(result["weights_redistributed"])


if __name__ == "__main__":
    unittest.main()
