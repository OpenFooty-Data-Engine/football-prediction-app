"""Deployment verification must target the Render origin and prove the host."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import deployment_smoke_check as smoke

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "streamlit-deployment-verification.yml"
PRODUCTION = "https://openfooty-football-prediction-app.onrender.com"
RETIRED = "https://football-prediction-app-keeycyggjqcdavewtugibm.streamlit.app"


class _Response:
    def __init__(self, status, body):
        self.status = status
        self._body = body.encode("utf-8")

    def read(self, _size=0):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class SmokeCheckDeploymentTests(unittest.TestCase):
    def test_the_report_never_claims_a_verified_deployment_without_a_host(self):
        self.assertFalse(self._report()["deployment_verified"])
        self.assertIsNone(self._report()["deployment_url"])

    def test_a_passing_import_check_says_it_is_not_a_deployment_check(self):
        self.assertIn("deployment_verified", self._report()["scope"])

    def test_the_production_origin_is_probed_and_verified(self):
        checks = []

        def opener(request, timeout=0):
            checks.append(request.full_url)
            return _Response(200, "ok")

        result = smoke.probe_deployment(PRODUCTION, opener=opener)

        self.assertEqual(result["status"], "pass")
        self.assertEqual(checks, [f"{PRODUCTION}/_stcore/health"])

    def test_a_retired_or_foreign_host_fails_instead_of_passing(self):
        for url in (RETIRED, "https://example.test", "http://openfooty-football-prediction-app.onrender.com"):
            result = smoke.probe_deployment(url, opener=lambda *a, **k: _Response(200, "ok"))
            self.assertEqual(result["status"], "fail", msg=url)
        self.assertEqual(
            smoke.probe_deployment(RETIRED)["error_type"], "UnexpectedDeploymentHost"
        )

    def test_an_unhealthy_answer_is_a_failure(self):
        result = smoke.probe_deployment(
            PRODUCTION, opener=lambda *a, **k: _Response(503, "unavailable")
        )
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["http_status"], 503)

    def test_origin_normalisation_ignores_a_trailing_slash_and_case(self):
        self.assertEqual(
            smoke.deployment_origin("https://OPENFOOTY-football-prediction-app.onrender.com/"),
            PRODUCTION,
        )
        self.assertEqual(smoke.deployment_origin(""), "")
        self.assertEqual(smoke.deployment_origin("ftp://example.test"), "")

    def _report(self):
        from contextlib import redirect_stdout
        from io import StringIO

        buffer = StringIO()
        with redirect_stdout(buffer):
            exit_code = smoke.main([])
        self.assertEqual(exit_code, 0, msg="the import smoke check itself must pass")
        return json.loads(buffer.getvalue())


class VerificationWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_the_default_target_is_the_render_service(self):
        self.assertIn(PRODUCTION, self.text)
        self.assertNotIn(RETIRED, self.text)

    def test_an_obsolete_streamlit_host_is_refused_by_the_verifier(self):
        # The origin rule lives in the module the workflow calls, so the YAML
        # cannot drift from it.
        import deployment_smoke_check as smoke

        with self.assertRaises(ValueError):
            smoke.resolve_expected_origin("https://openfooty-football-prediction.streamlit.app")
        self.assertIn("deployment_smoke_check.py", self.text)

    def test_the_deployed_commit_is_compared_with_the_expected_release(self):
        self.assertIn("--expected-commit", self.text)
        self.assertIn("release_verified", self.text)
        self.assertIn("Deployed commit", self.text)

    def test_the_signals_are_reported_separately(self):
        for signal in ("Release state", "Release verified", "Health endpoint answered"):
            self.assertIn(signal, self.text)


class RenderSettingsDocumentationTests(unittest.TestCase):
    """The documented Render settings must match what the code probes."""

    def test_the_documented_health_check_path_is_the_probed_one(self):
        import deployment_smoke_check as smoke

        source = (ROOT / "docs/DEPLOYMENT_AUTOMATION.md").read_text(encoding="utf-8")

        self.assertIn(f"`{smoke.HEALTH_PATH}`", source)
        self.assertIn(smoke.HEALTH_PATH, smoke.PRODUCTION_ORIGIN + smoke.HEALTH_PATH)

    def test_the_documented_environment_names_match_the_code(self):
        import database_connection as connection

        source = (ROOT / "docs/DEPLOYMENT_AUTOMATION.md").read_text(encoding="utf-8")

        self.assertIn(connection.READONLY_DATABASE_URL_ENV, source)
        self.assertIn(connection.PREDICTION_DATABASE_URL_ENV, source)
        self.assertIn("deliberately ignores", source)


class DocumentationMatchesImplementationTests(unittest.TestCase):
    """The deployment document must describe the behaviour the code has."""

    def setUp(self):
        self.source = (ROOT / "docs/DEPLOYMENT_AUTOMATION.md").read_text(encoding="utf-8")

    def test_every_release_state_is_documented(self):
        import deployment_smoke_check as smoke

        states = {
            value
            for name, value in vars(smoke).items()
            if name.startswith("RELEASE_") and isinstance(value, str)
        }

        self.assertTrue(states, "the verifier must define release states")
        for state in sorted(states):
            self.assertIn(state, self.source, f"{state} is undocumented")

    def test_the_document_offers_no_passing_unverified_state(self):
        # A state that passes without proving the commit is exactly what the
        # fail-closed verifier removed, so the document must not promise it.
        for obsolete in ("reachable_unverified", "warning, not a failure", "fails only when"):
            self.assertNotIn(obsolete, self.source)

    def test_the_document_names_the_build_identity_endpoint(self):
        import deployment_smoke_check as smoke

        self.assertIn(smoke.BUILD_IDENTITY_PATH, self.source)
        self.assertIn("RENDER_GIT_COMMIT", self.source)

    def test_the_document_and_the_inventory_agree_on_the_tables(self):
        inventory = (ROOT / "docs" / "PREDICTION_LAB_DATABASE_ACCESS.md").read_text(
            encoding="utf-8"
        )

        for table in (
            "prediction_ledger",
            "prediction_stages",
            "schema_migrations",
            "tipmaster_benchmark_records",
            "upcoming_fixture_staging",
        ):
            self.assertIn(table, self.source)
            self.assertIn(table, inventory)

    def test_the_document_documents_the_resource_metrics_block(self):
        import deployment_smoke_check as smoke

        self.assertIn("Resource metrics", self.source)
        self.assertIn(smoke.READINESS_ARTIFACT_PATH, self.source)
        for key in smoke.RESOURCE_METRIC_KEYS:
            self.assertIn(key, self.source, f"{key} is undocumented")
        self.assertIn("Unavailable", self.source)
        self.assertIn("never changes the release decision", self.source)

    def test_the_document_matches_the_workflow_decision(self):
        workflow = (
            ROOT / ".github" / "workflows" / "streamlit-deployment-verification.yml"
        ).read_text(encoding="utf-8")

        for shared in ("deployment_smoke_check", "release_verified", "build.json"):
            self.assertIn(shared, self.source, f"{shared} is missing from the document")
            self.assertIn(shared, workflow, f"{shared} is missing from the workflow")


if __name__ == "__main__":
    unittest.main()
