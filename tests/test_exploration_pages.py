"""Teams, Competitions and Calendar render from the catalogue without a database."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]

CATALOGUE = [
    {"fixture_id": "f1", "home_team": "Arsenal", "away_team": "Chelsea",
     "competition_name": "Premier League", "season_name": "2025/26",
     "kickoff_utc": "2026-01-01T15:00:00Z", "core_input_status": "core_inputs_present",
     "team_statistic_count": 2, "player_statistic_count": 20,
     "home_tactical_profile_present": True, "away_tactical_profile_present": False},
    {"fixture_id": "f2", "home_team": "Liverpool", "away_team": "Arsenal",
     "competition_name": "Premier League", "season_name": "2025/26",
     "kickoff_utc": "2026-01-05T15:00:00Z", "core_input_status": "core_inputs_missing",
     "team_statistic_count": 0, "player_statistic_count": 0,
     "home_tactical_profile_present": False, "away_tactical_profile_present": True},
]

RESULTS = [
    {"fixture_id": "f1", "home_score": 2, "away_score": 1, "result_basis": "verified"},
    {"fixture_id": "f2", "home_score": 0, "away_score": 0, "result_basis": "verified"},
]


def _render(page: str, params: dict | None = None, results=RESULTS):
    with mock.patch("database_connection.readonly_database_url", return_value="postgresql://ro:pw@h/db"), \
         mock.patch("ui_shared.load_catalogue", return_value=CATALOGUE), \
         mock.patch("openfooty_neon_cache.cached_read",
                    side_effect=lambda st, url, key, loader, params=None: loader()), \
         mock.patch("openfooty_neon_reader.load_openfooty_results", return_value=results), \
         mock.patch("ui_shared.lab_database", return_value=("", "")):
        app = AppTest.from_file(str(ROOT / "pages" / page), default_timeout=90)
        for key, value in (params or {}).items():
            app.query_params[key] = value
        app.run()
    return app


def _text(app) -> str:
    return " ".join(
        str(item.value) for item in list(app.markdown) + list(app.caption) + list(app.title)
    )


class TeamsPageTests(unittest.TestCase):
    def test_a_team_profile_renders_its_record(self):
        app = _render("8_Teams.py", {"team": "Arsenal"})
        self.assertEqual([str(e.value) for e in app.exception], [])
        self.assertIn("Arsenal", _text(app))

    def test_a_team_without_verified_results_is_not_given_a_zero_record(self):
        app = _render("8_Teams.py", {"team": "Chelsea"}, results=[])
        self.assertEqual([str(e.value) for e in app.exception], [])
        self.assertIn("not a 0-0-0 record", _text(app))

    def test_not_exposed_items_are_named(self):
        app = _render("8_Teams.py", {"team": "Arsenal"})
        text = _text(app)
        self.assertIn("Squad list", text)
        self.assertIn("not exposed", text)


class CompetitionsPageTests(unittest.TestCase):
    def test_a_competition_hub_renders_teams_and_fixtures(self):
        app = _render("9_Competitions.py", {"competition": "Premier League"})
        self.assertEqual([str(e.value) for e in app.exception], [])
        text = _text(app)
        self.assertIn("Premier League", text)
        self.assertIn("Arsenal", text)

    def test_standings_are_named_as_not_exposed(self):
        app = _render("9_Competitions.py", {"competition": "Premier League"})
        self.assertIn("no standings", _text(app))


class CalendarPageTests(unittest.TestCase):
    def test_the_calendar_renders_a_day(self):
        app = _render("10_Calendar.py")
        self.assertEqual([str(e.value) for e in app.exception], [])

    def test_switching_to_the_month_view_renders(self):
        with mock.patch("database_connection.readonly_database_url", return_value="postgresql://ro:pw@h/db"), \
             mock.patch("ui_shared.load_catalogue", return_value=CATALOGUE), \
             mock.patch("openfooty_neon_cache.cached_read",
                        side_effect=lambda st, url, key, loader, params=None: loader()):
            app = AppTest.from_file(str(ROOT / "pages" / "10_Calendar.py"), default_timeout=90)
            app.run()
            app.radio(key="calendar_view").set_value("Month").run()
        self.assertEqual([str(e.value) for e in app.exception], [])
