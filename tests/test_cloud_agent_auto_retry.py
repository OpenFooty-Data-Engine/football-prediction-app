from pathlib import Path
import re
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
        self.assertIn('run.name === "Cloud AI Agent - bounded PR proposal"', self.source)
        self.assertIn('run.name === "Agent Role - Lineup QA Helper"', self.source)
        self.assertIn('run.path === ".github/workflows/agent-lineup-qa.yml"', self.source)
        self.assertIn('run.event === "workflow_run"', self.source)
        self.assertIn('["issue_comment", "workflow_dispatch"].includes(run.event)', self.source)
        self.assertIn('run.path !== expectedWorkflow', self.source)

    def test_lineup_qa_helper_is_in_the_bounded_retry_allowlist(self):
        self.assertIn('"Agent Role - Lineup QA Helper"', self.source)
        inspector = (
            Path(__file__).resolve().parents[1]
            / "scripts"
            / "retry_quota_detection.py"
        ).read_text(encoding="utf-8")
        self.assertIn('"Review exact tested PR SHA"', inspector)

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
        self.assertIn("python -m scripts.retry_quota_detection", self.source)
        self.assertIn("steps.quota.outputs.exhausted != 'true'", self.source)
        self.assertIn("steps.quota.outputs.retryable == 'true'", self.source)
        inspector = (
            Path(__file__).resolve().parents[1]
            / "scripts"
            / "retry_quota_detection.py"
        ).read_text(encoding="utf-8")
        self.assertIn("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED", inspector)
        self.assertIn("CLOUDFLARE_MANUAL_DIAGNOSIS_REQUIRED", inspector)

    def test_checkout_precedes_repository_module_import(self):
        match = re.search(r"uses: actions/checkout@v\d+", self.source)
        self.assertIsNotNone(match)
        checkout = match.start()
        inspector = self.source.index("run: python -m scripts.retry_quota_detection")
        self.assertLess(checkout, inspector)
        self.assertIn("persist-credentials: false", self.source)


    def test_retries_only_correctable_pre_publication_stages(self):
        inspector = (
            Path(__file__).resolve().parents[1]
            / "scripts"
            / "retry_quota_detection.py"
        ).read_text(encoding="utf-8")
        for step in (
            "Generate bounded patch proposal",
            "Apply only exact approved target paths",
            "Run fixed offline test profile",
        ):
            self.assertIn(step, inspector)
        self.assertNotIn("Wait for PR checks and merge only eligible changes", inspector)
        self.assertIn("steps.quota.outputs.retryable == 'true'", self.source)

    def test_rerun_collects_previous_attempt_failure_context_before_model_call(self):
        main_workflow = (
            Path(__file__).resolve().parents[1]
            / ".github"
            / "workflows"
            / "cloud-ai-agent-pr-only.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("actions: read", main_workflow)
        self.assertIn("Collect previous attempt failure context for corrective retries", main_workflow)
        self.assertIn("github.run_attempt > 1", main_workflow)
        self.assertIn("AGENT_RETRY_CONTEXT_PATH", main_workflow)
        self.assertLess(
            main_workflow.index("Collect previous attempt failure context for corrective retries"),
            main_workflow.index("Generate bounded patch proposal"),
        )


    def test_lineup_qa_rerun_collects_failure_context_before_review(self):
        lineup_workflow = (
            Path(__file__).resolve().parents[1]
            / ".github"
            / "workflows"
            / "agent-lineup-qa.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("actions: read", lineup_workflow)
        self.assertIn("Collect previous attempt failure context for corrective retries", lineup_workflow)
        self.assertIn("AGENT_RETRY_CONTEXT_PATH", lineup_workflow)
        self.assertLess(
            lineup_workflow.index("Collect previous attempt failure context for corrective retries"),
            lineup_workflow.index("Review exact tested PR SHA"),
        )
        context_loader = (
            Path(__file__).resolve().parents[1]
            / "scripts"
            / "fetch_agent_retry_context.py"
        ).read_text(encoding="utf-8")
        self.assertIn(".github/workflows/agent-lineup-qa.yml", context_loader)
        self.assertIn("Read-only lineup QA", context_loader)
        self.assertIn("Review exact tested PR SHA", context_loader)

    def test_confirms_github_created_the_retry(self):
        self.assertIn("retryResult.status !== 201", self.source)
        self.assertIn("rerun-failed-jobs", self.source)


if __name__ == "__main__":
    unittest.main()


class CloudAgentRetryLogRedirectTests(unittest.TestCase):
    def test_cross_host_signed_log_redirect_drops_api_credentials(self):
        from email.message import Message
        from urllib.request import Request

        from scripts.retry_run_logs import _StripCrossHostAuthorization

        request = Request(
            "https://api.github.com/repos/example/repo/actions/jobs/1/logs",
            headers={
                "Authorization": "Bearer do-not-forward",
                "Proxy-Authorization": "Basic do-not-forward",
            },
        )
        redirected = _StripCrossHostAuthorization().redirect_request(
            request,
            None,
            302,
            "Found",
            Message(),
            "https://signed-blob.example.net/job-logs.zip",
        )

        self.assertIsNotNone(redirected)
        remaining_headers = {
            key.casefold()
            for collection in (redirected.headers, redirected.unredirected_hdrs)
            for key in collection
        }
        self.assertNotIn("authorization", remaining_headers)
        self.assertNotIn("proxy-authorization", remaining_headers)

    def test_same_host_redirect_keeps_api_authentication(self):
        from email.message import Message
        from urllib.request import Request

        from scripts.retry_run_logs import _StripCrossHostAuthorization

        request = Request(
            "https://api.github.com/repos/example/repo/actions/jobs/1/logs",
            headers={"Authorization": "Bearer retained"},
        )
        redirected = _StripCrossHostAuthorization().redirect_request(
            request,
            None,
            302,
            "Found",
            Message(),
            "https://api.github.com/repos/example/repo/actions/jobs/1/logs/",
        )

        self.assertIsNotNone(redirected)
        self.assertEqual(redirected.get_header("Authorization"), "Bearer retained")

    def test_retry_workflow_uses_safe_redirect_handler_for_log_downloads(self):
        inspector = (
            Path(__file__).resolve().parents[1]
            / "scripts"
            / "retry_quota_detection.py"
        ).read_text(encoding="utf-8")
        self.assertIn("from scripts.retry_run_logs import safe_urlopen", inspector)
        self.assertIn("with safe_urlopen(request, timeout=45) as response:", inspector)
        self.assertNotIn("with urllib.request.urlopen(request, timeout=45) as response:", inspector)
