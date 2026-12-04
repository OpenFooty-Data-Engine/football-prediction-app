import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.prediction_readiness_agent.checkpoints import CheckpointManager
from scripts.prediction_readiness_agent.conflicts import ConflictDetector
from scripts.prediction_readiness_agent.evidence import inspect_report, parse_time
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

if __name__ == "__main__":
    unittest.main()
