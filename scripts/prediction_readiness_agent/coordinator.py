"""Coordinator module for the Prediction Readiness Agent."""

import json
import time
import logging
from typing import Dict, Any, List, Optional

from scripts.prediction_readiness_agent.checkpoints import CheckpointManager
from scripts.prediction_readiness_agent.conflicts import ConflictDetector
from scripts.prediction_readiness_agent.readiness import ReadinessAggregator
from scripts.prediction_readiness_agent.reporting import ReportGenerator

logger = logging.getLogger(__name__)


class AgentCoordinator:
    def __init__(self, checkpoint_path: str = ".checkpoints/readiness_agent.json"):
        self.checkpoint_manager = CheckpointManager(checkpoint_path)
        self.conflict_detector = ConflictDetector()
        self.readiness_aggregator = ReadinessAggregator()
        self.report_generator = ReportGenerator()

    def run_task(self, task_id: str, payload: Dict[str, Any], max_retries: int = 3, backoff_factor: float = 1.0) -> Dict[str, Any]:
        checkpoint = self.checkpoint_manager.load()
        if checkpoint.get("task_id") == task_id and checkpoint.get("status") == "completed":
            return checkpoint.get("result", {})

        attempts = 0
        last_error = None

        while attempts < max_retries:
            try:
                attempts += 1
                # Check conflicts before proceeding
                if self.conflict_detector.has_conflicts(payload.get("changed_paths", [])):
                    raise ValueError("Changed path conflict detected.")

                # Evaluate readiness evidence
                readiness_result = self.readiness_aggregator.assess(payload)
                
                # Generate report
                report = self.report_generator.generate(task_id, readiness_result)

                result = {
                    "task_id": task_id,
                    "attempts": attempts,
                    "readiness": readiness_result,
                    "report": report,
                    "status": "completed"
                }

                self.checkpoint_manager.save({
                    "task_id": task_id,
                    "status": "completed",
                    "result": result
                })
                return result
            except Exception as e:
                last_error = str(e)
                sleep_time = backoff_factor * (2 ** (attempts - 1))
                time.sleep(sleep_time)

        failed_result = {
            "task_id": task_id,
            "attempts": attempts,
            "status": "failed",
            "error": last_error
        }
        self.checkpoint_manager.save({
            "task_id": task_id,
            "status": "failed",
            "result": failed_result
        })
        return failed_result
