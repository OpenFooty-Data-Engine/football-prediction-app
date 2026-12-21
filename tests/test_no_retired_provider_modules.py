"""Guard against reintroducing retired football-provider code or credentials."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

RETIRED_ROOT_GLOBS = (
    "sportmonks*.py",
    "api_football*.py",
    "api_ninjas*.py",
    "highlightly*.py",
    "livescore*.py",
    "openscores*.py",
    "bzzoiro*.py",
    "football_data_org*.py",
    "openligadb*.py",
    "free_fixture_*.py",
    "provider_*.py",
    "independent_provider_*.py",
    "data_layer2*.py",
    "layer2_*.py",
    "multi_source_*.py",
    "upcoming_fixture_*.py",
    "temporary_fixture_*.py",
    "canonical_*.py",
    "football_repository*.py",
    "competition_crosswalk*.py",
    "competition_registry*.py",
    "competition_readiness*.py",
    "competition_candidate_engine_reconciliation*.py",
    "league_coverage*.py",
    "historical_coverage*.py",
    "sync_prediction_results*.py",
    "system_diagnostics*.py",
    "integration_smoke_check*.py",
    "source_reliability*.py",
    "app_canonical_scope_export*.py",
    "canonical_link_parity_audit*.py",
    "layer2_real_history_parity_audit*.py",
    "openfooty_client*.py",
    "openfooty_picker_ui*.py",
    "standard_prediction_gate*.py",
    "prediction_readiness*.py",
    "tactical_evidence*.py",
    "availability.py",
    "tipmaster*.py",
    "priority_a_*.py",
)

RETIRED_IMPORT_PREFIXES = (
    "sportmonks",
    "api_football",
    "api_ninjas",
    "highlightly",
    "livescore",
    "openscores",
    "bzzoiro",
    "football_data_org",
    "openligadb",
    "free_fixture_",
    "provider_",
    "independent_provider_",
    "data_layer2",
    "layer2_",
    "multi_source_reconciliation",
    "upcoming_fixture_",
    "temporary_fixture_",
    "canonical_",
    "football_repository",
    "competition_crosswalk",
    "competition_registry",
    "competition_readiness",
    "competition_candidate_engine_reconciliation",
    "league_coverage",
    "historical_coverage",
    "sync_prediction_results",
    "system_diagnostics",
    "integration_smoke_check",
    "source_reliability",
    "app_canonical_scope_export",
    "canonical_link_parity_audit",
    "layer2_real_history_parity_audit",
    "openfooty_client",
    "openfooty_picker_ui",
    "standard_prediction_gate",
    "prediction_readiness",
    "tactical_evidence",
    "tipmaster",
    "priority_a_",
)

RETIRED_IMPORT_EXACT = {"availability"}

PROVIDER_SECRETS = (
    "PROVIDER_DATABASE_URL",
    "SPORTMONKS_",
    "API_FOOTBALL_",
    "API_NINJAS_",
    "HIGHLIGHTLY_",
    "FOOTBALL_DATA_",
    "BZZOIRO_",
    "FREE_FIXTURE_",
    "TIPMASTER_",
)


def is_retired_module(name: str) -> bool:
    return name in RETIRED_IMPORT_EXACT or any(
        name == prefix or name.startswith(prefix + "_")
        for prefix in RETIRED_IMPORT_PREFIXES
    )


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            modules.add(node.module.split(".")[0])
    return modules


class RetiredProviderModuleTests(unittest.TestCase):
    def test_retired_provider_files_are_absent(self):
        for pattern in RETIRED_ROOT_GLOBS:
            with self.subTest(pattern=pattern):
                self.assertEqual(sorted(ROOT.glob(pattern)), [])

    def test_no_remaining_source_imports_a_retired_provider(self):
        offenders: list[str] = []
        for path in sorted(ROOT.rglob("*.py")):
            if ".venv" in path.parts or "__pycache__" in path.parts:
                continue
            retired = sorted(
                name for name in imported_modules(path) if is_retired_module(name)
            )
            if retired:
                offenders.append(f"{path.relative_to(ROOT)}: {retired}")
        self.assertEqual(offenders, [])

    def test_remaining_workflows_have_no_provider_credentials(self):
        offenders: list[str] = []
        for workflow in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            source = workflow.read_text(encoding="utf-8")
            found = [secret for secret in PROVIDER_SECRETS if secret in source]
            if found:
                offenders.append(f"{workflow.name}: {found}")
        self.assertEqual(offenders, [])

    def test_deployment_smoke_check_uses_only_kept_modules(self):
        import deployment_smoke_check

        retired = [
            name
            for name in deployment_smoke_check.APP_MODULES
            if is_retired_module(name)
        ]
        self.assertEqual(retired, [])

    def test_historical_ledger_provider_labels_remain_supported(self):
        import learning_dataset
        import prediction_evaluation

        self.assertTrue(prediction_evaluation.FREE_FIXTURE_RESULT_PROVIDERS)
        self.assertTrue(learning_dataset.SUPPORTED_LEARNING_FIXTURE_PROVIDERS)


if __name__ == "__main__":
    unittest.main()
