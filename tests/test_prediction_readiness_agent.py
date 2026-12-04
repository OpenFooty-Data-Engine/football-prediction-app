import unittest
import os
import shutil
from scripts.prediction_readiness_agent.coordinator import AgentCoordinator
from scripts.prediction_readiness_agent.conflicts import ConflictDetector
from scripts.prediction_readiness_agent.readiness import ReadinessAggregator
from scripts.prediction_readiness_agent.checkpoints import CheckpointManager


class TestPredictionReadinessAgent(unittest.TestCase):
    def setUp(self):
        self.test_checkpoint = ".checkpoints/test_agent.json"

    def tearDown(self):
        if os.path.exists(".checkpoints"):
            shutil.rmtree(".checkpoints")

    def test_conflict_detector(self):
        detector = ConflictDetector()
        self.assertTrue(detector.has_conflicts(["scripts/cloud_agent/patch_agent.py"]))
        self.assertFalse(detector.has_conflicts(["scripts/prediction_readiness_agent/coordinator.py"]))

    def test_readiness_aggregator(self):
        aggregator = ReadinessAggregator()
        payload = {
            "teams": ["TeamA", "TeamB"],
            "freshness_hours": 12,
            "max_freshness_hours": 24
        }
        res = aggregator.assess(payload)
        self.assertEqual(res["status"], "prediction_ready")

        payload_stale = {
            "teams": ["TeamA"],
            "freshness_hours": 48,
            "max_freshness_hours": 24
        }
        res_stale = aggregator.assess(payload_stale)
        self.assertEqual(res_stale["status"], "not_ready")
        self.assertIn("insufficient_teams", res_stale["blockers"])
        self.assertIn("stale_evidence", res_stale["blockers"])

    def test_coordinator_execution(self):
        coordinator = AgentCoordinator(checkpoint_path=self.test_checkpoint)
        payload = {
            "teams": ["TeamA", "TeamB"],
            "freshness_hours": 5,
            "max_freshness_hours": 24,
            "changed_paths": ["scripts/prediction_readiness_agent/coordinator.py"]
        }
        result = coordinator.run_task("task_001", payload)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["readiness"]["status"], "prediction_ready")


if __name__ == "__main":
    unittest.main()
