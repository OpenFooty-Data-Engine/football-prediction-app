"""Regression tests for bounded cloud-agent retry quota detection."""
import unittest

from scripts.retry_quota_detection import contains_quota_exhaustion


class RetryQuotaDetectionTests(unittest.TestCase):
    def test_explicit_account_quota_marker_suppresses_retry(self):
        self.assertTrue(contains_quota_exhaustion("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED"))

    def test_manual_diagnosis_marker_suppresses_retry(self):
        self.assertTrue(contains_quota_exhaustion("CLOUDFLARE_MANUAL_DIAGNOSIS_REQUIRED"))

    def test_unrelated_failure_does_not_get_misclassified_as_quota(self):
        self.assertFalse(contains_quota_exhaustion("ModuleNotFoundError: No module named 'scripts'"))

    def test_empty_log_does_not_get_misclassified_as_quota(self):
        self.assertFalse(contains_quota_exhaustion(""))


if __name__ == "__main__":
    unittest.main()
