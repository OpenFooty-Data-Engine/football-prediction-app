"""Catch regressions in the Streamlit application's Engine-only startup contract."""

import unittest
from pathlib import Path

from build_info import BUILD_TAG

APP_SOURCE = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")

FORBIDDEN_STARTUP_IMPORTS = (
    "from api_football ",
    "from api_ninjas ",
    "from highlightly ",
    "from sportmonks ",
    "from livescore_football ",
    "from openscores ",
    "from free_fixture_",
    "from provider_config ",
    "from football_repository ",
    "from temporary_fixture_store ",
    "from canonical_data ",
    "from canonical_repository ",
    "from competition_crosswalk ",
    "from competition_registry ",
    "from data_layer2 ",
    "from multi_source_reconciliation ",
    "from prediction_readiness ",
    "from sync_prediction_results ",
    "from tipmaster_",
    "from openfooty_client ",
    "from openfooty_picker_ui ",
)


class StreamlitStartupImportContractTests(unittest.TestCase):
    def test_deployment_build_marker_is_present_for_live_revision_verification(self):
        self.assertIn('st.caption(f"Deployment build: {BUILD_TAG}")', APP_SOURCE)
        # The tag names the commit the host deployed, never a hand-written date:
        # a literal goes stale on the next commit and then the caption identifies
        # a build that is no longer running.
        self.assertRegex(BUILD_TAG, r"^openfooty-neon-picker (unknown-commit|[0-9a-f]{12})$")
        self.assertNotIn("2026-12-21", BUILD_TAG)

    def test_startup_log_upload_reuses_the_shared_reporter(self):
        self.assertIn("from app_report_persistence import", APP_SOURCE)
        self.assertIn("upload_report_to_github", APP_SOURCE)
        self.assertIn("upload_report_to_github(", APP_SOURCE)
        self.assertNotIn("requests.", APP_SOURCE)

    def test_app_startup_imports_only_the_openfooty_picker(self):
        module_import = APP_SOURCE.index("from openfooty_neon_picker_ui import")
        import_start = APP_SOURCE.rfind("try:", 0, module_import)
        import_end = APP_SOURCE.index("\nexcept Exception:", module_import)
        startup_imports = APP_SOURCE[import_start:import_end]
        for forbidden in FORBIDDEN_STARTUP_IMPORTS:
            self.assertNotIn(forbidden, startup_imports)
        self.assertIn("from openfooty_neon_picker_ui import render_openfooty_neon_picker", startup_imports)


if __name__ == "__main__":
    unittest.main()
