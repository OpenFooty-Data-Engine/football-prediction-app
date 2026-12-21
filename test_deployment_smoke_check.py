import unittest

from deployment_smoke_check import APP_MODULES, APP_SYMBOLS


class AppImportSafetyTests(unittest.TestCase):
    def test_smoke_check_covers_the_live_openfooty_path(self):
        for module in (
            "openfooty_neon_reader",
            "openfooty_neon_picker_ui",
            "openfooty_prediction_gate",
            "openfooty_evidence_snapshot",
            "openfooty_freshness_policy",
        ):
            self.assertIn(module, APP_MODULES)
        self.assertIn("render_openfooty_neon_picker", APP_SYMBOLS["openfooty_neon_picker_ui"])
        self.assertIn("assess_openfooty_prediction_action", APP_SYMBOLS["openfooty_prediction_gate"])

    def test_every_symbol_module_is_checked_for_import(self):
        self.assertEqual(set(APP_SYMBOLS) - set(APP_MODULES), set())


if __name__ == "__main__":
    unittest.main()
