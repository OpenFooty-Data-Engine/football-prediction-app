import unittest

from streamlit.testing.v1 import AppTest


class AppDefaultSettingsTests(unittest.TestCase):
    def test_legacy_provider_opt_in_controls_are_not_exposed(self):
        app = AppTest.from_file("app.py", default_timeout=90)
        app.run(timeout=90)

        self.assertFalse(app.exception)
        labels = {item.label for item in app.checkbox}
        self.assertNotIn(
            "Cross-check recent results with Highlightly and API Ninjas",
            labels,
            "The app must not expose direct-provider fallback controls.",
        )
        self.assertTrue(
            any("OPENFOOTY_APP_READONLY_DATABASE_URL" in str(item.value) for item in app.info),
            "When the Neon read-only URL is absent, the app should explain the configuration requirement.",
        )


if __name__ == "__main__":
    unittest.main()
