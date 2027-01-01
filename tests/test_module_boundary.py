"""The runtime import surface is a decision, not an accident.

Every root module belongs to exactly one bucket, and this test recomputes the
buckets from the import graph so a module cannot drift between them silently:

- ``APP_MODULES`` — reachable from ``app.py`` or ``views/``.
- ``OPERATIONS_MODULES`` — reachable from ``scripts/``, a ``__main__`` entry
  point, or a workflow, but not from the app.
- ``CONTRACT_ONLY_MODULES`` — reachable only from tests or from each other.
  These encode the data contract and are deliberately not wired into the app.

Moving a module between buckets means editing this file, which is the point.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

APP_MODULES = frozenset({
    "app",
    "app_report_persistence",
    "build_info",
    "database_connection",
    "dynamic_state",
    "fixture_windows",
    "navigation_registry",
    "openfooty_contract_drift",
    "openfooty_neon_cache",
    "openfooty_neon_picker_ui",
    "openfooty_neon_reader",
    "payload_hash",
    "prediction_error_taxonomy",
    "prediction_evaluation",
    "prediction_lab_data",
    "prediction_lab_view",
    "prediction_feature_provenance",
    "prediction_ml_insights",
    "prediction_stage_postgres",
    "prediction_stage_store",
    "prediction_storage",
    "ui_calendar",
    "ui_data_state",
    "ui_dashboard",
    "ui_pagination",
    "ui_preferences",
    "ui_predictions",
    "ui_match_centre",
    "ui_search",
    "ui_team_data",
    "ui_shared",
    "ui_theme",
    "probability_mapping",
    "readiness_artifact",
    "report_retention",
    "schema_migrations",
    "database_session",
    "utc_time",
})

OPERATIONS_MODULES = frozenset({
    "deployment_health_probe",
    "deployment_smoke_check",
    "engine",
    "engine_readiness_bridge",
    "learning_dataset",
    "learning_experiments",
    "learning_readiness_audit",
    "player_availability",
    "prediction_evidence_consumer",
    "prediction_feed_adapter",
    "prediction_history_evaluation",
    "prediction_integrity_monitor",
    "prediction_ledger_integrity_monitor",
    "prediction_stage_integrity_monitor",
    "prediction_policy",
    "prediction_result_association",
    "prediction_result_producer",
    "prediction_stage_readiness",
    "prediction_stage_settlement",
    "probability_mapping_ordered",
    "start_server",
    "tactical_indicators",
    "v1_feed_runtime",
})

CONTRACT_ONLY_MODULES = frozenset({
    "conflict_audit",
    "engine_prediction_readiness_gate",
    "learning_governance",
    "openfooty_competition_readiness",
    "openfooty_contract",
    "openfooty_cross_source_fixture_identity",
    "openfooty_evidence_snapshot",
    "openfooty_feature_adapter",
    "openfooty_feature_bundle",
    "openfooty_freshness_policy",
    "openfooty_home_away_evidence",
    "openfooty_identity_bridge",
    "openfooty_model_component_evidence",
    "openfooty_official_standings_comparison",
    "openfooty_prediction_gate",
    "openfooty_readiness",
    "openfooty_sos_freshness",
    "openfooty_standings_evidence",
    "openfooty_strength_of_schedule",
    "openfooty_table_ranking",
    "openfooty_unmatched_report",
    "openfooty_v2_catalogue",
    "openfooty_v2_compatibility",
    "openfooty_v2_contract",
    "openfooty_v3_compatibility",
    "openfooty_v3_contract",
    "precomputed_prediction_batch",
    "prediction_input_quality",
    "prediction_results",
    "prediction_stage_evidence",
    "statistics_coverage",
    "tvd",
})

WORKFLOW_ENTRY_MODULES = frozenset({"deployment_health_probe"})


def _modules() -> tuple[dict[str, Path], dict[str, Path], dict[str, Path]]:
    root_modules = {
        path.stem: path
        for path in ROOT.glob("*.py")
        if not path.stem.startswith("test_") and path.stem != "conftest"
    }
    pages = {path.stem: path for path in (ROOT / "views").glob("*.py")}
    scripts = {path.stem: path for path in (ROOT / "scripts").rglob("*.py")}
    return root_modules, pages, scripts


def _scan(path: Path) -> tuple[set[str], bool]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    is_entry = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            imported.add(node.module.split(".")[0])
        elif (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.Compare)
            and isinstance(node.test.left, ast.Name)
            and node.test.left.id == "__name__"
        ):
            is_entry = True
    return imported, is_entry


class RuntimeBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root_modules, cls.pages, cls.scripts = _modules()
        cls.graph: dict[str, set[str]] = {}
        cls.entries: set[str] = set()
        for name, path in {**cls.root_modules, **cls.pages, **cls.scripts}.items():
            imported, is_entry = _scan(path)
            cls.graph[name] = imported
            if is_entry:
                cls.entries.add(name)

    def _closure(self, seeds: set[str]) -> set[str]:
        universe = set(self.graph)
        seen: set[str] = set()
        frontier = list(seeds)
        while frontier:
            name = frontier.pop()
            if name in seen or name not in universe:
                continue
            seen.add(name)
            frontier.extend(dep for dep in self.graph[name] if dep in universe)
        return seen & set(self.root_modules)

    def test_every_root_module_is_classified_once(self):
        buckets = [APP_MODULES, OPERATIONS_MODULES, CONTRACT_ONLY_MODULES]
        combined = set().union(*buckets)
        self.assertEqual(sum(len(bucket) for bucket in buckets), len(combined))
        self.assertEqual(
            combined,
            set(self.root_modules),
            msg="A root module is unclassified or no longer exists.",
        )

    def test_the_app_bucket_matches_the_app_import_graph(self):
        self.assertEqual(self._closure({"app"} | set(self.pages)), set(APP_MODULES))

    def test_the_operations_bucket_matches_the_script_import_graph(self):
        seeds = set(self.scripts) | (self.entries & set(self.root_modules))
        seeds |= WORKFLOW_ENTRY_MODULES
        self.assertEqual(
            self._closure(seeds) - set(APP_MODULES), set(OPERATIONS_MODULES)
        )

    def test_contract_only_modules_are_not_imported_by_the_app(self):
        app_graph = set().union(
            *(self.graph[name] for name in APP_MODULES if name in self.graph)
        )
        self.assertEqual(app_graph & CONTRACT_ONLY_MODULES, set())

    def test_the_app_surface_stays_small(self):
        # A guard against the app quietly growing a dependency on the contract layer.
        # Raising this is deliberate. 22 was the Lab view module split out of the
        # page; 26 is the UI redesign splitting one shared surface into three that
        # each own a tested contract: ``ui_theme`` (tokens and components),
        # ``ui_dashboard`` (metric states) and ``ui_predictions`` (forecast
        # presentation). ``ui_shared`` keeps the filters, tables and loaders.
        # 27 is ``fixture_windows``, the single shared "upcoming" window that the
        # dashboard, the fixture filter and the data page all read.
        # 32 adds the product-upgrade surfaces, each owning one tested contract:
        # ``navigation_registry`` (destinations), ``ui_search`` (global search),
        # ``ui_preferences`` (session preferences), ``ui_pagination`` (card
        # pagination) and ``ui_calendar`` (day/week/month grouping).
        # 34 adds ``ui_team_data`` (records, form, comparisons from verified
        # results) and ``ui_match_centre`` (section states, scorelines, tactics),
        # plus ``ui_data_state`` now that the Match Centre reads it directly.
        # 36 adds ``database_session``, the hibernation-resilient bounded
        # connection manager that the canonical read path and Prediction Lab
        # both lazily use.
        # 37 adds ``prediction_ml_insights``, the read-only Phase-4 ML oversight
        # surface (accuracy rollup, calibration, lifecycle and coverage checks)
        # that the Model Performance page renders from stored immutable stages.
        # 38 adds ``prediction_feature_provenance``, the canonical SHA-256
        # feature-record digests that the Prediction Stage store now requires.
        self.assertLessEqual(len(APP_MODULES), 38)


if __name__ == "__main__":
    unittest.main()
