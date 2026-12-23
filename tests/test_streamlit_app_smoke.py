"""Streamlit application boot smoke test in OpenFooty-only mode."""

import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


class StreamlitApplicationSmokeTests(unittest.TestCase):
    def test_app_imports_and_stops_cleanly_when_neon_read_only_url_is_unconfigured(self):
        app = AppTest.from_file(str(APP_PATH)).run(timeout=60)

        self.assertEqual(
            len(app.exception),
            0,
            msg="The Streamlit app raised an uncaught exception during startup.",
        )
        self.assertTrue(
            any("OPENFOOTY_APP_READONLY_DATABASE_URL" in str(item.value) for item in list(app.info) + list(app.warning)),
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
