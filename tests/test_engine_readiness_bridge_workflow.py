from pathlib import Path
import unittest


class TestOfflineEngineReadinessBridgeWorkflow(unittest.TestCase):
    def test_workflow_runs_only_the_local_read_only_bridge(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github" / "workflows" / "engine-readiness-bridge.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("python engine_readiness_bridge.py", workflow)
        self.assertIn("reports/competition_readiness/engine_bridge_latest.json", workflow)
        self.assertIn("diagnostics-reports", workflow)
        self.assertNotIn("PROVIDER_DATABASE_URL", workflow)
        self.assertNotIn("FOOTBALL_DATA_API_KEY", workflow)
        self.assertNotIn("free_fixture_crosswalk_audit.py", workflow)
        self.assertNotIn("competition_readiness_live_audit.py", workflow)
        self.assertNotIn("upcoming_fixture_collector.py", workflow)

    def test_push_trigger_is_limited_to_bridge_inputs(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github" / "workflows" / "engine-readiness-bridge.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn('config/engine_readiness_snapshot_2026-12-01.json', workflow)
        self.assertIn('config/engine_competition_season_scope_catalogue_2026-12-01.json', workflow)
        self.assertIn('docs/verification/ENGINE_READINESS_BRIDGE_REFRESH_2026-12-01.md', workflow)
        self.assertNotIn('".github/workflows/engine-readiness-bridge.yml"', workflow)


if __name__ == "__main__":
    unittest.main()
