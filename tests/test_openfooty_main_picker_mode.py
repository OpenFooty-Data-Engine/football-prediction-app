"""Enforce that the Streamlit runtime contains no legacy provider or ledger path."""

import unittest
from pathlib import Path

APP_SOURCE = (Path(__file__).parents[1] / "app.py").read_text(encoding="utf-8")

LEGACY_RUNTIME_SYMBOLS = (
    "APIFootballClient(",
    "SportmonksClient(",
    "collect_team_profile(",
    "collect_sportmonks_team_profile(",
    "predict_match(",
    "save_prediction_records(",
    "report_download_slot",
    "openfooty_main_picker_mode",
    'st.session_state["prediction_ledger"]',
)


class LegacyRuntimeRemovalTests(unittest.TestCase):
    def test_no_provider_collection_model_or_ledger_symbol_remains(self):
        for symbol in LEGACY_RUNTIME_SYMBOLS:
            self.assertNotIn(symbol, APP_SOURCE, msg=f"legacy runtime symbol returned: {symbol}")

    def test_app_renders_the_picker_as_its_final_surface(self):
        statements = [line for line in APP_SOURCE.splitlines() if line.strip()]
        calls = [
            line for line in statements if line.startswith("render_openfooty_neon_picker(st")
        ]
        self.assertEqual(len(calls), 1, calls)
        trailing = [line.strip() for line in statements[statements.index(calls[0]) + 1 :]]
        self.assertIn("record_readiness(st)", trailing)
        # Only the readiness heartbeat may follow the picker; no further UI.
        self.assertFalse(any("st." in line for line in trailing), trailing)


if __name__ == "__main__":
    unittest.main()
