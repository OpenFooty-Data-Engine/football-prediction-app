"""Streamlit application boot smoke test in OpenFooty-only mode."""

import unittest

from streamlit.testing.v1 import AppTest


class StreamlitApplicationSmokeTests(unittest.TestCase):
    def test_app_imports_and_stops_cleanly_when_neon_read_only_url_is_unconfigured(self):
        app = AppTest.from_file("app.py").run(timeout=60)

        self.assertEqual(
            len(app.exception),
            0,
            msg="The Streamlit app raised an uncaught exception during startup.",
        )
        self.assertTrue(
            any("OPENFOOTY_APP_READONLY_DATABASE_URL" in str(item.value) for item in app.info),
            msg="The app did not surface the Neon read-only configuration message.",
        )
        labels = {item.label for item in app.checkbox}
        for provider in ("Sportmonks", "API-Football", "Highlightly", "API Ninjas", "LiveScoreFootball"):
            self.assertFalse(
                any(provider.casefold() in label.casefold() for label in labels),
                msg=f"The app still exposes a direct {provider} fallback control.",
            )


if __name__ == "__main__":
    unittest.main()
