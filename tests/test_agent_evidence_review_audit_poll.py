"""Regression tests for the Evidence Review exact-SHA auditor wait."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.agent_roles import pr_review


class FakeClock:
    def __init__(self, values):
        self.values = iter(values)
        self.sleeps = []

    def monotonic(self):
        return next(self.values)

    def sleep(self, seconds):
        self.sleeps.append(seconds)


class ResolveAuditConclusionTests(unittest.TestCase):
    @patch.object(pr_review, "api")
    def test_python_tests_trigger_waits_for_auditor_check_to_complete(self, api):
        clock = FakeClock([0.0, 1.0, 2.0])
        api.side_effect = [
            {"check_runs": []},
            {
                "check_runs": [
                    {
                        "name": "Read-only PR audit",
                        "status": "in_progress",
                        "conclusion": None,
                        "started_at": "2026-12-06T01:00:00Z",
                        "id": 10,
                    }
                ]
            },
            {
                "check_runs": [
                    {
                        "name": "Read-only PR audit",
                        "status": "completed",
                        "conclusion": "success",
                        "completed_at": "2026-12-06T01:01:00Z",
                        "id": 10,
                    }
                ]
            },
        ]

        result = pr_review.resolve_audit_conclusion(
            945,
            "a" * 40,
            "Python tests",
            "success",
            deadline=10.0,
            monotonic=clock.monotonic,
            sleep=clock.sleep,
        )

        self.assertEqual(result, "success")
        self.assertEqual(api.call_count, 3)
        self.assertEqual(clock.sleeps, [10, 10])
        self.assertIn("/commits/" + "a" * 40 + "/check-runs", api.call_args.args[1])

    @patch.object(pr_review, "api")
    def test_missing_auditor_check_is_reported_only_after_deadline(self, api):
        clock = FakeClock([0.0, 1.0, 2.0])
        api.return_value = {"check_runs": []}

        result = pr_review.resolve_audit_conclusion(
            945,
            "b" * 40,
            "Python tests",
            "success",
            deadline=2.0,
            monotonic=clock.monotonic,
            sleep=clock.sleep,
        )

        self.assertEqual(result, "missing")
        self.assertEqual(api.call_count, 2)
        self.assertEqual(clock.sleeps, [10, 10])

    @patch.object(pr_review, "paged")
    def test_branch_resolution_returns_current_open_same_repo_pr(self, paged):
        paged.return_value = [
            {
                "number": 945,
                "head": {"ref": "fix/evidence-review-auditor-trigger-race", "repo": {"full_name": pr_review.REPO}, "sha": "d" * 40},
                "base": {"ref": "main", "repo": {"full_name": pr_review.REPO}},
            },
            {
                "number": 946,
                "head": {"ref": "another-branch", "repo": {"full_name": pr_review.REPO}, "sha": "e" * 40},
                "base": {"ref": "main", "repo": {"full_name": pr_review.REPO}},
            },
        ]
        result = pr_review.resolve_open_pr_for_branch("fix/evidence-review-auditor-trigger-race")
        self.assertEqual(result["number"], 945)

    @patch.object(pr_review, "paged")
    def test_multiple_open_prs_for_branch_fail_closed(self, paged):
        branch = "duplicate-branch"
        paged.return_value = [
            {
                "number": 945,
                "head": {"ref": branch, "repo": {"full_name": pr_review.REPO}, "sha": "d" * 40},
                "base": {"ref": "main", "repo": {"full_name": pr_review.REPO}},
            },
            {
                "number": 946,
                "head": {"ref": branch, "repo": {"full_name": pr_review.REPO}, "sha": "e" * 40},
                "base": {"ref": "main", "repo": {"full_name": pr_review.REPO}},
            },
        ]
        with self.assertRaisesRegex(RuntimeError, "Multiple open same-repository PRs"):
            pr_review.resolve_open_pr_for_branch(branch)

    @patch.object(pr_review, "paged")
    def test_branch_resolution_skips_when_no_open_pr_remains(self, paged):
        paged.return_value = []
        self.assertIsNone(pr_review.resolve_open_pr_for_branch("old-closed-branch"))

    @patch.object(pr_review, "api")
    def test_stale_auditor_event_waits_for_current_head_auditor(self, api):
        clock = FakeClock([0.0, 1.0, 2.0])
        api.side_effect = [
            {"check_runs": [{"name": "Read-only PR audit", "status": "in_progress", "id": 11}]},
            {"check_runs": [{"name": "Read-only PR audit", "status": "completed", "conclusion": "success", "id": 11}]},
        ]
        result = pr_review.resolve_audit_conclusion(
            945, "f" * 40, "Agent Role - Independent Auditor", "failure",
            deadline=10.0, trigger_sha="a" * 40,
            monotonic=clock.monotonic, sleep=clock.sleep,
        )
        self.assertEqual(result, "success")
        self.assertEqual(api.call_count, 2)
        self.assertEqual(clock.sleeps, [10])

    def test_auditor_trigger_uses_its_completed_event_conclusion(self):
        with patch.object(pr_review, "api") as api:
            result = pr_review.resolve_audit_conclusion(
                945,
                "c" * 40,
                "Agent Role - Independent Auditor",
                "failure",
                deadline=10.0,
                trigger_sha="c" * 40,
            )

        self.assertEqual(result, "failure")
        api.assert_not_called()

    def test_evidence_main_exports_exact_reviewed_pr_and_sha(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "github-output.txt"
            environment = {
                "ROLE_MODE": "evidence",
                "HEAD_SHA": "a" * 40,
                "HEAD_BRANCH": "feature-branch",
                "PR_NUMBER": "",
                "GITHUB_OUTPUT": str(output),
                "TRIGGER_WORKFLOW": "Python tests",
                "AUDIT_CONCLUSION": "success",
            }
            current_pr = {"number": 945, "head": {"sha": "a" * 40}}
            with patch.dict(os.environ, environment, clear=False):
                with patch.object(pr_review, "resolve_open_pr_for_branch", return_value=current_pr):
                    with patch.object(pr_review, "evidence") as evidence:
                        pr_review.main()
            evidence.assert_called_once_with(
                945, "a" * 40, "Python tests", "success", trigger_sha="a" * 40
            )
            result = output.read_text(encoding="utf-8")
            self.assertEqual(result.splitlines(), ["head_sha=" + "a" * 40, "pr_number=945"])

    def test_evidence_main_skips_stale_workflow_event_after_pr_advances(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "github-output.txt"
            environment = {
                "ROLE_MODE": "evidence",
                "HEAD_SHA": "a" * 40,
                "HEAD_BRANCH": "feature-branch",
                "PR_NUMBER": "",
                "GITHUB_OUTPUT": str(output),
                "TRIGGER_WORKFLOW": "Agent Role - Independent Auditor",
                "AUDIT_CONCLUSION": "success",
            }
            current_pr = {"number": 945, "head": {"sha": "b" * 40}}
            with patch.dict(os.environ, environment, clear=False):
                with patch.object(pr_review, "resolve_open_pr_for_branch", return_value=current_pr):
                    with patch.object(pr_review, "evidence") as evidence:
                        pr_review.main()
            evidence.assert_not_called()
            self.assertFalse(output.exists())

    def test_evidence_main_without_open_pr_exports_no_handoff(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "github-output.txt"
            environment = {
                "ROLE_MODE": "evidence",
                "HEAD_SHA": "a" * 40,
                "HEAD_BRANCH": "closed-branch",
                "PR_NUMBER": "",
                "GITHUB_OUTPUT": str(output),
            }
            with patch.dict(os.environ, environment, clear=False):
                with patch.object(pr_review, "resolve_open_pr_for_branch", return_value=None):
                    pr_review.main()
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
