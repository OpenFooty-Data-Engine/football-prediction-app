"""Enforce that the Streamlit runtime contains no legacy provider or ledger path."""

import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
APP_SOURCE = (ROOT / "app.py").read_text(encoding="utf-8")
# Every script the runtime can execute: the entry point and every page.
RUNTIME_SOURCES = {
    path.name: path.read_text(encoding="utf-8")
    for path in (ROOT / "app.py", *(ROOT / "views").glob("*.py"))
}
DASHBOARD_SOURCE = (ROOT / "views" / "0_Dashboard.py").read_text(encoding="utf-8")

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
        # Checked on every runtime script, not only the entry point: the redesign
        # moved the product into pages, and a legacy symbol there would be just as
        # wrong as one in app.py.
        for name, source in RUNTIME_SOURCES.items():
            for symbol in LEGACY_RUNTIME_SYMBOLS:
                self.assertNotIn(
                    symbol, source, msg=f"legacy runtime symbol {symbol} in {name}"
                )

    def test_the_entry_point_holds_the_registry_and_no_product_content(self):
        # The entry point used to render the picker as its final surface. It is now
        # a router: it declares the pages, injects the theme, and renders nothing a
        # reader came for. A page that quietly moved back into app.py would show up
        # here as a widget call.
        self.assertIn("st.navigation(navigation(), expanded=True).run()", APP_SOURCE)
        self.assertNotIn("render_openfooty_neon_picker(st)", APP_SOURCE)
        self.assertNotIn("st.dataframe(", APP_SOURCE)
        self.assertNotIn("st.selectbox(", APP_SOURCE)

    def test_the_dashboard_writes_the_heartbeat_after_its_last_surface(self):
        statements = [line.strip() for line in DASHBOARD_SOURCE.splitlines() if line.strip()]
        self.assertIn("record_readiness(st)", statements)
        trailing = statements[statements.index("record_readiness(st)") + 1 :]
        # Only the exception guard may follow the heartbeat; no further UI.
        self.assertEqual(
            [line for line in trailing if line.startswith("st.")],
            [],
            trailing,
        )


if __name__ == "__main__":
    unittest.main()
