import unittest

from engine_readiness_bridge import build_engine_readiness_bridge

NOW = "2026-11-30T12:00:00Z"
COMMIT = "73ad838d47c9af68dfcddc80f0b1f9abe3f72968"
HASH = "a" * 64
BLOB = "b" * 40


def snapshot(decision="NOT_PREDICTION_READY"):
    return {
        "schema_version": 1,
        "snapshot_date": "2026-11-30",
        "source_repository": "OpenFooty-Data-Engine/OpenFooty-Data-Engine",
        "source_commit_sha": COMMIT,
        "source_files": {"readiness_report": {"path": "diagnostics/report.json", "git_blob_sha": BLOB}},
        "readiness": {
            "decision": decision,
            "model_contract": {
                "weight_config_policy": {
                    "emit_prediction": decision == "PREDICTION_READY",
                    "apply_weights": decision == "PREDICTION_READY",
                    "impute_missing_values": False,
                    "renormalize_missing_components": False,
                }
            },
            "feature_components": {"recent_form": {"status": "PARTIAL"}},
            "layer6_evidence": {"status": "PARTIAL"},
            "layer7_evidence": {"status": "IN_PROGRESS"},
            "layer8_evidence": {"status": "PARTIAL"},
            "team_identity_evidence": {"canonical_teams": 156},
            "next_gates": ["complete evidence"],
        },
    }


def app_report(status="not_ready"):
    return {
        "generated_at_utc": NOW,
        "competitions": [
            {"competition": {"name": "Premier League"}, "season": {"name": "2026/27"},
             "status": status, "hard_blockers": []}
        ],
    }


class EngineReadinessBridgeTests(unittest.TestCase):
    def build(self, app=None, engine=None):
        return build_engine_readiness_bridge(
            app or app_report(), engine or snapshot(),
            app_report_sha256=HASH, engine_snapshot_sha256=HASH,
            generated_at_utc=NOW,
        )

    def test_global_engine_blocker_cannot_promote_app_competition(self):
        report = self.build(app_report("prediction_ready"))
        self.assertEqual(report["decision"], "NOT_PREDICTION_READY")
        self.assertEqual(report["summary"]["prediction_ready"], 0)
        row = report["competitions"][0]
        self.assertEqual(row["effective_status"], "not_ready")
        self.assertFalse(row["effective_prediction_ready"])
        self.assertIn("engine_global_model_feature_readiness_not_prediction_ready",
                      row["effective_hard_blockers"])

    def test_engine_row_level_join_is_explicitly_unavailable(self):
        row = self.build()["competitions"][0]
        self.assertEqual(row["engine_competition_season_join"],
                         "NOT_JOINED_NO_ENGINE_ROW_LEVEL_CATALOGUE")

    def test_bridge_preserves_app_status_when_global_gate_is_ready(self):
        engine = snapshot("PREDICTION_READY")
        report = self.build(app_report("partially_ready"), engine)
        self.assertEqual(report["competitions"][0]["effective_status"], "partially_ready")
        self.assertFalse(report["competitions"][0]["effective_prediction_ready"])

    def test_missing_engine_commit_pin_is_rejected(self):
        engine = snapshot()
        engine["source_commit_sha"] = "main"
        with self.assertRaises(ValueError):
            self.build(engine=engine)

    def test_bad_source_blob_hash_is_rejected(self):
        engine = snapshot()
        engine["source_files"]["readiness_report"]["git_blob_sha"] = "bad"
        with self.assertRaises(ValueError):
            self.build(engine=engine)

    def test_invalid_runtime_hash_is_rejected(self):
        with self.assertRaises(ValueError):
            build_engine_readiness_bridge(
                app_report(), snapshot(), app_report_sha256="bad",
                engine_snapshot_sha256=HASH, generated_at_utc=NOW,
            )


if __name__ == "__main__":
    unittest.main()
