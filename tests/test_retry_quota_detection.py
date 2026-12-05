"""Regression tests for bounded cloud-agent retry quota detection."""
import io
import json
import os
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from scripts.retry_quota_detection import contains_quota_exhaustion, inspect_run, inspect_run_details, main


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return self.payload


def log_archive(log_text):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("agent-job.txt", log_text)
    return buffer.getvalue()



class RetryQuotaDetectionTests(unittest.TestCase):
    def test_explicit_account_quota_marker_suppresses_retry(self):
        self.assertTrue(contains_quota_exhaustion("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED"))

    def test_manual_diagnosis_marker_suppresses_retry(self):
        self.assertTrue(contains_quota_exhaustion("CLOUDFLARE_MANUAL_DIAGNOSIS_REQUIRED"))

    def test_detects_gemini_and_nvidia_account_quota_messages_case_insensitively(self):
        for message in (
            "Gemini account quota exhausted (HTTP 429)",
            "You exceeded your current quota",
            "quota exceeded for metric: generativelanguage.googleapis.com",
            "NVIDIA API quota exhausted",
            "INSUFFICIENT_QUOTA",
        ):
            with self.subTest(message=message):
                self.assertTrue(contains_quota_exhaustion(message))

    def test_unrelated_failure_does_not_get_misclassified_as_quota(self):
        self.assertFalse(contains_quota_exhaustion("ModuleNotFoundError: No module named 'scripts'"))

    def test_empty_log_does_not_get_misclassified_as_quota(self):
        self.assertFalse(contains_quota_exhaustion(""))

    def test_inspect_run_reads_failed_agent_job_and_detects_quota_marker(self):
        jobs = {
            "jobs": [{
                "id": 42,
                "conclusion": "failure",
                "steps": [{
                    "name": "Generate bounded patch proposal",
                    "conclusion": "failure",
                }],
            }]
        }
        with patch(
            "scripts.retry_quota_detection.safe_urlopen",
            side_effect=[
                FakeResponse(json.dumps(jobs).encode()),
                FakeResponse(log_archive("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED")),
            ],
        ):
            self.assertTrue(inspect_run("owner/repo", "123", "test-token"))

    def test_inspect_run_suppresses_retry_for_gemini_quota_exhaustion(self):
        jobs = {"jobs": [{
            "id": 42,
            "conclusion": "failure",
            "steps": [{
                "name": "Generate bounded patch proposal",
                "conclusion": "failure",
            }],
        }]}
        with patch(
            "scripts.retry_quota_detection.safe_urlopen",
            side_effect=[
                FakeResponse(json.dumps(jobs).encode()),
                FakeResponse(log_archive(
                    "Gemini account quota exhausted: You exceeded your current quota"
                )),
            ],
        ):
            result = inspect_run_details("owner/repo", "123", "test-token")
        self.assertTrue(result["exhausted"])
        self.assertFalse(result["retryable"])

    def test_test_failure_remains_retryable_when_primary_quota_warning_preceded_fallback_success(self):
        jobs = {"jobs": [{
            "id": 42,
            "conclusion": "failure",
            "steps": [{
                "name": "Run fixed offline test profile",
                "conclusion": "failure",
            }],
        }]}
        with patch(
            "scripts.retry_quota_detection.safe_urlopen",
            side_effect=[FakeResponse(json.dumps(jobs).encode())],
        ) as opener:
            result = inspect_run_details("owner/repo", "123", "test-token")
        self.assertFalse(result["exhausted"])
        self.assertTrue(result["retryable"])
        self.assertEqual(result["failed_steps"], ["Run fixed offline test profile"])
        # The quota marker from an earlier successful model fallback is not
        # relevant to a later test failure, so no job-log download is needed.
        self.assertEqual(opener.call_count, 1)

    def test_inspect_run_does_not_misclassify_unrelated_agent_failure_as_quota(self):
        jobs = {
            "jobs": [{
                "id": 42,
                "conclusion": "failure",
                "steps": [{
                    "name": "Review exact tested PR SHA",
                    "conclusion": "failure",
                }],
            }]
        }
        with patch(
            "scripts.retry_quota_detection.safe_urlopen",
            side_effect=[
                FakeResponse(json.dumps(jobs).encode()),
                FakeResponse(log_archive("ModuleNotFoundError: No module named 'scripts'")),
            ],
        ):
            self.assertFalse(inspect_run("owner/repo", "123", "test-token"))


    def test_inspect_run_scans_plain_text_log_response_without_crashing(self):
        jobs = {
            "jobs": [{
                "id": 42,
                "conclusion": "failure",
                "steps": [{
                    "name": "Generate bounded patch proposal",
                    "conclusion": "failure",
                }],
            }]
        }
        with patch(
            "scripts.retry_quota_detection.safe_urlopen",
            side_effect=[
                FakeResponse(json.dumps(jobs).encode()),
                FakeResponse(b"GitHub log transport diagnostic: no quota marker"),
            ],
        ):
            self.assertFalse(inspect_run("owner/repo", "123", "test-token"))

    def test_inspect_run_detects_quota_marker_in_plain_text_log_response(self):
        jobs = {
            "jobs": [{
                "id": 42,
                "conclusion": "failure",
                "steps": [{
                    "name": "Generate bounded patch proposal",
                    "conclusion": "failure",
                }],
            }]
        }
        with patch(
            "scripts.retry_quota_detection.safe_urlopen",
            side_effect=[
                FakeResponse(json.dumps(jobs).encode()),
                FakeResponse(b"CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED"),
            ],
        ):
            self.assertTrue(inspect_run("owner/repo", "123", "test-token"))


    def test_offline_test_profile_failure_is_retryable(self):
        jobs = {"jobs": [{
            "id": 42,
            "conclusion": "failure",
            "steps": [{"name": "Run fixed offline test profile", "conclusion": "failure"}],
        }]}
        with patch(
            "scripts.retry_quota_detection.safe_urlopen",
            side_effect=[
                FakeResponse(json.dumps(jobs).encode()),
                FakeResponse(log_archive("AssertionError: expected value did not match")),
            ],
        ):
            result = inspect_run_details("owner/repo", "123", "test-token")
        self.assertFalse(result["exhausted"])
        self.assertTrue(result["retryable"])
        self.assertIn("Run fixed offline test profile", result["failed_steps"])

    def test_post_publication_merge_failure_is_not_retryable(self):
        jobs = {"jobs": [{
            "id": 42,
            "conclusion": "failure",
            "steps": [{"name": "Wait for PR checks and merge only eligible changes", "conclusion": "failure"}],
        }]}
        with patch(
            "scripts.retry_quota_detection.safe_urlopen",
            side_effect=[FakeResponse(json.dumps(jobs).encode())],
        ):
            result = inspect_run_details("owner/repo", "123", "test-token")
        self.assertFalse(result["exhausted"])
        self.assertFalse(result["retryable"])
        self.assertEqual(result["failed_steps"], [])

    def test_quota_marker_suppresses_retryable_flag(self):
        jobs = {"jobs": [{
            "id": 42,
            "conclusion": "failure",
            "steps": [{"name": "Generate bounded patch proposal", "conclusion": "failure"}],
        }]}
        with patch(
            "scripts.retry_quota_detection.safe_urlopen",
            side_effect=[
                FakeResponse(json.dumps(jobs).encode()),
                FakeResponse(log_archive("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED")),
            ],
        ):
            result = inspect_run_details("owner/repo", "123", "test-token")
        self.assertTrue(result["exhausted"])
        self.assertFalse(result["retryable"])

    def test_main_writes_retryable_and_exhausted_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            output = os.path.join(temp, "github-output.txt")
            with patch.dict(os.environ, {
                "GITHUB_REPOSITORY": "owner/repo",
                "WORKFLOW_RUN_ID": "123",
                "GITHUB_TOKEN": "test-token",
                "GITHUB_OUTPUT": output,
            }), patch(
                "scripts.retry_quota_detection.inspect_run_details",
                return_value={"exhausted": False, "retryable": True,
                              "failed_steps": ["Run fixed offline test profile"]},
            ):
                self.assertEqual(main(), 0)
            value = open(output, encoding="utf-8").read()
        self.assertIn("exhausted=false", value)
        self.assertIn("retryable=true", value)
        self.assertIn("Run fixed offline test profile", value)

    def test_inspect_run_ignores_quota_marker_in_non_agent_job(self):
        jobs = {
            "jobs": [{
                "id": 42,
                "conclusion": "failure",
                "steps": [{
                    "name": "Run tests",
                    "conclusion": "failure",
                }],
            }]
        }
        with patch(
            "scripts.retry_quota_detection.safe_urlopen",
            side_effect=[FakeResponse(json.dumps(jobs).encode())],
        ):
            self.assertFalse(inspect_run("owner/repo", "123", "test-token"))


if __name__ == "__main__":
    unittest.main()
