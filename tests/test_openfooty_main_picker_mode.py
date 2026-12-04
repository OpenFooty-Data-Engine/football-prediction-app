"""Enforce the OpenFooty-only Streamlit runtime path."""

from pathlib import Path
import unittest


class OpenFootyMainPickerModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = (Path(__file__).parents[1] / "app.py").read_text(encoding="utf-8")

    def test_openfooty_mode_is_mandatory_and_stops_before_legacy_runtime(self):
        mode = self.app.index("openfooty_main_picker_mode = True")
        stop = self.app.index("if openfooty_main_picker_mode:", mode)
        stop_call = self.app.index("    st.stop()", stop)
        report_slot = self.app.index("report_download_slot = st.empty()", stop_call)
        provider_picker = self.app.index("client = None", report_slot)
        self.assertLess(mode, stop)
        self.assertLess(stop, stop_call)
        self.assertLess(stop_call, report_slot)
        self.assertLess(report_slot, provider_picker)
        self.assertNotIn('openfooty_main_picker_mode = st.checkbox(', self.app)
        self.assertIn("legacy provider-specific ", self.app[stop:stop_call])
        self.assertIn("fixture picker", self.app[stop:stop_call])

    def test_engine_only_branch_fails_closed_without_provider_fallback(self):
        branch = self.app.index("if openfooty_main_picker_mode:")
        stop_call = self.app.index("    st.stop()", branch)
        main_picker_branch = self.app[branch:stop_call + len("    st.stop()")]
        self.assertIn("provider collection", main_picker_branch)
        self.assertIn("model execution", main_picker_branch)
        self.assertIn("ledger path", main_picker_branch)
        for forbidden in (
            "APIFootballClient(",
            "SportmonksClient(",
            "collect_team_profile(",
            "collect_sportmonks_team_profile(",
            "predict_match(",
            "save_prediction_records(",
        ):
            self.assertNotIn(forbidden, main_picker_branch)

    def test_startup_imports_only_engine_consumer_modules(self):
        module_import = self.app.index("from openfooty_client")
        start = self.app.rfind("try:", 0, module_import)
        end = self.app.index("\nexcept Exception:", module_import)
        imports = self.app[start:end]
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
            self.assertNotIn(forbidden, imports)
        self.assertIn("from openfooty_client import", imports)


if __name__ == "__main__":
    unittest.main()
