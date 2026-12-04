"""Streamlit application boot smoke test in OpenFooty-only mode."""

import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


class StreamlitApplicationSmokeTests(unittest.TestCase):
    def test_tipmaster_dashboard_source_retains_refresh_and_persistence_diagnostics(self):
        source = Path("app.py").read_text(encoding="utf-8")
        for expected in (
            'st.button("Refresh TipMaster benchmark now"',
            'd1.metric("Stored benchmark records"',
            '"Neon persistence"',
            'd3.metric("Feed refresh"',
            '"Last refresh attempt:',
            '"Latest feed counts:',
            'TipMaster feed refresh failed',
        ):
            self.assertIn(expected, source)

    def test_app_imports_and_stops_cleanly_when_openfooty_token_is_unconfigured(self):
        app = AppTest.from_file("app.py").run(timeout=60)

        self.assertEqual(
            len(app.exception),
            0,
            msg="The Streamlit app raised an uncaught exception during startup.",
        )
        self.assertTrue(
            any("OPENFOOTY_GITHUB_TOKEN" in str(item.value) for item in app.info),
            msg="The app did not surface the Engine-only configuration message.",
        )
        labels = {item.label for item in app.checkbox}
        for provider in ("Sportmonks", "API-Football", "Highlightly", "API Ninjas", "LiveScoreFootball"):
            self.assertFalse(
                any(provider.casefold() in label.casefold() for label in labels),
                msg=f"The app still exposes a direct {provider} fallback control.",
            )


if __name__ == "__main__":
    unittest.main()
