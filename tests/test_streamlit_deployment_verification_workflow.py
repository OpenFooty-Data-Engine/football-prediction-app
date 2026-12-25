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
from unittest import mock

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

    def test_it_names_the_production_origin_only_as_the_canonical_value(self):
        self.assertIn(PRODUCTION, self.text)
        self.assertNotIn(".streamlit.app", self.text)

    def test_it_never_opens_the_app_to_publish_the_identity(self):
        # start_server.py publishes the identity before Streamlit starts, so a
        # browser session is not part of verification any more. The regression
        # this covers: a cold deployment failed the release decision until
        # something opened a page.
        self.assertNotIn("playwright", self.text)
        self.assertNotIn("wait_for_timeout", self.text)
        self.assertNotIn("identity_missing'", self.text)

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
    def _step_block(self, name):
        """Slice one workflow step out of the YAML text without a YAML parser."""
        marker = f"      - name: {name}\n"
        self.assertIn(marker, self.text)
        block = self.text.split(marker, 1)[1]
        return block.split("\n      - name: ", 1)[0]

    def _commands_in(self):
        """Every step body that invokes the verifier, as token lists."""
        commands = []
        for chunk in self.text.split("\n      - name: ")[1:]:
            block = chunk.split("\n      - name: ", 1)[0]
            if "deployment_smoke_check.py" not in block:
                continue
            tokens = block.replace("\\", " ").split()
            commands.append(tokens[tokens.index("deployment_smoke_check.py") + 1:])
        return commands

    def test_every_flag_the_workflow_passes_exists_in_the_cli(self):
        # A renamed flag only surfaces when the workflow runs, so the parser is
        # the authority for the commands that invoke the verifier.
        import deployment_smoke_check as smoke

        known = {option for action in smoke.build_parser()._actions for option in action.option_strings}
        used = {
            token.strip('"')
            for command in self._commands_in()
            for token in command
            if token.startswith("--")
        }
        self.assertTrue(used, "no step invokes the verifier with flags")
        self.assertEqual(sorted(used - known), [], "the workflow passes an unknown flag")

    def test_the_metrics_step_command_runs_as_written(self):
        import json
        import os
        import tempfile
        from datetime import UTC, datetime
        from pathlib import Path as Pathlib

        import deployment_smoke_check as smoke

        command = self._step_block("Publish resource metrics").replace("\\", " ").split()
        tokens = [token.strip('"') for token in command[command.index("deployment_smoke_check.py") + 1:]]

        with tempfile.TemporaryDirectory() as directory:
            heartbeat = Pathlib(directory) / "latest.json"
            heartbeat.write_text(
                json.dumps(
                    {
                        "status": "ready",
                        "generated_at_utc": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                        "build": {"commit": "a" * 40},
                        "resource_metrics": {
                            "rss_mb": 1.0,
                            "max_rss_mb": 2.0,
                            "platform": "Linux",
                        },
                    }
                ),
                encoding="utf-8",
            )
            summary = Pathlib(directory) / "summary.md"
            argv = [
                str(heartbeat)
                if token.endswith("/latest.json")
                else "180"
                if token.startswith("${READINESS_MAX_AGE_MINUTES")
                else str(summary)
                if token == "$GITHUB_STEP_SUMMARY"
                else token
                for token in tokens
            ]
            with mock.patch.dict(os.environ, {"READINESS_MAX_AGE_MINUTES": ""}):
                code = smoke.main(argv)
            block = summary.read_text(encoding="utf-8")

        self.assertEqual(code, 0)
        self.assertIn("RSS (MB)", block)
        self.assertIn("Peak RSS (MB)", block)


if __name__ == "__main__":
    unittest.main()
