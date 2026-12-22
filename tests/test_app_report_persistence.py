import os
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
    """Stands in for the GitHub Git Data API."""

    def __init__(self, patch_statuses=(200,), ref_status=200):
        self.posts = []
        self.patches = []
        self._patch_statuses = list(patch_statuses)
        self._ref_status = ref_status

    def get(self, url, headers=None, timeout=None):
        if "/git/ref/heads/" in url:
            return _FakeResponse(self._ref_status, {"object": {"sha": "head-sha"}})
        if "/git/commits/" in url:
            return _FakeResponse(200, {"tree": {"sha": "base-tree"}})
        return _FakeResponse(404)

    def post(self, url, headers=None, json=None, timeout=None):
        self.posts.append((url, json))
        if url.endswith("/git/blobs"):
            return _FakeResponse(201, {"sha": f"blob-{len(self.posts)}"})
        if url.endswith("/git/trees"):
            return _FakeResponse(201, {"sha": "new-tree"})
        if url.endswith("/git/commits"):
            return _FakeResponse(201, {"sha": "new-commit"})
        return _FakeResponse(404)

    def patch(self, url, headers=None, json=None, timeout=None):
        self.patches.append((url, json))
        status = self._patch_statuses.pop(0) if self._patch_statuses else 200
        return _FakeResponse(status, {})

    def tree_paths(self):
        for url, payload in self.posts:
            if url.endswith("/git/trees"):
                return [entry["path"] for entry in payload["tree"]]
        return []


class UploadReportToGithubTests(unittest.TestCase):
    def _upload(self, report_name, fake=None):
        st = FakeStreamlit(secrets={"GITHUB_REPORT_TOKEN": "token"})
        fake = fake or _FakeRequests()
        with patch("app_report_persistence.requests", fake), patch(
            "app_report_persistence.prune_report_archives"
        ) as prune:
            result = upload_report_to_github(st, report_name, {"value": 1})
        return result, prune, fake

    def test_pruned_report_names_trigger_retention_after_the_upload(self):
        result, prune, fake = self._upload("streamlit_runtime_logs")

        prune.assert_called_once()
        self.assertEqual(prune.call_args[0][2], "streamlit_runtime_logs")
        self.assertTrue(result["archive_path"].startswith("reports/streamlit_runtime_logs/archive/"))

    def test_evidence_reports_are_not_pruned(self):
        _, prune, _ = self._upload("fixture_history")

        prune.assert_not_called()

    def test_a_scheduled_report_family_is_pruned_without_being_listed(self):
        _, prune, _ = self._upload("prediction_performance")

        prune.assert_called_once()
        self.assertEqual(prune.call_args[0][2], "prediction_performance")

    def test_the_archive_and_the_latest_copy_land_in_one_commit(self):
        result, _, fake = self._upload("system_diagnostics")

        self.assertEqual(len(fake.patches), 1, "one commit, not one per file")
        self.assertEqual(result["commit_sha"], "new-commit")
        self.assertEqual(
            sorted(fake.tree_paths()),
            sorted([result["archive_path"], result["latest_path"]]),
        )

    def test_a_rejected_ref_update_is_retried_rather_than_forced(self):
        fake = _FakeRequests(patch_statuses=(422, 200))
        with patch("app_report_persistence.time.sleep"):
            result, _, fake = self._upload("system_diagnostics", fake=fake)

        self.assertEqual(result["commit_sha"], "new-commit")
        self.assertEqual(len(fake.patches), 2)
        self.assertTrue(all(payload["force"] is False for _, payload in fake.patches))

    def test_a_persistent_ref_rejection_is_reported(self):
        fake = _FakeRequests(patch_statuses=(422, 422, 422))
        with patch("app_report_persistence.time.sleep"):
            with self.assertRaises(RuntimeError):
                self._upload("system_diagnostics", fake=fake)

    def test_an_unreadable_ref_stops_before_writing_anything(self):
        fake = _FakeRequests(ref_status=500)
        with self.assertRaises(RuntimeError):
            self._upload("system_diagnostics", fake=fake)

        self.assertEqual(fake.posts, [])
        self.assertEqual(fake.patches, [])

    def test_the_returned_links_point_at_the_written_files(self):
        result, _, _ = self._upload("system_diagnostics")

        self.assertEqual(
            result["latest_url"],
            "https://github.com/OpenFooty-Data-Engine/football-prediction-app"
            "/blob/main/reports/system_diagnostics/latest.json",
        )


if __name__ == "__main__":
    unittest.main()


class ReportTokenTests(unittest.TestCase):
    """A container host supplies configuration as environment variables."""

    class _St:
        def __init__(self, secrets):
            self.secrets = secrets

    def test_the_environment_token_is_used_when_no_secret_is_configured(self):
        from app_report_persistence import report_persistence_enabled, report_token

        with patch.dict(os.environ, {"GITHUB_REPORT_TOKEN": "env-token"}, clear=False):
            st = self._St({})
            self.assertEqual(report_token(st), "env-token")
            self.assertTrue(report_persistence_enabled(st))

    def test_a_configured_secret_wins_over_the_environment(self):
        from app_report_persistence import report_token

        with patch.dict(os.environ, {"GITHUB_REPORT_TOKEN": "env-token"}, clear=False):
            self.assertEqual(
                report_token(self._St({"GITHUB_REPORT_TOKEN": "secret-token"})),
                "secret-token",
            )

    def test_no_token_anywhere_disables_archiving(self):
        from app_report_persistence import report_persistence_enabled

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GITHUB_REPORT_TOKEN", None)
            self.assertFalse(report_persistence_enabled(self._St({})))

    def test_an_unreadable_secrets_backend_still_falls_back(self):
        from app_report_persistence import report_token

        class _Broken:
            @property
            def secrets(self):
                raise RuntimeError("no secrets backend")

        with patch.dict(os.environ, {"GITHUB_REPORT_TOKEN": "env-token"}, clear=False):
            self.assertEqual(report_token(_Broken()), "env-token")
