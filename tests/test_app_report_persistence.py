import unittest
from unittest.mock import patch

from app_report_persistence import (
    ReportPersistenceDisabled,
    ledger_signature,
    upload_report_once,
    upload_report_to_github,
    upload_reports_once_parallel,
)


class FakeStreamlit:
    def __init__(self, secrets=None):
        self.session_state = {}
        self.secrets = dict(secrets or {})


class AppReportPersistenceTests(unittest.TestCase):
    def test_an_absent_token_is_a_disabled_archive_not_a_failure(self):
        st = FakeStreamlit(secrets={})
        with self.assertRaises(ReportPersistenceDisabled):
            upload_report_to_github(st, "deployment_readiness", {"status": "ready"})

    def test_the_disabled_archive_stays_catchable_as_a_runtime_error(self):
        self.assertTrue(issubclass(ReportPersistenceDisabled, RuntimeError))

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


class _FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


class _FakeRequests:
    """Stands in for the module-level GitHub calls."""

    def __init__(self):
        self.puts = []

    def put(self, url, headers=None, json=None, timeout=None):
        self.puts.append(url)
        return _FakeResponse(201, {"content": {"html_url": url}, "commit": {"sha": "abc"}})

    def get(self, url, headers=None, timeout=None):
        return _FakeResponse(404)


class UploadReportToGithubTests(unittest.TestCase):
    def _upload(self, report_name):
        st = FakeStreamlit(secrets={"GITHUB_REPORT_TOKEN": "token"})
        fake = _FakeRequests()
        with patch("app_report_persistence.requests", fake), patch(
            "app_report_persistence.prune_report_archives"
        ) as prune:
            result = upload_report_to_github(st, report_name, {"value": 1})
        return result, prune, fake

    def test_pruned_report_names_trigger_retention_after_the_upload(self):
        result, prune, fake = self._upload("streamlit_runtime_logs")

        self.assertEqual(len(fake.puts), 2, "archive and latest must both be written")
        prune.assert_called_once()
        self.assertEqual(prune.call_args[0][2], "streamlit_runtime_logs")
        self.assertTrue(result["archive_path"].startswith("reports/streamlit_runtime_logs/archive/"))

    def test_evidence_reports_are_not_pruned(self):
        _, prune, _ = self._upload("fixture_history")

        prune.assert_not_called()


if __name__ == "__main__":
    unittest.main()
