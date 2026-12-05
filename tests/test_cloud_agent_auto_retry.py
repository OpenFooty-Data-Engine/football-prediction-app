from pathlib import Path
import unittest
WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "cloud-agent-auto-retry.yml"
class CloudAgentAutoRetryWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.source = WORKFLOW.read_text(encoding="utf-8")
    def test_uses_supported_failed_jobs_rest_endpoint(self):
        self.assertIn('"POST /repos/{owner}/{repo}/actions/runs/{run_id}/rerun-failed-jobs"', self.source)
    def test_retry_is_bounded_to_three_attempts(self):
        self.assertIn("github.event.workflow_run.run_attempt < 3", self.source)
    def test_revalidates_exact_run_identity_before_retry(self):
        for guard in ["current.id !== run.id", "current.run_attempt !== run.run_attempt"]:
            self.assertIn(guard, self.source)
if __name__ == "__main__": unittest.main()
