import unittest
from pathlib import Path

from engine_prediction_readiness_gate import (
    assess_engine_competition_readiness,
    load_engine_competition_readiness,
)


APP_COMP = "app-premier-league"
APP_SEASON = "app-premier-league-2026-27"
ENGINE_COMP = "eng-pl"
ENGINE_SEASON = "eng-pl:2026-27"
CATALOGUE_SHA = "b" * 40
CROSSWALK_SHA = "c" * 40


def inputs(global_ready=True, row_ready=True, mapping_status="approved"):
    snapshot = {
        "source_commit_sha": "a" * 40,
        "source_files": {
            "competition_season_scope_catalogue": {
                "git_blob_sha": CATALOGUE_SHA
            }
        },
        "readiness": {
            "decision": "PREDICTION_READY" if global_ready else "NOT_PREDICTION_READY",
            "model_contract": {
                "weight_config_policy": {
                    "emit_prediction": True,
                    "apply_weights": True,
                    "impute_missing_values": False,
                    "renormalize_missing_components": False,
                }
            },
        },
    }
    catalogue = {
        "schema_version": 1,
        "report_type": "competition_season_scope_catalogue",
        "summary": {"competition_season_rows": 1},
        "competitions": [{
            "competition_id": ENGINE_COMP,
            "season_id": ENGINE_SEASON,
            "readiness": {"prediction_ready": row_ready},
        }],
    }
    crosswalk = {
        "schema_version": 1,
        "crosswalk_version": "app-to-openfooty-competition-season-v1",
        "app_identity_namespace": "app_football_repository_v1",
        "engine_identity_namespace": "openfooty-official-competition-catalogue-v1",
        "mappings": [{
            "app_canonical_competition_id": APP_COMP,
            "app_canonical_season_id": APP_SEASON,
            "engine_competition_id": ENGINE_COMP,
            "engine_season_id": ENGINE_SEASON,
            "decision_status": mapping_status,
            "evidence_refs": ["audit:approved-evidence"],
            "reviewer_ids": ["github:jacksonader003-ship-it"] if mapping_status == "approved" else [],
            "reviewed_at_utc": "2026-11-30T12:00:00Z" if mapping_status == "approved" else None,
        }],
    }
    pin = {
        "crosswalk_path": "config/app_engine_competition_season_crosswalk.v1.json",
        "git_blob_sha": CROSSWALK_SHA,
    }
    return snapshot, catalogue, crosswalk, pin


