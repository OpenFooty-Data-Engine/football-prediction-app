"""Tests for safe previous-attempt failure context retrieval."""
import unittest

from scripts.fetch_agent_retry_context import (
    EXPECTED_JOB,
    build_retry_context,
    summarize_failure,
    collect_previous_attempt_context,
)
from unittest.mock import patch


def valid_run(**overrides):
    value = {
        "id": 123,
        "name": "Cloud AI Agent - bounded PR proposal",
        "repository": {"full_name": "OpenFooty-Data-Engine/football-prediction-app"},
        "actor": {"login": "jacksonader003-ship-it"},
        "path": ".github/workflows/cloud-ai-agent-pr-only.yml",
        "head_branch": "main",
        "event": "issue_comment",
        "run_attempt": 2,
    }
    value.update(overrides)
    return value


def valid_lineup_run(**overrides):
    value = {
        "id": 123,
        "name": "Agent Role - Lineup QA Helper",
        "repository": {"full_name": "OpenFooty-Data-Engine/football-prediction-app"},
        "actor": {"login": "jacksonader003-ship-it"},
        "path": ".github/workflows/agent-lineup-qa.yml",
        "head_branch": "main",
        "event": "workflow_run",
        "run_attempt": 2,
    }
    value.update(overrides)
    return value


def lineup_failed_job():
    return {
        "id": 43,
        "name": "Read-only lineup QA",
        "conclusion": "failure",
        "steps": [{"name": "Review exact tested PR SHA", "conclusion": "failure"}],
    }


def failed_job(step_name="Run fixed offline test profile"):
    return {
        "id": 42,
        "name": EXPECTED_JOB,
        "conclusion": "failure",
        "steps": [{"name": step_name, "conclusion": "failure"}],
    }


