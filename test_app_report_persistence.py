import unittest
from unittest.mock import patch

from app_report_persistence import ledger_signature, upload_report_once, upload_reports_once_parallel


class FakeStreamlit:
    def __init__(self):
        self.session_state = {}


class AppReportPersistenceTests(unittest.TestCase):
    def test_ledger_signature_is_order_independent_for_mapping_keys(self):
        self.assertEqual(ledger_signature([{"b": 2, "a": 1}]), ledger_signature([{"a": 1, "b": 2}]))

    def test_upload_report_once_deduplicates_identical_reruns(self):
        st = FakeStreamlit()
        with patch("app_report_persistence.upload_report_to_github", return_value={"saved": True}) as upload:
            first = upload_report_once(st, "audit", {"count": 1})
            second = upload_report_once(st, "audit", {"count": 1})
        self.assertEqual(first, {"saved": True})
        self.assertIsNone(second)
        upload.assert_called_once()

    def test_parallel_upload_helper_preserves_sequential_result_contract_and_deduplication(self):
        st = FakeStreamlit()
        with patch("app_report_persistence.upload_report_to_github", side_effect=[{"name": "a"}, {"name": "b"}]) as upload:
            first = upload_reports_once_parallel(st, {"a": {"v": 1}, "b": {"v": 2}})
            second = upload_reports_once_parallel(st, {"a": {"v": 1}, "b": {"v": 2}})
        self.assertEqual(first, {"a": {"name": "a"}, "b": {"name": "b"}})
        self.assertEqual(second, {"a": None, "b": None})
        self.assertEqual(upload.call_count, 2)


if __name__ == "__main__":
    unittest.main()
