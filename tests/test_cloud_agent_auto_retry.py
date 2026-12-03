from pathlib import Path
import unittest


WORKFLOW = (
    Path(__file__).resolve().parents[1]
    / ".github"
    / "workflows"
    / "cloud-agent-auto-retry.yml"
)


class CloudAgentAutoRetryWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = WORKFLOW.read_text(encoding="utf-8")

    def test_uses_supported_failed_jobs_rest_endpoint(self):
        self.assertIn(
            '"POST /repos/{owner}/{repo}/actions/runs/{run_id}/rerun-failed-jobs"',
            self.source,
        )
        self.assertNotIn("reRunFailedJobs", self.source)

    def test_retry_is_bounded_to_three_attempts(self):
        self.assertIn("github.event.workflow_run.run_attempt < 3", self.source)
        self.assertIn("run.run_attempt >= 3", self.source)

    def test_only_failed_or_timed_out_agent_runs_are_eligible(self):
        self.assertIn('retryable = ["failure", "timed_out"]', self.source)
        self.assertIn('run.name !== "Cloud AI Agent - bounded PR proposal"', self.source)
        self.assertIn('run.path !== expectedWorkflow', self.source)
        self.assertIn('["issue_comment", "workflow_dispatch"].includes(run.event)', self.source)

    def test_revalidates_exact_run_identity_before_retry(self):
        for guard in (
            "current.id !== run.id",
            "current.repository?.full_name !== expectedRepo",
            "current.path !== expectedWorkflow",
            "current.name !== run.name",
            'current.head_branch !== "main"',
            "current.head_sha !== run.head_sha",
            "current.event !== run.event",
            "current.run_attempt !== run.run_attempt",
            'current.actor?.login !== "jacksonader003-ship-it"',
        ):
            with self.subTest(guard=guard):
                self.assertIn(guard, self.source)


    def test_auditor_script_bootstraps_repository_root(self):
        auditor = (
            Path(__file__).resolve().parents[1]
            / "scripts"
            / "agent_roles"
            / "pr_review.py"
        ).read_text(encoding="utf-8")
        self.assertIn("Path(__file__).resolve().parents[2]", auditor)
        self.assertIn("sys.path.insert(0, str(ROOT))", auditor)


    def test_detects_explicit_workers_ai_quota_marker_before_retry(self):
        self.assertIn("Detect Workers AI daily quota exhaustion before retry", self.source)
        self.assertIn("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED", self.source)
        self.assertIn("CLOUDFLARE_MANUAL_DIAGNOSIS_REQUIRED", self.source)
        self.assertIn("steps.quota.outputs.exhausted != 'true'", self.source)

    def test_confirms_github_created_the_retry(self):
        self.assertIn("retryResult.status !== 201", self.source)
        self.assertIn("rerun-failed-jobs", self.source)


if __name__ == "__main__":
    unittest.main()
