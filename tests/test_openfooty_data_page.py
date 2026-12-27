"""Boot tests for the read-only OpenFooty Data page.

The page is the only surface that renders the Neon catalogue directly, and it
had no render test: a broken import, a renamed secret or a leaked connection
string would have reached production unobserved.
"""
from __future__ import annotations

import os
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from openfooty_neon_reader import OpenFootyNeonReadError

PAGE = Path(__file__).parents[1] / "pages" / "3_OpenFooty_Data.py"
SECRET = "OPENFOOTY_APP_READONLY_DATABASE_URL"
PASSWORD = "sup3rs3cretvalue"

# A kick-off three days from now keeps this fixture inside the "next 7 days"
# tile whenever the test runs.
_KICKOFF = (
    (datetime.now(UTC) + timedelta(days=3))
    .isoformat(timespec="seconds")
    .replace("+00:00", "Z")
)

FIXTURE = {
    "fixture_id": "a1b2c3d4-0000-0000-0000-000000000000",
    "home_team": "Home FC",
    "away_team": "Away FC",
    "kickoff_utc": _KICKOFF,
    "competition_name": "Example League",
    "season_name": "2030",
    "lifecycle_status": "scheduled",
    "core_input_status": "core_inputs_present",
    "team_statistic_count": 2,
    "player_statistic_count": 0,
    "home_tactical_profile_present": False,
    "away_tactical_profile_present": False,
}


def _text(app) -> str:
    """Every rendered string, including the diagnostics shown with st.json."""
    parts = []
    for collection in (app.error, app.warning, app.info, app.caption, app.markdown):
        parts.extend(str(item.value) for item in collection)
    parts.extend(str(item.value) for item in app.json)
    return " ".join(parts)


class OpenFootyDataPageTests(unittest.TestCase):
    def test_page_boots_without_a_database_and_names_the_missing_setting(self):
        app = AppTest.from_file(str(PAGE)).run(timeout=60)

        self.assertEqual(len(app.exception), 0)
        self.assertIn(SECRET, " ".join(str(item.value) for item in app.warning))

    def test_a_failed_read_is_reported_without_leaking_the_credential(self):
        error = OpenFootyNeonReadError(
            "Neon rejected the read.",
            diagnostics={"sqlstate": "28P01", "phase": "connect"},
        )
        with mock.patch(
            "openfooty_neon_reader.load_fixture_catalogue", side_effect=error
        ):
            app = AppTest.from_file(str(PAGE))
            app.secrets[SECRET] = (
                f"postgresql://openfooty_app_runtime:{PASSWORD}@db.example.com:5432/openfooty"
            )
            app.run(timeout=60)

        self.assertEqual(len(app.exception), 0)
        shown = _text(app)
        self.assertIn("Neon rejected the read.", shown)
        self.assertIn("28P01", shown, "the safe diagnostics were dropped")
        self.assertNotIn(PASSWORD, shown, "the connection password reached the page")

    def test_an_injected_environment_variable_enables_the_page(self):
        # The reported deployment: the URL is set as an environment variable by
        # the host, not in .streamlit/secrets.toml, so st.secrets is empty.
        with mock.patch.dict(
            os.environ, {SECRET: "postgresql://openfooty_app_runtime@db.example.com/openfooty"}
        ), mock.patch(
            "openfooty_neon_reader.load_fixture_catalogue", return_value=[dict(FIXTURE)]
        ), mock.patch(
            "openfooty_contract_drift.check_contract_drift",
            return_value={"status": "pass"},
        ), mock.patch(
            "openfooty_neon_reader.load_fixture_evidence", return_value={}
        ), mock.patch(
            "openfooty_neon_picker_ui.render_fixture_evidence"
        ):
            app = AppTest.from_file(str(PAGE)).run(timeout=60)

        self.assertEqual(len(app.exception), 0)
        shown = _text(app)
        self.assertIn("Showing 1 of 1 real fixtures", shown)
        self.assertNotIn("not configured", shown)

    def test_a_populated_catalogue_renders_the_counts_and_the_table(self):
        with mock.patch(
            "openfooty_neon_reader.load_fixture_catalogue", return_value=[dict(FIXTURE)]
        ), mock.patch(
            "openfooty_contract_drift.check_contract_drift",
            return_value={"status": "pass"},
        ), mock.patch(
            "openfooty_neon_reader.load_fixture_evidence", return_value={}
        ), mock.patch(
            "openfooty_neon_picker_ui.render_fixture_evidence"
        ):
            app = AppTest.from_file(str(PAGE))
            app.secrets[SECRET] = (
                f"postgresql://openfooty_app_runtime:{PASSWORD}@db.example.com:5432/openfooty"
            )
            app.run(timeout=60)

        self.assertEqual(len(app.exception), 0)
        self.assertIn("Showing 1 of 1 real fixtures", _text(app))
        self.assertEqual([item.value for item in app.metric][:2], ["1", "0"])
        # Real fixtures, kick-off passed, kick-off next 7 days: the period tiles
        # are derived from the clock alone, so the last two add up to the total.
        self.assertEqual([item.value for item in app.metric][:3], ["1", "0", "1"])
        # The rendered table spells the stored codes out; the row keeps them.
        frame = app.dataframe[0].value
        self.assertEqual(frame.loc[0, "Core inputs"], "core inputs present")
        self.assertEqual(frame.loc[0, "Away profile"], "No")
        self.assertNotIn(PASSWORD, _text(app))


if __name__ == "__main__":
    unittest.main()
