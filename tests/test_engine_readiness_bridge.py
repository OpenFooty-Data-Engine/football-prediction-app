import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from engine_readiness_bridge import build_engine_readiness_bridge, git_blob_sha, validate_app_engine_crosswalk, write_engine_readiness_bridge

NOW = "2026-11-30T14:30:00Z"
COMMIT = "caccaf5f9a202f52100f6e5dcb5b8bba4ec4509f"
HASH = "a" * 64
BLOB = "b" * 40


def snapshot(decision="NOT_PREDICTION_READY"):
    return {
        "schema_version": 1,
        "snapshot_date": "2026-11-30",
        "source_repository": "OpenFooty-Data-Engine/OpenFooty-Data-Engine",
        "source_commit_sha": COMMIT,
        "source_files": {
            "readiness_report": {"path": "diagnostics/report.json", "git_blob_sha": BLOB},
            "competition_season_scope_catalogue": {
                "path": "diagnostics/competition_season_scope_catalogue_2026-11-30.json",
                "git_blob_sha": BLOB,
            },
        },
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


def catalogue(prediction_ready=False):
    return {
        "schema_version": 1,
        "report_type": "competition_season_scope_catalogue",
        "catalogue_version": "openfooty-official-competition-season-scope-v1",
        "feature_evidence_scope": "GLOBAL_ONLY_NOT_COMPETITION_SEASON_SCOPED",
        "summary": {"competition_season_rows": 1},
        "competitions": [
            {
                "competition_id": "eng-pl",
                "season_id": "eng-pl:2026-27",
                "readiness": {"prediction_ready": prediction_ready},
            }
        ],
    }


def app_report(status="not_ready"):
    return {
        "generated_at_utc": NOW,
        "competitions": [
            {
                "competition": {
                    "id": "app-league-8",
                    "identity_namespace": "app_football_repository_v1",
                    "name": "Premier League",
                },
                "season": {
                    "id": "app-season-28083",
                    "identity_namespace": "app_football_repository_v1",
                    "name": "2026/27",
                },
                "status": status,
                "hard_blockers": [],
            }
        ],
    }


class EngineReadinessBridgeTests(unittest.TestCase):
    def build(self, app=None, engine=None, engine_catalogue=None, crosswalk=None):
        return build_engine_readiness_bridge(
            app or app_report(),
            engine or snapshot(),
            engine_catalogue or catalogue(),
            app_report_sha256=HASH,
            engine_snapshot_sha256=HASH,
            generated_at_utc=NOW,
            app_engine_crosswalk=crosswalk,
        )


    def test_pinned_engine_snapshot_tracks_latest_readiness_contracts(self):
        snapshot_path = Path(__file__).resolve().parents[1] / "config" / "engine_readiness_snapshot_2026-12-01.json"
        pinned = json.loads(snapshot_path.read_text(encoding="utf-8"))
        self.assertEqual(
            pinned["source_commit_sha"],
            "1a1a11452e9ae9e319b1cb19e7aa65ad2ad0a00e",
        )
        expected_sources = {
            "readiness_report",
            "identity_registry",
            "identity_decisions",
            "membership_decisions",
            "identity_review_queue",
            "layer6_manifest",
            "layer6_lineage_asof_register",
            "layer6_official_rules_adjudication",
            "layer7_lineage",
            "layer7_semantic_registry",
            "layer7_raw_item_scope_summary",
            "layer7_official_source_lineage",
            "layer6_rfef_circular84_rule_extract",
            "layer6_competition_rules_evaluator",
            "layer8_timeline",
            "layer8_player_impact_contract",
            "identity_progress_report",
            "layer6_rfef_primera_rule_extract",
            "layer6_datasportsapi_position_semantics",
            "layer6_premier_league_rule_audit",
            "layer7_metric_comparison_gate",
            "layer7_metric_comparison_gate_docs",
            "laliga_identity_review",
            "serie_a_identity_review",
            "serie_a_profile_evidence",
            "competition_season_scope_catalogue",
            "foundation_integrity_baseline",
        }
        self.assertEqual(set(pinned["source_files"]), expected_sources)
        for key, source in pinned["source_files"].items():
            with self.subTest(source=key):
                self.assertEqual(len(source["git_blob_sha"]), 40)
                self.assertTrue(source["path"])


    def test_pinned_snapshot_reflects_current_engine_identity_review_without_approvals(self):
        root = Path(__file__).resolve().parents[1]
        snapshot = json.loads(
            (root / "config" / "engine_readiness_snapshot_2026-12-01.json").read_text(encoding="utf-8")
        )
        catalogue = json.loads(
            (root / "config" / "engine_competition_season_scope_catalogue_2026-12-01.json").read_text(encoding="utf-8")
        )
        crosswalk = json.loads(
            (root / "config" / "app_engine_competition_season_crosswalk.v1.json").read_text(encoding="utf-8")
        )
        identity = snapshot["readiness"]["team_identity_evidence"]
        self.assertEqual(identity["canonical_teams"], 156)
        self.assertEqual(identity["evidence_reviewed_teams"], 138)
        self.assertEqual(identity["source_seeded_unreviewed_teams"], 18)
        self.assertEqual(identity["source_links"], 294)
        self.assertEqual(identity["approved_source_links"], 276)
        self.assertEqual(identity["accepted_aliases"], 138)
        self.assertEqual(identity["missing_official_profile_references"], 20)
        self.assertEqual(identity["provider_api_links_approved"], 0)
        self.assertEqual(catalogue["summary"]["identity_reviewed_teams"], 138)
        self.assertEqual(catalogue["summary"]["identity_unreviewed_teams"], 18)
        self.assertEqual(catalogue["summary"]["competition_seasons_prediction_ready"], 0)
        self.assertEqual(crosswalk["mappings"], [])
        self.assertTrue(all(
            row["decision_status"] != "approved"
            for row in crosswalk["review_queue"]
        ))
        self.assertEqual(
            snapshot["readiness"]["decision"],
            "NOT_PREDICTION_READY; KEEP_WEIGHTED_SCORING_TRAINING_AND_PREDICTION_DISABLED",
        )


    def test_foundation_integrity_baseline_is_exposed_without_promotion(self):
        engine = snapshot()
        engine["readiness"]["foundation_integrity_baseline"] = {
            "audit_date": "2026-12-02",
            "overall_status": "BLOCKED",
            "summary": {"cross_source_fixture_candidates": 380,
                        "cross_source_fixture_candidates_with_canonical_id": 0},
        }
        report = self.build(engine=engine)
        baseline = report["global_engine_readiness"]["foundation_integrity_baseline"]
        self.assertEqual(baseline["audit_date"], "2026-12-02")
        self.assertEqual(baseline["summary"]["cross_source_fixture_candidates"], 380)
        self.assertEqual(report["decision"], "NOT_PREDICTION_READY")
        self.assertEqual(report["summary"]["prediction_ready"], 0)

    def test_vendored_engine_catalogue_matches_pinned_git_blob(self):
        root = Path(__file__).resolve().parents[1]
        snapshot = json.loads((root / "config" / "engine_readiness_snapshot_2026-12-01.json").read_text(encoding="utf-8"))
        catalogue_bytes = (root / "config" / "engine_competition_season_scope_catalogue_2026-12-01.json").read_bytes()
        expected_blob = snapshot["source_files"]["competition_season_scope_catalogue"]["git_blob_sha"]
        self.assertEqual(git_blob_sha(catalogue_bytes), expected_blob)

    def test_git_blob_sha_matches_git_object_hash(self):
        self.assertEqual(git_blob_sha(b"hello\n"), "ce013625030ba8dba906f756967f9e9ca394464a")

    def test_global_engine_blocker_cannot_promote_app_competition(self):
        report = self.build(app_report("prediction_ready"))
        self.assertEqual(report["decision"], "NOT_PREDICTION_READY")
        self.assertEqual(report["summary"]["prediction_ready"], 0)
        row = report["competitions"][0]
        self.assertEqual(row["effective_status"], "not_ready")
        self.assertFalse(row["effective_prediction_ready"])
        self.assertIn(
            "engine_global_model_feature_readiness_not_prediction_ready",
            row["effective_hard_blockers"],
        )

    def test_engine_catalogue_is_exposed_but_not_joined(self):
        report = self.build()
        self.assertEqual(
            report["engine_competition_season_catalogue"]["catalogue_version"],
            "openfooty-official-competition-season-scope-v1",
        )
        self.assertEqual(
            len(report["engine_competition_season_catalogue"]["competitions"]), 1
        )
        join = report["competitions"][0]["engine_competition_season_join"]
        self.assertEqual(
            join["status"],
            "NO_CANDIDATE",
        )
        self.assertTrue(join["join_attempted"])
        self.assertEqual(join["engine_catalogue_rows_available"], 1)

    def test_matching_names_and_season_labels_do_not_create_a_join(self):
        row = self.build()["competitions"][0]
        self.assertEqual(row["competition"]["name"], "Premier League")
        self.assertEqual(row["season"]["name"], "2026/27")
        self.assertEqual(row["engine_competition_season_join"]["status"], "NO_CANDIDATE")

    def test_catalogue_cannot_mark_a_competition_prediction_ready(self):
        with self.assertRaises(ValueError):
            self.build(engine_catalogue=catalogue(prediction_ready=True))

    def test_global_ready_gate_still_requires_exact_app_engine_crosswalk(self):
        engine = snapshot("PREDICTION_READY")
        report = self.build(app_report("prediction_ready"), engine)
        row = report["competitions"][0]
        self.assertEqual(row["effective_status"], "not_ready")
        self.assertFalse(row["effective_prediction_ready"])
        self.assertIn(
            "engine_app_competition_season_crosswalk_not_approved",
            row["effective_hard_blockers"],
        )


    def crosswalk(self, status="approved", engine_season="eng-pl:2026-27"):
        return {
            "schema_version": 1,
            "crosswalk_version": "app-to-openfooty-competition-season-v1",
            "app_identity_namespace": "app_football_repository_v1",
            "engine_identity_namespace": "openfooty-official-competition-catalogue-v1",
            "mappings": [{
                "app_canonical_competition_id": "app-league-8",
                "app_canonical_season_id": "app-season-28083",
                "engine_competition_id": "eng-pl",
                "engine_season_id": engine_season,
                "decision_status": status,
                "evidence_refs": ["review:fixture-scope-001"],
                "reviewer_ids": ["github:jacksonader003-ship-it"] if status == "approved" else [],
                "reviewed_at_utc": NOW if status == "approved" else None,
            }],
        }

    def test_exact_approved_canonical_pair_joins_but_global_gate_still_blocks(self):
        report = self.build(crosswalk=self.crosswalk())
        row = report["competitions"][0]
        self.assertEqual(row["engine_competition_season_join"]["status"], "APPROVED_EXACT_JOIN")
        self.assertEqual(row["effective_status"], "not_ready")
        self.assertFalse(row["effective_prediction_ready"])


    def test_exact_join_never_overrides_unscoped_engine_feature_readiness(self):
        report = self.build(
            app=app_report("prediction_ready"),
            engine=snapshot("PREDICTION_READY"),
            crosswalk=self.crosswalk(),
        )
        row = report["competitions"][0]
        self.assertEqual(row["engine_competition_season_join"]["status"], "APPROVED_EXACT_JOIN")
        self.assertEqual(row["engine_competition_season_feature_gate"], "blocked")
        self.assertEqual(row["effective_status"], "not_ready")
        self.assertFalse(row["effective_prediction_ready"])
        self.assertIn(
            "engine_competition_season_feature_evidence_not_prediction_ready",
            row["effective_hard_blockers"],
        )

    def test_pending_mapping_does_not_join(self):
        row = self.build(crosswalk=self.crosswalk("pending_review"))["competitions"][0]
        self.assertEqual(row["engine_competition_season_join"]["status"], "PENDING_REVIEW")
        self.assertFalse(row["effective_prediction_ready"])

    def test_season_mismatch_is_blocked(self):
        row = self.build(crosswalk=self.crosswalk(engine_season="eng-pl:2025-26"))["competitions"][0]
        self.assertEqual(row["engine_competition_season_join"]["status"], "SEASON_MISMATCH")
        self.assertFalse(row["effective_prediction_ready"])

    def test_missing_app_canonical_season_is_blocked(self):
        app = app_report()
        app["competitions"][0]["season"]["id"] = None
        row = self.build(app=app, crosswalk=self.crosswalk())["competitions"][0]
        self.assertEqual(row["engine_competition_season_join"]["status"], "MISSING_APP_CANONICAL_IDENTITY")

    def test_duplicate_app_mapping_is_rejected(self):
        crosswalk = self.crosswalk()
        crosswalk["mappings"].append(dict(crosswalk["mappings"][0], engine_season_id="eng-pl:2025-26"))
        with self.assertRaisesRegex(ValueError, "duplicate app"):
            self.build(crosswalk=crosswalk)

    def test_duplicate_engine_target_is_rejected(self):
        crosswalk = self.crosswalk()
        second = dict(crosswalk["mappings"][0], app_canonical_competition_id="app-league-9", app_canonical_season_id="app-season-9")
        crosswalk["mappings"].append(second)
        with self.assertRaisesRegex(ValueError, "duplicate engine"):
            self.build(crosswalk=crosswalk)

    def test_approved_mapping_target_must_match_catalogue_to_join(self):
        row = self.build(crosswalk=self.crosswalk(engine_season="eng-pl:2025-26"))["competitions"][0]
        self.assertNotEqual(row["engine_competition_season_join"]["status"], "APPROVED_EXACT_JOIN")

    def test_missing_engine_commit_pin_is_rejected(self):
        engine = snapshot()
        engine["source_commit_sha"] = "main"
        with self.assertRaises(ValueError):
            self.build(engine=engine)

    def test_missing_catalogue_pin_is_rejected(self):
        engine = snapshot()
        del engine["source_files"]["competition_season_scope_catalogue"]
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
                app_report(),
                snapshot(),
                catalogue(),
                app_report_sha256="bad",
                engine_snapshot_sha256=HASH,
                generated_at_utc=NOW,
            )


    def test_approved_crosswalk_accepts_single_authenticated_project_owner(self):
        value = self.crosswalk()
        value["mappings"][0]["reviewer_ids"] = ["github:jacksonader003-ship-it"]
        self.assertEqual(len(validate_app_engine_crosswalk(value, catalogue())), 1)

    def test_approved_crosswalk_rejects_non_owner_reviewer(self):
        value = self.crosswalk()
        value["mappings"][0]["reviewer_ids"] = ["github:someone-else"]
        with self.assertRaisesRegex(ValueError, "authenticated project owner"):
            validate_app_engine_crosswalk(value, catalogue())

    def test_approved_crosswalk_rejects_multiple_reviewer_identities(self):
        value = self.crosswalk()
        value["mappings"][0]["reviewer_ids"] = ["github:jacksonader003-ship-it", "github:someone-else"]
        with self.assertRaisesRegex(ValueError, "authenticated project owner"):
            validate_app_engine_crosswalk(value, catalogue())

    def test_pending_crosswalk_cannot_carry_approval_metadata(self):
        value = self.crosswalk(status="pending_review")
        value["mappings"][0]["reviewer_ids"] = ["reviewer-one", "reviewer-two"]
        with self.assertRaisesRegex(ValueError, "cannot carry approval review metadata"):
            validate_app_engine_crosswalk(value, catalogue())


