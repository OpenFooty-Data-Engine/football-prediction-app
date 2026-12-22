"""Tests for bounded report-archive retention."""
from __future__ import annotations

import importlib.util
import os
import unittest
from pathlib import Path
from unittest import mock

from report_retention import (
    EVIDENCE_REPORTS,
    prune_report_archives,
    select_expired_archives,
    should_prune,
)


def _stamp(index: int) -> str:
    return f"202612{index:02d}T000000000000Z.json"


class SelectExpiredArchivesTests(unittest.TestCase):
    def test_keeps_the_newest_archives(self):
        names = [_stamp(day) for day in range(1, 11)]

        expired = select_expired_archives(names, keep=4, max_deletions=100)

        self.assertEqual(expired, names[:6])

    def test_caps_deletions_per_run(self):
        names = [_stamp(day) for day in range(1, 11)]

        expired = select_expired_archives(names, keep=1, max_deletions=3)

        self.assertEqual(expired, names[:3])

    def test_ignores_files_that_are_not_timestamped_archives(self):
        names = [_stamp(1), "latest.json", "notes.txt", ".gitkeep"]

        expired = select_expired_archives(names, keep=0, max_deletions=10)

        self.assertEqual(expired, [_stamp(1)])

    def test_nothing_expires_below_the_limit(self):
        names = [_stamp(day) for day in range(1, 4)]

        self.assertEqual(select_expired_archives(names, keep=50), [])


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or []

    def json(self):
        return self._payload


class FakeHttp:
    def __init__(self, listing_status=200, delete_status=200):
        self.listing_status = listing_status
        self.delete_status = delete_status
        self.deleted_paths = []

    def get(self, url, **kwargs):
        entries = [
            {"name": _stamp(day), "type": "file", "sha": f"sha-{day}"}
            for day in range(1, 8)
        ]
        return FakeResponse(self.listing_status, entries)

    def delete(self, url, **kwargs):
        self.deleted_paths.append(url)
        return FakeResponse(self.delete_status)


class PruneReportArchivesTests(unittest.TestCase):
    def test_deletes_the_oldest_entries_only(self):
        http = FakeHttp()

        result = prune_report_archives(
            "owner/repo", {}, "streamlit_runtime_logs", keep=5, max_deletions=2, http=http
        )

        self.assertEqual(result["status"], 200)
        self.assertEqual(len(result["deleted"]), 2)
        self.assertEqual(len(http.deleted_paths), 2)
        self.assertTrue(http.deleted_paths[0].endswith(_stamp(1)))
        self.assertEqual(result["errors"], [])

    def test_missing_directory_is_not_an_error(self):
        http = FakeHttp(listing_status=404)

        result = prune_report_archives("owner/repo", {}, "streamlit_runtime_logs", http=http)

        self.assertEqual(result["status"], 404)
        self.assertEqual(result["deleted"], [])
        self.assertEqual(http.deleted_paths, [])

    def test_already_deleted_archive_is_treated_as_removed(self):
        http = FakeHttp(delete_status=404)

        result = prune_report_archives(
            "owner/repo", {}, "streamlit_runtime_logs", keep=5, max_deletions=1, http=http
        )

        self.assertEqual(result["deleted"], [_stamp(1)])
        self.assertEqual(result["errors"], [])

    def test_failed_delete_is_reported_not_raised(self):
        http = FakeHttp(delete_status=500)

        result = prune_report_archives(
            "owner/repo", {}, "streamlit_runtime_logs", keep=5, max_deletions=1, http=http
        )

        self.assertEqual(result["deleted"], [])
        self.assertEqual(result["errors"], [f"{_stamp(1)}: HTTP 500"])


if __name__ == "__main__":
    unittest.main()


def _load_prune_script():
    path = Path(__file__).parents[1] / "scripts" / "prune_runtime_logs.py"
    spec = importlib.util.spec_from_file_location("prune_runtime_logs", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RetentionPolicyTests(unittest.TestCase):
    def test_a_scheduled_report_family_is_a_rolling_window(self):
        # prediction_performance reached 587 archives while retention covered
        # only two hand-listed families.
        self.assertTrue(should_prune("prediction_performance"))
        self.assertTrue(should_prune("system_diagnostics"))

    def test_declared_evidence_families_are_never_pruned(self):
        for name in EVIDENCE_REPORTS:
            self.assertFalse(should_prune(name), msg=name)

    def test_the_operator_script_accepts_any_family(self):
        module = _load_prune_script()
        listing = {f"2026010{day}T000000000000Z.json": f"sha-{day}" for day in range(1, 4)}
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "token"}), mock.patch.object(
            module, "list_report_archives", return_value=(listing, 200)
        ):
            code = module.main(["--report", "prediction_performance", "--keep", "1"])

        self.assertEqual(code, 0)


class PruneScriptTests(unittest.TestCase):
    def test_missing_token_refuses_to_run(self):
        module = _load_prune_script()
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(module.main([]), 2)

    def test_dry_run_lists_without_deleting(self):
        module = _load_prune_script()
        listing = {
            "20260101T000000000000Z.json": "sha-1",
            "20260102T000000000000Z.json": "sha-2",
        }
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "token"}), mock.patch.object(
            module, "list_report_archives", return_value=(listing, 200)
        ), mock.patch.object(
            module,
            "prune_report_archives",
            side_effect=AssertionError("dry run must not delete"),
        ):
            self.assertEqual(module.main(["--keep", "1"]), 0)

    def test_apply_delegates_to_the_pruner(self):
        module = _load_prune_script()
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "token"}), mock.patch.object(
            module,
            "prune_report_archives",
            return_value={"deleted": ["old.json"], "errors": [], "status": 200},
        ) as pruner:
            self.assertEqual(module.main(["--apply", "--max-deletions", "5"]), 0)
        pruner.assert_called_once()
        self.assertEqual(pruner.call_args.kwargs["max_deletions"], 5)


if __name__ == "__main__":
    unittest.main()
