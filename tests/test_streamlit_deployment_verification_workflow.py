"""The verification workflow must fail closed and delegate to one verifier.

Health proves a process answers. The workflow's job is to establish that the
answering process serves the expected commit, and to fail when it cannot.
"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "streamlit-deployment-verification.yml"
PRODUCTION = "https://openfooty-football-prediction-app.onrender.com"


class DeploymentVerificationWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_it_runs_the_shared_verifier(self):
        self.assertIn("python deployment_smoke_check.py", self.text)
        self.assertNotIn("classify_probe_response", self.text, "the workflow must not re-implement the probe")

    def test_it_verifies_the_expected_commit(self):
        self.assertIn("--expected-commit", self.text)
        self.assertIn("OPENFOOTY_EXPECTED_COMMIT", self.text)
        self.assertIn("workflow_run.head_sha", self.text)

    def test_it_fails_unless_the_release_is_verified(self):
        self.assertIn("release_verified", self.text)
        self.assertIn("raise SystemExit", self.text)
        self.assertIn("Release not verified", self.text)

    def test_it_uses_the_pinned_runtime(self):
        self.assertIn("python-version-file: .python-version", self.text)
        self.assertIn("requirements-dev.txt", self.text)

    def test_it_publishes_the_identity_by_opening_the_app_once(self):
        self.assertIn("steps.release.outputs.state == 'identity_missing'", self.text)
        self.assertIn("playwright", self.text)
        self.assertIn("continue-on-error: true", self.text)

    def test_it_names_the_production_origin_only_as_the_canonical_value(self):
        self.assertIn(PRODUCTION, self.text)
        self.assertNotIn(".streamlit.app", self.text)

    def test_it_does_not_report_a_green_run_as_a_deployment(self):
        self.assertIn("A reachable host is not a verified release", self.text)

    def test_it_never_references_a_secret(self):
        for forbidden in ("GITHUB_REPORT_TOKEN", "secrets.", "DATABASE_URL"):
            self.assertNotIn(forbidden, self.text)

    def test_it_stays_read_only(self):
        self.assertIn("permissions:\n  contents: read", self.text)
        self.assertNotIn("contents: write", self.text)


if __name__ == "__main__":
    unittest.main()
