"""Catch regressions in the Streamlit application's Engine-only startup contract."""

import unittest


class StreamlitStartupImportContractTests(unittest.TestCase):
    def test_deployment_build_marker_is_present_for_live_revision_verification(self):
        from pathlib import Path

        source = Path(__file__).with_name("app.py").read_text(encoding="utf-8")
        self.assertIn("Deployment build: startup-import compatibility 2026-11-11", source)

    def test_grouped_crosswalk_loader_is_defined_before_repository_imports(self):
        from pathlib import Path

        source = Path(__file__).with_name("provider_entity_crosswalk.py").read_text(encoding="utf-8")
        loader = source.index("def load_provider_entity_links_by_type(")
        repository_import = source.index("from football_repository import ensure_football_repository")
        self.assertLess(loader, repository_import)

    def test_app_startup_imports_only_openfooty_consumer_modules(self):
        from pathlib import Path

        source = Path(__file__).with_name("app.py").read_text(encoding="utf-8")
        module_import = source.index("from openfooty_client")
        import_start = source.rfind("try:", 0, module_import)
        import_end = source.index("\nexcept Exception:", module_import)
        startup_imports = source[import_start:import_end]
        for forbidden in (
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
        ):
            self.assertNotIn(forbidden, startup_imports)
        self.assertIn("from openfooty_client import", startup_imports)


if __name__ == "__main__":
    unittest.main()
