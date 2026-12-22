"""The verification workflow must fail closed and delegate to one verifier.

Health proves a process answers. The workflow's job is to establish that the
answering process serves the expected commit, and to fail when it cannot.

Assertions intentionally superseded when the classifier was replaced:

* "classifies as ``running``/``degraded``/``reachable_unverified``/``unreachable``"
  and "``reachable_unverified`` exits 0 with a note": a reachable host running an
  older commit used to pass. It is now a failure unless the commit matches, so
  the workflow fails closed instead of publishing a classification.
* "publishes the readiness artifact status and age, and the runtime error log
  comparison, in the summary": those described the heartbeat path as the
  decision. They are replaced by the build identity comparison.
* "combines the probe with both artifacts via ``combine_probe_and_readiness``":
  the workflow no longer calls the classifier at all.

What was not dropped is the resource-metrics reporting: it is restored as a
separate, always-running step that reads the committed heartbeat, publishes RSS,
peak RSS, uptime, CPU, Python, Streamlit and platform, and never influences the
release decision.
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


    def test_it_publishes_resource_metrics_without_gating_the_release(self):
        # The regression this covers: the fail-closed rewrite dropped the
        # summary's resource-metrics section entirely.
        self.assertIn("Publish resource metrics", self.text)
        self.assertIn("--metrics-summary", self.text)
        self.assertIn("GITHUB_STEP_SUMMARY", self.text)
        self.assertIn("reports/deployment_readiness/latest.json", self.text)
        self.assertIn("READINESS_MAX_AGE_MINUTES", self.text)

    def test_the_metrics_step_runs_even_when_the_release_fails(self):
        metrics_step = self.text.split("Publish resource metrics", 1)[1]
        self.assertIn("if: always()", metrics_step)
        self.assertIn("continue-on-error: true", metrics_step)

    def test_the_metrics_step_cannot_fail_the_job(self):
        metrics_step = self.text.split("Publish resource metrics", 1)[1]
        self.assertNotIn("SystemExit", metrics_step)
        self.assertNotIn("release_verified", metrics_step)

    def test_release_verification_never_needs_the_telemetry_token(self):
        # Missing telemetry must be reported as unavailable, never as a pass,
        # so no step may require GITHUB_REPORT_TOKEN to decide the release.
        self.assertNotIn("GITHUB_REPORT_TOKEN", self.text)
        decide_step = self.text.split("name: Decide", 1)[1].split("Publish resource metrics", 1)[0]
        self.assertNotIn("reports/deployment_readiness", decide_step)

    def test_the_metrics_step_reads_a_committed_file_not_a_secret(self):
        metrics_step = self.text.split("Publish resource metrics", 1)[1]
        self.assertNotIn("secrets.", metrics_step)
        self.assertNotIn("Authorization", metrics_step)

if __name__ == "__main__":
    unittest.main()
