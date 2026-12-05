import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.prediction_readiness_agent.checkpoints import CheckpointManager
from scripts.prediction_readiness_agent.conflicts import ConflictDetector
from scripts.prediction_readiness_agent.evidence import collect_evidence, inspect_report, inspect_workstream_report, parse_time
from scripts.prediction_readiness_agent.readiness import assess

class PredictionReadinessAgentTests(unittest.TestCase):
    def test_checkpoint_is_atomic_and_resumable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state" / "checkpoint.json"
            manager = CheckpointManager(path)
            manager.save({"task_id": "x", "step": "evidence"})
            self.assertEqual(manager.load()["task_id"], "x")

    def test_conflict_detection_covers_protected_and_active_pr_overlap(self):
        detector = ConflictDetector()
        result = detector.inspect(["scripts/cloud_agent/patch_agent.py", "a.py"])
        self.assertTrue(result["blocked"])
        overlap = detector.inspect(["a.py"], [{"number": 9, "changed_files": ["a.py"]}])
        self.assertEqual(overlap["active_pr_overlaps"][0]["pr"], 9)

    def test_naive_timestamp_is_rejected(self):
        self.assertIsNone(parse_time("2026-12-04T10:00:00"))

    def test_stale_evidence_is_not_current(self):
        now = datetime(2026, 12, 4, tzinfo=timezone.utc)
        result = inspect_report("x", "x.json", {"generated_at_utc": "2026-12-01T00:00:00Z"}, None, now, 24)
        self.assertEqual(result["status"], "stale")

    def test_manifest_detects_active_pr_and_workflow_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = root / "reports/prediction_readiness_agent/evidence_manifest.json"
            manifest_path.parent.mkdir(parents=True)
            manifest_path.write_text(json.dumps({"workstreams": {
                "engine_identity_registry": {
                    "path": "reports/workstreams/identity.json",
                    "owned_paths": ["src/identity.py"],
                    "workflow_names": ["Engine identity validation"],
                    "owned_branches": ["agent/identity"]
                }
            }}), encoding="utf-8")
            evidence_path = root / "reports/workstreams/identity.json"
            evidence_path.parent.mkdir(parents=True)
            evidence_path.write_text(json.dumps({"generated_at_utc": "2026-12-04T00:00:00Z"}), encoding="utf-8")
            result = collect_evidence(
                root,
                datetime(2026, 12, 4, 1, tzinfo=timezone.utc),
                active_prs=[{"number": 12, "title": "identity fix", "files": [{"path": "src/identity.py"}]}],
                active_runs=[{"databaseId": 55, "workflowName": "Engine identity validation", "headBranch": "agent/identity"}],
            )
            item = result["workstreams"]["engine_identity_registry"]
            self.assertEqual(item["status"], "conflict")
            self.assertEqual(item["active_pr_overlaps"][0]["pr"], 12)
            self.assertEqual(item["active_workflow_overlaps"][0]["run_id"], 55)

    def test_fresh_blocked_workstream_report_is_not_current(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        payload = {
            "schema_version": 1, "workstream": "engine_identity_registry",
            "generated_at_utc": "2026-12-04T11:00:00Z", "status": "BLOCKED",
            "verified_coverage": {}, "blockers": ["identity evidence missing"],
            "test_commands": [], "test_results": {}, "owned_paths": [],
            "limitations": ["No approved identity links"],
        }
        result = inspect_workstream_report(
            "engine_identity_registry", "identity.json", payload, None, now, 72)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["declared_status"], "BLOCKED")

    def test_partial_workstream_report_is_not_counted_current(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        payload = {
            "schema_version": 1, "workstream": "engine_identity_registry",
            "generated_at_utc": "2026-12-04T11:00:00Z", "status": "PARTIAL",
            "verified_coverage": {"tests": True}, "blockers": [],
            "test_commands": ["pytest"], "test_results": {"status": "PASSED"},
            "owned_paths": ["src/identity.py"], "limitations": ["Live data not checked"],
        }
        result = inspect_workstream_report(
            "engine_identity_registry", "identity.json", payload, None, now, 72)
        self.assertEqual(result["status"], "partial")

    def test_workstream_report_identity_and_schema_are_enforced(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        payload = {
            "schema_version": 1, "workstream": "wrong_workstream",
            "generated_at_utc": "2026-12-04T11:00:00Z", "status": "VERIFIED",
            "verified_coverage": {"tests": True}, "blockers": [],
            "test_commands": ["pytest"], "test_results": {"status": "PASSED"},
            "owned_paths": ["src/identity.py"], "limitations": [],
        }
        wrong_owner = inspect_workstream_report(
            "engine_identity_registry", "identity.json", payload, None, now, 72)
        self.assertEqual(wrong_owner["status"], "invalid")
        self.assertEqual(wrong_owner["reason"], "workstream_identity_mismatch")
        payload["workstream"] = "engine_identity_registry"
        payload["schema_version"] = 2
        wrong_schema = inspect_workstream_report(
            "engine_identity_registry", "identity.json", payload, None, now, 72)
        self.assertEqual(wrong_schema["status"], "invalid")
        self.assertEqual(wrong_schema["reason"], "unsupported_workstream_schema_version")


    def test_verified_workstream_with_pending_tests_is_blocked(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        payload = {
            "schema_version": 1, "workstream": "engine_identity_registry",
            "generated_at_utc": "2026-12-04T11:00:00Z", "status": "VERIFIED",
            "verified_coverage": {"identity_checks": True}, "blockers": [],
            "test_commands": ["pytest"], "test_results": {"status": "PENDING"},
            "owned_paths": ["src/identity.py"], "limitations": [],
        }
        result = inspect_workstream_report(
            "engine_identity_registry", "identity.json", payload, None, now, 72)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "verified_report_tests_not_all_passed")

    def test_unknown_workstream_status_is_invalid(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        payload = {
            "schema_version": 1, "workstream": "engine_identity_registry",
            "generated_at_utc": "2026-12-04T11:00:00Z", "status": "MAYBE",
            "verified_coverage": {"identity_checks": True}, "blockers": [],
            "test_commands": ["pytest"], "test_results": {"status": "PASSED"},
            "owned_paths": ["src/identity.py"], "limitations": [],
        }
        result = inspect_workstream_report(
            "engine_identity_registry", "identity.json", payload, None, now, 72)
        self.assertEqual(result["status"], "invalid")
        self.assertEqual(result["reason"], "unknown_workstream_report_status")

    def test_verified_workstream_requires_nonempty_coverage(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        payload = {
            "schema_version": 1, "workstream": "engine_identity_registry",
            "generated_at_utc": "2026-12-04T11:00:00Z", "status": "VERIFIED",
            "verified_coverage": {}, "blockers": [],
            "test_commands": ["pytest"], "test_results": {"status": "PASSED"},
            "owned_paths": ["src/identity.py"], "limitations": [],
        }
        result = inspect_workstream_report(
            "engine_identity_registry", "identity.json", payload, None, now, 72)
        self.assertEqual(result["status"], "invalid")
        self.assertEqual(result["reason"], "empty_verified_coverage")

    def test_invalid_workstream_report_adds_readiness_blocker(self):
        reports = {k: {"status": "current"} for k in ("competition_readiness", "layer2_history_parity", "learning_governance", "provider_identity_parity", "engine_bridge")}
        workstreams = {f"workstream_{i}": {"status": "current"} for i in range(5)}
        workstreams["engine_identity_registry"] = {"status": "invalid"}
        result = assess(
            {"competition_readiness": {"competitions": [{"id": "c"}]},
             "layer2_history_parity": {"teams": [{"canonical_history_count": 10}]},
             "provider_identity_parity": {"providers": [{"provider": "x"}]}},
            reports, workstreams, None)
        self.assertIn("workstream_engine_identity_registry_invalid", result["blockers"])
        self.assertEqual(result["workstreams_current"], 5)

    def test_verified_workstream_report_is_current(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        payload = {
            "schema_version": 1, "workstream": "engine_identity_registry",
            "generated_at_utc": "2026-12-04T11:00:00Z", "status": "VERIFIED",
            "verified_coverage": {"tests": True}, "blockers": [],
            "test_commands": ["pytest"], "test_results": {"status": "PASSED"},
            "owned_paths": ["src/identity.py"], "limitations": [],
        }
        result = inspect_workstream_report(
            "engine_identity_registry", "identity.json", payload, None, now, 72)
        self.assertEqual(result["status"], "current")

    def test_blocked_workstream_adds_readiness_blocker(self):
        reports = {k: {"status": "current"} for k in ("competition_readiness", "layer2_history_parity", "learning_governance", "provider_identity_parity", "engine_bridge")}
        workstreams = {f"workstream_{i}": {"status": "current"} for i in range(5)}
        workstreams["engine_identity_registry"] = {"status": "blocked"}
        result = assess(
            {"competition_readiness": {"competitions": [{"id": "c"}]},
             "layer2_history_parity": {"teams": [{"canonical_history_count": 10}]},
             "provider_identity_parity": {"providers": [{"provider": "x"}]}},
            reports, workstreams, None)
        self.assertIn("workstream_engine_identity_registry_blocked", result["blockers"])
        self.assertEqual(result["workstreams_current"], 5)

    def test_partial_workstream_remains_a_limitation_not_current(self):
        reports = {k: {"status": "current"} for k in ("competition_readiness", "layer2_history_parity", "learning_governance", "provider_identity_parity", "engine_bridge")}
        workstreams = {f"workstream_{i}": {"status": "current"} for i in range(5)}
        workstreams["engine_identity_registry"] = {"status": "partial"}
        result = assess(
            {"competition_readiness": {"competitions": [{"id": "c"}]},
             "layer2_history_parity": {"teams": [{"canonical_history_count": 10}]},
             "provider_identity_parity": {"providers": [{"provider": "x"}]}},
            reports, workstreams, None)
        self.assertIn("workstream_engine_identity_registry_partial", result["limitations"])
        self.assertEqual(result["workstreams_current"], 5)

    def test_missing_fixture_never_returns_ready(self):
        reports = {k: {"status": "current"} for k in ("competition_readiness", "layer2_history_parity", "learning_governance", "provider_identity_parity", "engine_bridge")}
        workstreams = {str(i): {"status": "current"} for i in range(6)}
        result = assess(
            {"competition_readiness": {"competitions": [{"id": "c"}]}, "layer2_history_parity": {"teams": [{"canonical_history_count": 10}]}, "provider_identity_parity": {"providers": [{"provider": "x"}]}},
            reports, workstreams, None)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("fixture_specific_evidence_not_supplied", result["blockers"])

    def test_missing_required_history_and_tactics_block(self):
        reports = {k: {"status": "current"} for k in ("competition_readiness", "layer2_history_parity", "learning_governance", "provider_identity_parity", "engine_bridge")}
        workstreams = {str(i): {"status": "current"} for i in range(6)}
        fixture = {
            "fixture": {"canonical_fixture_id": "f", "competition_id": "c", "season_id": "s", "status": "scheduled", "kickoff_utc": "2099-01-01T00:00:00Z"},
            "teams": {"home": {"completed_matches": []}, "away": {"completed_matches": []}},
            "engine_gate": {"prediction_ready": False, "blockers": ["no_gate"]},
            "app_contract": {"compatible": False, "read_only": True},
        }
        result = assess({"competition_readiness": {"competitions": [{"id": "c"}]}, "layer2_history_parity": {"teams": [{"canonical_history_count": 10}]}, "provider_identity_parity": {"providers": [{"provider": "x"}]}}, reports, workstreams, fixture)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("engine_fixture_gate_not_ready", result["blockers"])

    def test_six_workstreams_all_current(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        reports = {k: {"status": "current"} for k in ("competition_readiness", "layer2_history_parity", "learning_governance", "provider_identity_parity", "engine_bridge")}
        # Six workstreams, all current
        workstreams = {f"workstream_{i}": {"status": "current"} for i in range(6)}
        
        result = assess(
            {"competition_readiness": {"competitions": [{"id": "c"}]}, "layer2_history_parity": {"teams": [{"canonical_history_count": 10}]}, "provider_identity_parity": {"providers": [{"provider": "x"}]}},
            reports, workstreams, None)
        
        self.assertEqual(result["workstreams_total"], 6)
        self.assertEqual(result["workstreams_current"], 6)

    def test_six_workstreams_with_mixed_status(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        reports = {k: {"status": "current"} for k in ("competition_readiness", "layer2_history_parity", "learning_governance", "provider_identity_parity", "engine_bridge")}
        # Five current, one engine_identity_registry with BLOCKED status
        workstreams = {f"workstream_{i}": {"status": "current"} for i in range(5)}
        workstreams["engine_identity_registry"] = {"status": "blocked"}
        
        result = assess(
            {"competition_readiness": {"competitions": [{"id": "c"}]}, "layer2_history_parity": {"teams": [{"canonical_history_count": 10}]}, "provider_identity_parity": {"providers": [{"provider": "x"}]}},
            reports, workstreams, None)
        
        self.assertEqual(result["workstreams_total"], 6)
        self.assertEqual(result["workstreams_current"], 5)
        self.assertIn("workstream_engine_identity_registry_blocked", result["blockers"])

    def test_six_workstreams_with_partial_status(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        reports = {k: {"status": "current"} for k in ("competition_readiness", "layer2_history_parity", "learning_governance", "provider_identity_parity", "engine_bridge")}
        # Five current, one engine_identity_registry with PARTIAL status
        workstreams = {f"workstream_{i}": {"status": "current"} for i in range(5)}
        workstreams["engine_identity_registry"] = {"status": "partial"}
        
        result = assess(
            {"competition_readiness": {"competitions": [{"id": "c"}]}, "layer2_history_parity": {"teams": [{"canonical_history_count": 10}]}, "provider_identity_parity": {"providers": [{"provider": "x"}]}},
            reports, workstreams, None)
        
        self.assertEqual(result["workstreams_total"], 6)
        self.assertEqual(result["workstreams_current"], 5)
        self.assertIn("workstream_engine_identity_registry_partial", result["limitations"])

if __name__ == "__main__":
    unittest.main()
