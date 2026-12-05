import unittest
from scripts.retry_quota_detection import contains_quota_exhaustion, extract_failure
class RetryQuotaDetectionTests(unittest.TestCase):
    def test_quota_markers(self):
        self.assertTrue(contains_quota_exhaustion("CLOUDFLARE_ACCOUNT_QUOTA_EXHAUSTED"))
    def test_failure_summary_extraction(self):
        logs = "random text\nFAILED_STEP: Generate bounded patch proposal\nmore text"
        self.assertEqual(extract_failure(logs), "Generate bounded patch proposal")
    def test_no_failure_summary_found(self):
        self.assertIsNone(extract_failure("no marker here"))
if __name__ == "__main__": unittest.main()
