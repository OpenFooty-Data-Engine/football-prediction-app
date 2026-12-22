"""Guard the security workflow: every requirement file is audited."""
from __future__ import annotations

import unittest
from pathlib import Path

WORKFLOW = (
    Path(__file__).resolve().parent.parent / ".github" / "workflows" / "security-scan.yml"
)


class SecurityScanWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_runtime_and_development_requirements_are_both_audited(self):
        self.assertIn(
            "python -m pip_audit -r requirements.txt -r requirements-dev.txt", self.text
        )

    def test_the_audit_still_runs_on_a_schedule_and_on_pull_requests(self):
        self.assertIn("pull_request", self.text)
        self.assertIn("schedule", self.text)

    def test_the_workflow_stays_read_only(self):
        self.assertIn("permissions:\n  contents: read", self.text)


if __name__ == "__main__":
    unittest.main()
