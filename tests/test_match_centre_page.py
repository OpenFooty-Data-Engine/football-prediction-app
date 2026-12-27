"""The Match Centre renders every section from stored rows, and says why empty."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).resolve().parents[1] / "views" / "7_Match_Centre.py"

FIXTURE = {
    "fixture_id": "f1",
    "home_team": "Arsenal",
    "away_team": "Chelsea",
    "home_team_id": "1",
    "away_team_id": "2",
    "competition_name": "Premier League",
    "season_name": "2025/26",
    "kickoff_utc": "2026-01-01T15:00:00Z",
    "core_input_status": "core_inputs_present",
    "lifecycle_status": "completed",
}

DETAIL = {
    "fixture": FIXTURE,
    "results": [
        {"fixture_id": "f1", "home_score": 2, "away_score": 1, "result_basis": "verified",
         "source_url": "https://example.org/r", "evidence_id": "e1",
         "observed_at": "2026-01-01T17:00:00Z"},
    ],
    "team_statistics": [
        {"team_id": "1", "statistic_key": "shots", "statistic_name": "Shots", "statistic_value": 14},
        {"team_id": "2", "statistic_key": "shots", "statistic_name": "Shots", "statistic_value": 7},
    ],
    "player_statistics": [{"team_id": "1", "player_name": "A Player", "minutes": 90}],
    "availability": [{"team_id": "1", "player_name": "A Player", "status": "out"}],
    "tactical_profiles": [
        {"team_id": "1", "team_name": "Arsenal", "profile_version": "v2", "confidence": 0.8,
         "profile": json.dumps({"formation": "4-3-3", "positions": [{"x": 0.5, "y": 0.9, "label": "GK"}]})},
        {"team_id": "2", "team_name": "Chelsea", "profile_version": "v1", "confidence": 0.6,
         "profile": {"formation": "3-5-2", "positions": [{"x": 0.5, "y": 0.5, "label": "CM"}]}},
    ],
    "tactical_assessments": [
        {"team_id": "1", "dimension_name": "Pressing", "assessment_value": "high", "confidence": 0.7},
    ],
}

CATALOGUE = [
    FIXTURE,
    {"fixture_id": "f0", "home_team": "Chelsea", "away_team": "Liverpool",
     "competition_name": "Premier League", "season_name": "2025/26",
     "kickoff_utc": "2025-12-20T15:00:00Z", "core_input_status": "core_inputs_present"},
]

RESULTS = [
    {"fixture_id": "f1", "home_score": 2, "away_score": 1, "result_basis": "verified"},
    {"fixture_id": "f0", "home_score": 0, "away_score": 3, "result_basis": "verified"},
]

RECORD = {
    "fixture_id": "f1", "status": "ready", "stage": "final",
    "home_probability": 0.55, "draw_probability": 0.25, "away_probability": 0.20,
    "readiness": {"evidence_level": "complete", "blockers": []},
    "flags": [],
}


def _render(fixture: str = "f1", detail=DETAIL, records=(RECORD,)):
    with mock.patch("database_connection.readonly_database_url", return_value="postgresql://ro:pw@h/db"), \
         mock.patch("ui_shared.load_catalogue", return_value=CATALOGUE), \
         mock.patch("openfooty_neon_cache.cached_read", side_effect=lambda st, url, key, loader, params=None: loader()), \
         mock.patch("openfooty_neon_reader.load_fixture_evidence", return_value=detail), \
         mock.patch("openfooty_neon_reader.load_openfooty_results", return_value=RESULTS), \
         mock.patch("ui_shared.lab_database", return_value=("postgresql://ro:pw@h/lab", "test")), \
         mock.patch("ui_shared.load_lab_snapshot", return_value={"records": list(records), "records_error": None}):
        app = AppTest.from_file(str(PAGE), default_timeout=90)
        app.query_params["fixture"] = fixture
        app.run()
    return app


class MatchCentrePageTests(unittest.TestCase):
    def test_every_tab_renders_without_an_exception(self):
        app = _render()
        self.assertEqual([str(e.value) for e in app.exception], [])
        self.assertEqual(len(app.tabs), 5)

    def test_the_verified_scoreline_and_result_are_shown(self):
        app = _render()
        rendered = " ".join(
            str(item.value) for item in list(app.markdown) + list(app.caption)
        )
        self.assertIn("Premier League", rendered)
        self.assertIn("2 – 1", rendered)

    def test_a_fixture_without_results_says_so(self):
        app = _render(detail={**DETAIL, "results": [], "team_statistics": [], "availability": [],
                              "tactical_profiles": [], "tactical_assessments": []})
        self.assertEqual([str(e.value) for e in app.exception], [])
        notes = " ".join(str(item.value) for item in app.markdown)
        self.assertIn("No result row", notes)

    def test_no_stored_forecast_is_stated_rather_than_invented(self):
        app = _render(records=())
        self.assertEqual([str(e.value) for e in app.exception], [])
        text = " ".join(str(item.value) for item in app.markdown)
        self.assertIn("No stored forecast", text)

    def test_an_unknown_fixture_id_offers_the_catalogue(self):
        app = _render(fixture="missing", detail={"fixture": {}})
        self.assertEqual([str(e.value) for e in app.exception], [])
        text = " ".join(str(item.value) for item in app.markdown)
        self.assertIn("not in the read-only views", text)
