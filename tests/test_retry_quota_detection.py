"""Regression tests for bounded cloud-agent retry quota detection."""
import io
import json
import unittest
import zipfile
from unittest.mock import patch

from scripts.retry_quota_detection import contains_quota_exhaustion, inspect_run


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

    def test_unrelated_failure_does_not_get_misclassified_as_quota(self):
        self.assertFalse(contains_quota_exhaustion("ModuleNotFoundError: No module named 'scripts'"))

    def test_empty_log_does_not_get_misclassified_as_quota(self):
        self.assertFalse(contains_quota_exhaustion(""))

    def test_inspect_run_reads_failed_agent_job_and_detects_quota_marker(self):
        jobs = {
            "jobs": [{
                "id": 42,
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

    def test_inspect_run_does_not_misclassify_unrelated_agent_failure_as_quota(self):
        jobs = {
            "jobs": [{
                "id": 42,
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

    def test_inspect_run_ignores_quota_marker_in_non_agent_job(self):
        jobs = {
            "jobs": [{
                "id": 42,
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