if __name__ == "__main__":
    unittest.main()


    def test_writer_renders_flat_app_report_competition_and_season_names(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            catalogue_value = catalogue()
            catalogue_bytes = json.dumps(catalogue_value, sort_keys=True).encode("utf-8")
            snapshot_value = snapshot()
            snapshot_value["source_files"]["competition_season_scope_catalogue"] = {
                "path": "diagnostics/catalogue.json",
                "git_blob_sha": git_blob_sha(catalogue_bytes),
            }
            app_value = {
                "generated_at_utc": NOW,
                "competitions": [
                    {
                        "competition_name": "Premier League",
                        "season_name": "2025/2026",
                        "status": "not_ready",
                        "hard_blockers": [],
                    }
                ],
            }
            crosswalk_value = {
                "schema_version": 1,
                "crosswalk_version": "app-engine-competition-season-crosswalk-v1",
                "app_identity_namespace": "app_football_repository_v1",
                "engine_identity_namespace": "openfooty-official-competition-catalogue-v1",
                "mappings": [],
                "review_queue": [],
            }
            crosswalk_bytes = json.dumps(crosswalk_value, sort_keys=True).encode("utf-8")
            snapshot_path = root / "snapshot.json"
            catalogue_path = root / "catalogue.json"
            app_path = root / "app.json"
            crosswalk_path = root / "crosswalk.json"
            pin_path = root / "crosswalk-pin.json"
            output_dir = root / "output"
            snapshot_path.write_text(json.dumps(snapshot_value), encoding="utf-8")
            catalogue_path.write_bytes(catalogue_bytes)
            app_path.write_text(json.dumps(app_value), encoding="utf-8")
            crosswalk_path.write_bytes(crosswalk_bytes)
            pin_path.write_text(
                json.dumps(
                    {
                        "crosswalk_path": str(crosswalk_path),
                        "git_blob_sha": git_blob_sha(crosswalk_bytes),
                    }
                ),
                encoding="utf-8",
            )

            report = write_engine_readiness_bridge(
                engine_snapshot_path=str(snapshot_path),
                engine_catalogue_path=str(catalogue_path),
                app_report_path=str(app_path),
                output_dir=str(output_dir),
                crosswalk_path=str(crosswalk_path),
                crosswalk_pin_path=str(pin_path),
            )
            markdown = (output_dir / "engine_bridge_latest.md").read_text(encoding="utf-8")
            self.assertIn("| Premier League | 2025/2026 |", markdown)
            self.assertEqual(report["app_engine_crosswalk"]["approved_mapping_count"], 0)
            self.assertEqual(report["summary"]["prediction_ready"], 0)