class FetchAgentRetryContextTests(unittest.TestCase):
    def test_builds_context_from_previous_offline_test_failure(self):
        logs = "noise\nTraceback (most recent call last):\n  File test.py\nAssertionError: expected 3, got 2\n"
        result = build_retry_context(
            valid_run(), [failed_job()], {42: logs},
            "OpenFooty-Data-Engine/football-prediction-app", 123, 2,
        )
        self.assertIn("Previous attempt: 1", result)
        self.assertIn("Run fixed offline test profile", result)
        self.assertIn("AssertionError: expected 3, got 2", result)


    def test_collect_previous_attempt_context_uses_run_profile_for_failed_jobs(self):
        repo = "OpenFooty-Data-Engine/football-prediction-app"
        run = valid_run()
        jobs = {"jobs": [failed_job()]}
        with patch(
            "scripts.fetch_agent_retry_context._api_json",
            side_effect=[run, jobs],
        ) as api_json, patch(
            "scripts.fetch_agent_retry_context._api_bytes",
            return_value=b"bounded-log-archive",
        ) as api_bytes, patch(
            "scripts.fetch_agent_retry_context._decode_log_archive",
            return_value="AssertionError: expected 4, got 3",
        ):
            result = collect_previous_attempt_context(repo, 123, 2, "test-token")
        self.assertIn("AssertionError: expected 4, got 3", result)
        self.assertEqual(api_json.call_count, 2)
        api_bytes.assert_called_once_with(
            "https://api.github.com/repos/" + repo + "/actions/jobs/42/logs",
            "test-token",
        )

    def test_provider_specific_quota_messages_suppress_unchanged_retries(self):
        quota_logs = [
            "Gemini account quota exhausted (HTTP 429)",
            "You exceeded your current quota, please check your plan",
            "quota exceeded for metric: generativelanguage.googleapis.com",
            "NVIDIA API quota exhausted",
            "insufficient_quota",
        ]
        for log in quota_logs:
            with self.subTest(log=log):
                with self.assertRaisesRegex(RuntimeError, "quota/manual diagnosis"):
                    build_retry_context(
                        valid_run(), [failed_job("Generate bounded patch proposal")], {42: log},
                        "OpenFooty-Data-Engine/football-prediction-app", 123, 2,
                    )

    def test_builds_context_for_read_only_lineup_qa_retry(self):
        result = build_retry_context(
            valid_lineup_run(), [lineup_failed_job()],
            {43: "ModuleNotFoundError: No module named scripts.agent_roles"},
            "OpenFooty-Data-Engine/football-prediction-app", 123, 2,
        )
        self.assertIn("Previous attempt: 1", result)
        self.assertIn("Review exact tested PR SHA", result)
        self.assertIn("ModuleNotFoundError", result)

    def test_rejects_wrong_actor_repository_workflow_or_branch(self):
        invalid_runs = [
            valid_run(actor={"login": "someone-else"}),
            valid_run(repository={"full_name": "someone/else"}),
            valid_run(path=".github/workflows/other.yml"),
            valid_run(name="Other workflow"),
            valid_run(head_branch="feature"),
            valid_run(run_attempt=1),
        ]
        for run in invalid_runs:
            with self.subTest(run=run):
                with self.assertRaises(RuntimeError):
                    build_retry_context(
                        run, [failed_job()], {42: "AssertionError"},
                        "OpenFooty-Data-Engine/football-prediction-app", 123, 2,
                    )

    def test_refuses_post_publication_or_merge_stage_failure(self):
        with self.assertRaisesRegex(RuntimeError, "no failed retryable agent step"):
            build_retry_context(
                valid_run(),
                [failed_job("Wait for PR checks and merge only eligible changes")],
                {42: "AssertionError"},
                "OpenFooty-Data-Engine/football-prediction-app", 123, 2,
            )

    def test_refuses_quota_exhaustion_when_patch_generation_failed(self):
        with self.assertRaisesRegex(RuntimeError, "quota/manual diagnosis during patch generation"):
            build_retry_context(
                valid_run(), [failed_job("Generate bounded patch proposal")],
                {42: "CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED"},
                "OpenFooty-Data-Engine/football-prediction-app", 123, 2,
            )

    def test_test_failure_can_retry_despite_quota_warning_from_successful_fallback(self):
        result = build_retry_context(
            valid_run(), [failed_job("Run fixed offline test profile")],
            {42: "CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED: primary account exhausted; fallback succeeded.\nAssertionError: regression remains."},
            "OpenFooty-Data-Engine/football-prediction-app", 123, 2,
        )
        self.assertIn("AssertionError: regression remains", result)

    def test_failure_summary_redacts_credentials_and_stays_bounded(self):
        bearer_secret = "bearer-" + ("x" * 24)
        github_secret = "ghp_" + ("a" * 24)
        api_secret = "dummy" + "-key-value"
        model_secret = "sk-" + ("b" * 24)
        logs = (
            f"Authorization: Bearer {bearer_secret}\n"
            f"GITHUB_TOKEN={github_secret}\n"
            f"THIRD_PARTY_API_KEY={api_secret}\n"
            f"OPENAI_KEY={model_secret}\n"
            "Traceback (most recent call last):\n"
            "AssertionError: the test failed\n"
            + ("large-noise-line\n" * 500)
        )
        summary = summarize_failure(logs, ["Run fixed offline test profile"], 1)
        self.assertIn("AssertionError: the test failed", summary)
        self.assertNotIn(bearer_secret, summary)
        self.assertNotIn(github_secret, summary)
        self.assertNotIn(api_secret, summary)
        self.assertNotIn(model_secret, summary)
        self.assertLessEqual(len(summary), 12000)

    def test_refuses_attempts_beyond_three(self):
        with self.assertRaisesRegex(RuntimeError, "retry cap reached"):
            build_retry_context(
                valid_run(run_attempt=4), [failed_job()], {42: "AssertionError"},
                "OpenFooty-Data-Engine/football-prediction-app", 123, 4,
            )

    def test_missing_previous_failure_logs_are_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "logs are unavailable"):
            build_retry_context(
                valid_run(), [failed_job()], {},
                "OpenFooty-Data-Engine/football-prediction-app", 123, 2,
            )


if __name__ == "__main__":
    unittest.main()
