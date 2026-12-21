import unittest

from deployment_smoke_check import APP_MODULES, APP_SYMBOLS, has_eager_crosswalk_review_import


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

    def test_crosswalk_review_import_inside_startup_try_is_rejected(self):
        source = """
try:
    from provider_crosswalk_review_report import build_provider_crosswalk_review_report
except Exception:
    pass
"""
        self.assertTrue(has_eager_crosswalk_review_import(source))

    def test_direct_module_level_import_is_rejected(self):
        source = "from provider_crosswalk_review_report import build_provider_crosswalk_review_report"
        self.assertTrue(has_eager_crosswalk_review_import(source))

    def test_conditional_ui_import_is_not_classified_as_startup_import(self):
        source = """
if user_clicked_review:
    from provider_crosswalk_review_report import build_provider_crosswalk_review_report
"""
        self.assertFalse(has_eager_crosswalk_review_import(source))

    def test_function_local_import_is_not_classified_as_startup_import(self):
        source = """
def render_review():
    from provider_crosswalk_review_report import build_provider_crosswalk_review_report
"""
        self.assertFalse(has_eager_crosswalk_review_import(source))


if __name__ == "__main__":
    unittest.main()
