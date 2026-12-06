"""Regression tests for the Evidence Review exact-SHA auditor wait."""

import unittest
from unittest.mock import patch

from scripts.agent_roles import pr_review


class ResolveAuditConclusionTests(unittest.TestCase):
    @patch.object(pr_review, "api")
    @patch.object(pr_review.time, "sleep")
    @patch.object(pr_review.time, "monotonic", side_effect=[0.0, 1.0, 2.0])
    def test_python_tests_trigger_waits_for_auditor_check_to_complete(
        self, _monotonic, sleep, api
    ):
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
        )

        self.assertEqual(result, "success")
        self.assertEqual(api.call_count, 3)
        self.assertEqual(sleep.call_count, 2)
        self.assertIn("/commits/" + "a" * 40 + "/check-runs", api.call_args.args[1])

    @patch.object(pr_review, "api")
    @patch.object(pr_review.time, "sleep")
    @patch.object(pr_review.time, "monotonic", side_effect=[0.0, 1.0, 2.0])
    def test_missing_auditor_check_is_reported_only_after_deadline(
        self, _monotonic, sleep, api
    ):
        api.return_value = {"check_runs": []}

        result = pr_review.resolve_audit_conclusion(
            945,
            "b" * 40,
            "Python tests",
            "success",
            deadline=2.0,
        )

        self.assertEqual(result, "missing")
        self.assertEqual(api.call_count, 2)
        self.assertEqual(sleep.call_count, 2)

    def test_auditor_trigger_uses_its_completed_event_conclusion(self):
        with patch.object(pr_review, "api") as api:
            result = pr_review.resolve_audit_conclusion(
                945,
                "c" * 40,
                "Agent Role - Independent Auditor",
                "failure",
                deadline=10.0,
            )

        self.assertEqual(result, "failure")
        api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