class EngineCompetitionReadinessGateTests(unittest.TestCase):
    def assess(self, **kwargs):
        snapshot, catalogue, crosswalk, pin = inputs()
        args = {
            "app_competition_id": APP_COMP,
            "app_season_id": APP_SEASON,
            "actual_catalogue_blob_sha": CATALOGUE_SHA,
            "actual_crosswalk_blob_sha": CROSSWALK_SHA,
        }
        args.update(kwargs)
        return assess_engine_competition_readiness(
            snapshot, catalogue, crosswalk, pin, **args
        )

    def test_exact_approved_mapping_and_ready_engine_row_pass(self):
        result = self.assess()
        self.assertTrue(result["prediction_ready"])
        self.assertEqual(result["crosswalk_status"], "APPROVED_EXACT_JOIN")

    def test_global_engine_not_ready_blocks_even_with_approved_mapping(self):
        snapshot, catalogue, crosswalk, pin = inputs(global_ready=False)
        result = assess_engine_competition_readiness(
            snapshot, catalogue, crosswalk, pin,
            app_competition_id=APP_COMP, app_season_id=APP_SEASON,
            actual_catalogue_blob_sha=CATALOGUE_SHA,
            actual_crosswalk_blob_sha=CROSSWALK_SHA,
        )
        self.assertFalse(result["prediction_ready"])
        self.assertIn("engine_global_model_readiness_not_prediction_ready", result["blockers"])

    def test_engine_competition_row_not_ready_blocks(self):
        snapshot, catalogue, crosswalk, pin = inputs(row_ready=False)
        result = assess_engine_competition_readiness(
            snapshot, catalogue, crosswalk, pin,
            app_competition_id=APP_COMP, app_season_id=APP_SEASON,
            actual_catalogue_blob_sha=CATALOGUE_SHA,
            actual_crosswalk_blob_sha=CROSSWALK_SHA,
        )
        self.assertIn("engine_competition_season_not_prediction_ready", result["blockers"])

    def test_pending_crosswalk_mapping_blocks(self):
        snapshot, catalogue, crosswalk, pin = inputs(mapping_status="pending_review")
        result = assess_engine_competition_readiness(
            snapshot, catalogue, crosswalk, pin,
            app_competition_id=APP_COMP, app_season_id=APP_SEASON,
            actual_catalogue_blob_sha=CATALOGUE_SHA,
            actual_crosswalk_blob_sha=CROSSWALK_SHA,
        )
        self.assertIn("app_engine_competition_season_crosswalk_not_approved", result["blockers"])

    def test_missing_app_canonical_identity_blocks(self):
        result = self.assess(app_competition_id=None, app_season_id=None)
        self.assertIn("app_canonical_competition_season_identity_missing", result["blockers"])

    def test_catalogue_blob_pin_mismatch_blocks(self):
        result = self.assess(actual_catalogue_blob_sha="d" * 40)
        self.assertIn("engine_catalogue_blob_pin_mismatch", result["blockers"])

    def test_crosswalk_blob_pin_mismatch_blocks(self):
        result = self.assess(actual_crosswalk_blob_sha="d" * 40)
        self.assertIn("app_engine_crosswalk_blob_pin_mismatch", result["blockers"])

    def test_missing_engine_target_blocks(self):
        snapshot, catalogue, crosswalk, pin = inputs()
        catalogue["competitions"] = []
        catalogue["summary"]["competition_season_rows"] = 0
        result = assess_engine_competition_readiness(
            snapshot, catalogue, crosswalk, pin,
            app_competition_id=APP_COMP, app_season_id=APP_SEASON,
            actual_catalogue_blob_sha=CATALOGUE_SHA,
            actual_crosswalk_blob_sha=CROSSWALK_SHA,
        )
        self.assertIn("engine_competition_season_target_missing", result["blockers"])

    def test_app_wires_engine_gate_before_prediction_without_provider_native_join_keys(self):
        app_source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
        engine_gate_position = app_source.index(
            "engine_competition_gate = load_engine_competition_readiness("
        )
        standard_gate_position = app_source.index(
            "standard_prediction_gate = assess_standard_prediction_action(",
            engine_gate_position,
        )
        model_position = app_source.index(
            "result=predict_match(home,away,tactical_compatibility=overrides)",
            standard_gate_position,
        )
        context = app_source[engine_gate_position:standard_gate_position]
        self.assertLess(engine_gate_position, standard_gate_position)
        self.assertLess(standard_gate_position, model_position)
        self.assertIn("canonical_competition_id", context)
        self.assertIn("canonical_season_id", context)
        self.assertNotIn("league_id", context)
        self.assertNotIn('get("season_id")', context)

    def test_actual_repository_snapshot_is_not_prediction_ready(self):
        result = load_engine_competition_readiness(
            app_competition_id=None, app_season_id=None,
            config_dir=Path(__file__).resolve().parents[1] / "config",
        )
        self.assertFalse(result["prediction_ready"])
        self.assertIn("engine_global_model_readiness_not_prediction_ready", result["blockers"])
        self.assertIn("app_canonical_competition_season_identity_missing", result["blockers"])
        self.assertEqual(result["provider_requests"], 0)
        self.assertEqual(result["prediction_writes"], 0)
        self.assertTrue(result["engine_catalogue_blob_pin_matches"])
        self.assertTrue(result["app_crosswalk_blob_pin_matches"])


if __name__ == "__main__":
    unittest.main()
