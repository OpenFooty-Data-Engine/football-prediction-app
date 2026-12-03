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

    def test_report_does_not_claim_three_roles_are_operational(self):
        report = render_report([{"repo": APP_REPO, "runs": [], "prs": []}], "a" * 16)
        self.assertIn("not yet proven as a separately dispatchable", report)
        self.assertIn("cannot approve, sign off, or merge", report)


if __name__ == "__main__":
    unittest.main()
