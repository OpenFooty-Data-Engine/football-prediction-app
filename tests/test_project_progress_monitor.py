import unittest

from scripts.project_progress_monitor import (
    ENGINE_REPO, APP_REPO, fingerprint, latest_monitor_fingerprint, render_report,
)


class ProjectProgressMonitorTests(unittest.TestCase):
    def test_monitors_both_repositories(self):
        self.assertEqual(APP_REPO, "OpenFooty-Data-Engine/football-prediction-app")
        self.assertEqual(ENGINE_REPO, "OpenFooty-Data-Engine/OpenFooty-Data-Engine")

    def test_fingerprint_is_stable_and_changes_with_evidence(self):
        snapshot = [{"repo": APP_REPO, "runs": [], "prs": []}]
        self.assertEqual(fingerprint(snapshot), fingerprint(snapshot))
        self.assertNotEqual(fingerprint(snapshot), fingerprint([{"repo": APP_REPO, "runs": [{"id": 1}], "prs": []}]))

    def test_deduplication_reads_latest_monitor_comment(self):
        comments = [
            {"body": "<!-- openfooty-progress-monitor --><!-- fingerprint:1111111111111111 -->"},
            {"body": "<!-- openfooty-progress-monitor --><!-- fingerprint:2222222222222222 -->"},
        ]
        self.assertEqual(latest_monitor_fingerprint(comments), "2222222222222222")

    def test_report_uses_observed_workflow_status_and_does_not_infer_missing_roles(self):
        snapshot = {"repo": APP_REPO, "runs": [
            {"id": 1, "name": "Cloud AI Agent - bounded PR proposal", "status": "completed", "conclusion": "success", "url": "https://example.test/engineering", "created_at": "2026-12-03T08:00:00Z"},
            {"id": 2, "name": "Agent Role - Independent Auditor", "status": "in_progress", "conclusion": None, "url": "https://example.test/auditor", "created_at": "2026-12-03T08:01:00Z"},
        ], "prs": []}
        report = render_report([snapshot], "a" * 16)
        self.assertIn("completed / success", report)
        self.assertIn("in_progress", report)
        self.assertIn("not observed yet", report)
        self.assertIn("cannot approve or merge", report)


if __name__ == "__main__":
    unittest.main()
