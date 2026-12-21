"""The deployment verification must read the readiness artifact, not just HTTP."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

WORKFLOW = (
    Path(__file__).resolve().parents[1]
    / ".github"
    / "workflows"
    / "streamlit-deployment-verification.yml"
).read_text(encoding="utf-8")


class DeploymentVerificationWorkflowTests(unittest.TestCase):
    def test_reads_both_operational_artifacts(self):
        self.assertIn("reports/deployment_readiness/latest.json", WORKFLOW)
        self.assertIn("reports/streamlit_runtime_logs/latest.json", WORKFLOW)

    def test_uses_the_combined_classifier(self):
        self.assertIn("combine_probe_and_readiness", WORKFLOW)
        self.assertIn("classify_probe_response", WORKFLOW)
        self.assertIn("from deployment_health_probe import", WORKFLOW)

    def test_checks_out_the_classifier_without_installing_packages(self):
        self.assertRegex(WORKFLOW, r"actions/checkout@v\d+")
        self.assertNotIn("pip install", WORKFLOW)

    def test_readiness_age_is_configurable(self):
        self.assertIn("READINESS_MAX_AGE_MINUTES", WORKFLOW)
        self.assertIn("vars.READINESS_MAX_AGE_MINUTES", WORKFLOW)

    def test_stays_read_only_and_adds_no_secrets(self):
        self.assertIn("permissions:\n  contents: read", WORKFLOW)
        self.assertNotIn("secrets.", WORKFLOW)

    def test_fails_only_when_the_app_is_demonstrably_broken(self):
        self.assertIn('if health in ("degraded", "unreachable")', WORKFLOW)
        self.assertIn("raise SystemExit", WORKFLOW)

    def test_publishes_resource_metrics_to_the_step_summary(self):
        for key in ("rss_mb", "uptime_seconds", "python_version", "streamlit_version"):
            self.assertIn(key, WORKFLOW)
        self.assertIn("GITHUB_STEP_SUMMARY", WORKFLOW)

    def test_keeps_the_no_redirect_probe(self):
        self.assertIn("NoRedirect", WORKFLOW)
        self.assertIn("_stcore/health", WORKFLOW)

    def test_does_not_follow_redirects_or_treat_them_as_healthy(self):
        self.assertNotRegex(WORKFLOW, r"follow_redirects\s*=\s*True")
        self.assertIn('"healthy", "protected_reachable"', WORKFLOW)


if __name__ == "__main__":
    unittest.main()
