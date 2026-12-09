import unittest

from scripts.agent_roles.merge_eligible_pr import (
    GateError,
    select_latest_successful_auditor_run,
)


class AuditorRunSelectionTests(unittest.TestCase):
    SHA = "a" * 40
    REPO = "OpenFooty-Data-Engine/football-prediction-app"

    def test_multiple_successful_same_sha_runs_select_latest(self):
        runs = [
            {
                "id": 10,
                "event": "pull_request",
                "head_sha": self.SHA,
                "status": "completed",
                "conclusion": "success",
                "head_repository": {"full_name": self.REPO},
                "created_at": "2026-12-05T10:00:00Z",
            },
            {
                "id": 11,
                "event": "pull_request",
                "head_sha": self.SHA,
                "status": "completed",
                "conclusion": "success",
                "head_repository": {"full_name": self.REPO},
                "created_at": "2026-12-05T10:01:00Z",
            },
            {
                "id": 12,
                "event": "pull_request",
                "head_sha": self.SHA,
                "status": "completed",
                "conclusion": "failure",
                "head_repository": {"full_name": self.REPO},
                "created_at": "2026-12-05T10:02:00Z",
            },
            {
                "id": 13,
                "event": "schedule",
                "head_sha": self.SHA,
                "status": "completed",
                "conclusion": "success",
                "head_repository": {"full_name": self.REPO},
                "created_at": "2026-12-05T10:03:00Z",
            },
        ]

        selected = select_latest_successful_auditor_run(runs, self.SHA, self.REPO)

        self.assertEqual(selected["id"], 13)

    def test_wrong_sha_repository_or_event_and_failed_runs_are_rejected(self):
        runs = [
            {
                "id": 20,
                "event": "pull_request",
                "head_sha": self.SHA,
                "status": "completed",
                "conclusion": "failure",
                "head_repository": {"full_name": self.REPO},
            },
            {
                "id": 21,
                "event": "pull_request",
                "head_sha": "b" * 40,
                "status": "completed",
                "conclusion": "success",
                "head_repository": {"full_name": self.REPO},
            },
            {
                "id": 22,
                "event": "pull_request",
                "head_sha": self.SHA,
                "status": "completed",
                "conclusion": "success",
                "head_repository": {"full_name": "other/repo"},
            },
            {
                "id": 23,
                "event": "workflow_run",
                "head_sha": self.SHA,
                "status": "completed",
                "conclusion": "success",
                "head_repository": {"full_name": self.REPO},
            },
        ]

        with self.assertRaises(GateError):
            select_latest_successful_auditor_run(runs, self.SHA, self.REPO)


if __name__ == "__main__":
    unittest.main()
