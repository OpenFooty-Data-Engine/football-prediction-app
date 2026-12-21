"""Catch regressions in the Streamlit application's Engine-only startup contract."""

import unittest
from pathlib import Path

APP_SOURCE = Path(__file__).with_name("app.py").read_text(encoding="utf-8")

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
)


class StreamlitStartupImportContractTests(unittest.TestCase):
    def test_deployment_build_marker_is_present_for_live_revision_verification(self):
        self.assertIn("Deployment build: openfooty-neon-picker 2026-12-21", APP_SOURCE)

    def test_grouped_crosswalk_loader_is_defined_before_repository_imports(self):
        source = Path(__file__).with_name("provider_entity_crosswalk.py").read_text(encoding="utf-8")
        loader = source.index("def load_provider_entity_links_by_type(")
        repository_import = source.index("from football_repository import ensure_football_repository")
        self.assertLess(loader, repository_import)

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
