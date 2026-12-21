"""Guardrail: football-provider collection belongs only in OpenFooty-Data-Engine."""

import unittest
from pathlib import Path

RETIRED_APP_WORKFLOWS = (
    ".github/workflows/upcoming-fixture-collection.yml",
    ".github/workflows/api-football-fixture-audit.yml",
    ".github/workflows/premier-league-roster-audit.yml",
    ".github/workflows/sportmonks-fa-cup-pagination-probe.yml",
    ".github/workflows/sportmonks-bundesliga-catalogue-audit.yml",
    ".github/workflows/crosswalk-after-catalogue-sync.yml",
    ".github/workflows/sportmonks-catalogue-sync.yml",
    ".github/workflows/independent-data-provider-refresh.yml",
    ".github/workflows/lab-controller.yml",
    ".github/workflows/priority-a-provider-observation-audit.yml",
    ".github/workflows/independent-provider-provenance-audit.yml",
    ".github/workflows/layer2-real-history-parity-audit.yml",
    ".github/workflows/read-only-live-crosswalk-audit.yml",
    ".github/workflows/canonical-link-parity-audit.yml",
    ".github/workflows/p12-app-canonical-scope-export.yml",
    ".github/workflows/openligadb-unscoped-scope-probe.yml",
    ".github/workflows/prediction-readiness-agent.yml",
    ".github/workflows/scheduled-tipmaster-refresh.yml",
    ".github/workflows/openfooty-app-identity-bridge-probe.yml",
)

DIRECT_PROVIDER_SECRETS = (
    "SPORTMONKS_API_TOKEN",
    "SPORTMONKS_API_KEY",
    "APISPORTS_API_KEY",
    "API_FOOTBALL_KEY",
    "API_NINJAS_API_KEY",
    "HIGHLIGHTLY_API_KEY",
    "FOOTBALL_DATA_API_KEY",
    "FOOTBALL_DATA_ORG_API_TOKEN",
    "BZZOIRO_API_TOKEN",
    "PROVIDER_DATABASE_URL",
)

DIRECT_PROVIDER_SECRET_PREFIXES = (
    "FREE_FIXTURE_",
    "TIPMASTER_",
)


class AppProviderWorkflowRetirementTests(unittest.TestCase):
    def test_app_owned_direct_provider_workflows_are_absent(self):
        root = Path(__file__).resolve().parents[1]
        for relative_path in RETIRED_APP_WORKFLOWS:
            with self.subTest(workflow=relative_path):
                self.assertFalse(
                    (root / relative_path).exists(),
                    f"{relative_path} must remain retired; provider collection belongs in OpenFooty-Data-Engine.",
                )

    def test_remaining_app_workflows_do_not_receive_direct_provider_credentials(self):
        root = Path(__file__).resolve().parents[1]
        workflow_dir = root / ".github" / "workflows"
        for workflow in workflow_dir.glob("*.yml"):
            source = workflow.read_text(encoding="utf-8")
            for secret in DIRECT_PROVIDER_SECRETS:
                with self.subTest(workflow=workflow.name, secret=secret):
                    self.assertNotIn(
                        secret,
                        source,
                        f"{workflow.name} must not receive direct football-provider credentials.",
                    )
            for prefix in DIRECT_PROVIDER_SECRET_PREFIXES:
                with self.subTest(workflow=workflow.name, prefix=prefix):
                    self.assertNotIn(
                        prefix,
                        source,
                        f"{workflow.name} must not receive direct football-provider credentials.",
                    )

    def test_readme_documents_only_the_neon_read_only_credential(self):
        root = Path(__file__).resolve().parents[1]
        readme = (root / "README.md").read_text(encoding="utf-8")
        for secret in DIRECT_PROVIDER_SECRETS:
            self.assertNotIn(secret, readme)
        self.assertNotIn("OPENFOOTY_GITHUB_TOKEN", readme)
        self.assertIn("OPENFOOTY_APP_READONLY_DATABASE_URL", readme)
        self.assertTrue((root / "docs" / "OPENFOOTY_ONLY_DATA_ARCHITECTURE.md").exists())


if __name__ == "__main__":
    unittest.main()
