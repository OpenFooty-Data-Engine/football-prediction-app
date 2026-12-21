"""Guard the production import surface against retired football providers."""

from __future__ import annotations

import ast
import importlib
import sys
import unittest
from pathlib import Path

RUNTIME_MODULES = (
    "openfooty_neon_reader",
    "openfooty_neon_picker_ui",
    "prediction_lab_data",
    "prediction_stage_postgres",
    "prediction_evidence_consumer",
    "scripts.run_prediction_stage",
)

RETIRED_PREFIXES = (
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

RETIRED_EXACT = {"availability"}


def is_retired_module(name: str) -> bool:
    return name in RETIRED_EXACT or any(
        name == prefix or name.startswith(prefix + "_")
        for prefix in RETIRED_PREFIXES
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


class RuntimeImportSurfaceTests(unittest.TestCase):
    def test_runtime_modules_import_without_retired_namespaces(self):
        for module_name in RUNTIME_MODULES:
            with self.subTest(module=module_name):
                importlib.import_module(module_name)
        retired = sorted(name for name in sys.modules if is_retired_module(name))
        self.assertEqual(retired, [])

    def test_entrypoint_sources_do_not_import_retired_namespaces(self):
        root = Path(__file__).resolve().parents[1]
        for relative_path in ("app.py", "pages/2_Prediction_Lab.py", "pages/3_OpenFooty_Data.py"):
            with self.subTest(path=relative_path):
                retired = sorted(
                    name
                    for name in imported_modules(root / relative_path)
                    if is_retired_module(name)
                )
                self.assertEqual(retired, [])


if __name__ == "__main__":
    unittest.main()
