"""Tests for bounded discovery and validation of pull-request checks."""
import unittest

from scripts.cloud_agent.access_policy import parse_targets, requires_owner_signoff
from scripts.cloud_agent.auto_merge_pr import runs_pass, wait_for_runs


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class AutoMergeWorkflowWaitTests(unittest.TestCase):
    def test_missing_runs_are_pending_not_a_failure(self):
        self.assertFalse(runs_pass([]))

    def test_waits_for_delayed_workflow_appearance_and_success(self):
        clock = FakeClock()
        responses = iter([
            [],
            [{"status": "queued", "conclusion": None}],
            [{"status": "completed", "conclusion": "success"}],
        ])
        result = wait_for_runs(
            "token", "owner/repo", "a" * 40, 12,
            get_runs_fn=lambda: next(responses),
            monotonic_fn=clock.monotonic,
            sleep_fn=clock.sleep,
            max_wait_seconds=20,
            poll_seconds=5,
        )
        self.assertEqual(result[0]["conclusion"], "success")
        self.assertEqual(clock.now, 10)

    def test_no_workflows_after_timeout_stops_safely(self):
        clock = FakeClock()
        result = wait_for_runs(
            "token", "owner/repo", "a" * 40, 12,
            get_runs_fn=lambda: [],
            monotonic_fn=clock.monotonic,
            sleep_fn=clock.sleep,
            max_wait_seconds=10,
            poll_seconds=5,
        )
        self.assertIsNone(result)
        self.assertEqual(clock.now, 10)
        with self.assertRaisesRegex(RuntimeError, "No pull-request workflow runs appeared"):
            wait_for_runs(
                "token", "owner/repo", "a" * 40, 12,
                get_runs_fn=lambda: None,
                monotonic_fn=clock.monotonic,
                sleep_fn=clock.sleep,
                max_wait_seconds=10,
                poll_seconds=5,
            )

    def test_incomplete_workflows_after_timeout_returns_pending(self):
        clock = FakeClock()
        result = wait_for_runs(
            "token", "owner/repo", "a" * 40, 12,
            get_runs_fn=lambda: [{"status": "in_progress", "conclusion": None}],
            monotonic_fn=clock.monotonic,
            sleep_fn=clock.sleep,
            max_wait_seconds=10,
            poll_seconds=5,
        )
        self.assertIsNone(result)
        self.assertEqual(clock.now, 10)

    def test_failed_workflow_stops_immediately(self):
        with self.assertRaisesRegex(RuntimeError, "failed or was cancelled"):
            wait_for_runs(
                "token", "owner/repo", "a" * 40, 12,
                get_runs_fn=lambda: [
                    {"status": "completed", "conclusion": "failure"}
                ],
                monotonic_fn=lambda: 0,
                sleep_fn=lambda _: self.fail("must not sleep after a failed check"),
            )

    def test_all_successful_workflows_return_without_waiting(self):
        clock = FakeClock()
        runs = [{"status": "completed", "conclusion": "success"}]
        self.assertEqual(
            wait_for_runs(
                "token", "owner/repo", "a" * 40, 12,
                get_runs_fn=lambda: runs,
                monotonic_fn=clock.monotonic,
                sleep_fn=clock.sleep,
            ),
            runs,
        )
        self.assertEqual(clock.now, 0)

    def test_auto_merge_controller_is_allowed_only_with_owner_signoff(self):
        target = "scripts/cloud_agent/auto_merge_pr.py"
        self.assertEqual(parse_targets(target, "project"), [target])
        self.assertTrue(requires_owner_signoff([target]))


if __name__ == "__main__":
    unittest.main()
