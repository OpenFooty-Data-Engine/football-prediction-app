"""Search results must describe what they are and where they lead."""
from __future__ import annotations

import unittest
from urllib.parse import quote_plus

from ui_search import (
    competition_rows,
    describe_result,
    group_results,
    search_all,
    search_competitions,
    search_fixtures,
    search_pages,
    search_predictions,
    search_teams,
)

FIXTURES = [
    {
        "fixture_id": "f1",
        "home_team": "Arsenal",
        "away_team": "Chelsea",
        "competition_name": "Premier League",
        "kickoff_utc": "2026-01-03T15:00:00Z",
        "core_input_status": "core_inputs_present",
    },
    {
        "fixture_id": "f2",
        "home_team": "Liverpool",
        "away_team": "Everton",
        "competition_name": "Premier League",
        "kickoff_utc": "2026-01-04T14:00:00Z",
        "core_input_status": "core_inputs_missing",
    },
    {
        "fixture_id": "f3",
        "home_team": "Arsenal",
        "away_team": "Liverpool",
        "competition_name": "FA Cup",
        "kickoff_utc": None,
        "core_input_status": None,
    },
]

RECORDS = [
    {"fixture_id": "f1", "home_team": "Arsenal", "away_team": "Chelsea", "stage": "final",
     "competition_name": "Premier League", "predicted_at_utc": "2026-01-02T10:00:00Z"},
    {"fixture_id": "f1", "home_team": "Arsenal", "away_team": "Chelsea", "stage": "early",
     "competition_name": "Premier League", "predicted_at_utc": "2026-01-01T10:00:00Z"},
]


class PageSearchTests(unittest.TestCase):
    def test_a_page_is_found_by_title_and_keyword(self):
        self.assertTrue(any(r["title"] == "Fixtures" for r in search_pages("fixture")))
        self.assertTrue(any(r["title"] == "Prediction Lab" for r in search_pages("gates")))

    def test_an_empty_query_returns_nothing(self):
        self.assertEqual(search_pages("   "), [])

    def test_the_exploration_destinations_are_searchable(self):
        for query, title in (
            ("tactics", "Match Centre"),
            ("squad", "Teams"),
            ("standings", "Competitions"),
            ("timezone", "Calendar"),
        ):
            self.assertTrue(
                any(result["title"] == title for result in search_pages(query)),
                query,
            )

    def test_every_page_result_carries_a_description_and_a_url(self):
        for result in search_pages("data"):
            self.assertTrue(result["description"])
            self.assertTrue(result["href"].startswith("/"))


class FixtureSearchTests(unittest.TestCase):
    def test_a_fixture_is_found_by_either_team(self):
        self.assertEqual([r["href"] for r in search_fixtures("arsenal", FIXTURES)],
                         [f"/Match_Centre?fixture={quote_plus('f1')}", f"/Match_Centre?fixture={quote_plus('f3')}"])

    def test_every_word_must_match(self):
        self.assertEqual(len(search_fixtures("arsenal chelsea", FIXTURES)), 1)
        self.assertEqual(search_fixtures("arsenal everton", FIXTURES), [])

    def test_the_description_states_competition_time_and_readiness(self):
        result = search_fixtures("liverpool", FIXTURES)[0]
        self.assertIn("Premier League", result["description"])
        self.assertIn("core inputs missing", result["description"])

    def test_an_unknown_readiness_is_not_called_missing(self):
        result = search_fixtures("fa cup", FIXTURES)[0]
        self.assertIn("readiness unknown", result["description"])

    def test_a_fixture_without_an_id_links_to_the_catalogue(self):
        rows = [{"home_team": "Arsenal", "away_team": "Chelsea", "fixture_id": None}]
        self.assertEqual(search_fixtures("arsenal", rows)[0]["href"], "/Upcoming_Fixtures")


class TeamAndCompetitionSearchTests(unittest.TestCase):
    def test_a_team_result_counts_its_fixtures_and_links_to_its_profile(self):
        result = search_teams("arsenal", FIXTURES)[0]
        self.assertEqual(result["href"], f"/Teams?team={quote_plus('Arsenal')}")
        self.assertIn("2 fixtures", result["description"])
        self.assertIn("Premier League", result["description"])

    def test_competition_rows_count_seasons_teams_and_fixtures(self):
        rows = competition_rows(FIXTURES)
        self.assertEqual(rows["Premier League"]["fixtures"], 2)
        self.assertEqual(len(rows["Premier League"]["teams"]), 4)

    def test_a_competition_result_links_to_its_hub(self):
        result = search_competitions("premier", FIXTURES)[0]
        self.assertEqual(result["href"], f"/Competitions?competition={quote_plus('Premier League')}")
        self.assertIn("2 fixtures", result["description"])


class PredictionSearchTests(unittest.TestCase):
    def test_one_result_per_fixture_even_with_several_stages(self):
        results = search_predictions("arsenal", RECORDS)
        self.assertEqual(len(results), 1)
        self.assertIn("latest stage final", results[0]["description"])
        self.assertEqual(results[0]["href"], f"/Prediction_Lab?fixture={quote_plus('f1')}")

    def test_a_record_without_team_names_still_has_a_title(self):
        results = search_predictions("abc", [{"fixture_id": "abc"}])
        self.assertEqual(results[0]["title"], "abc")


class AllSearchTests(unittest.TestCase):
    def test_group_order_is_stable_and_groups_are_not_empty(self):
        grouped = group_results(search_all("arsenal", fixtures=FIXTURES, records=RECORDS))
        self.assertEqual(list(grouped), [kind for kind in ("Team", "Fixture", "Prediction") if kind in grouped])

    def test_an_empty_query_returns_nothing(self):
        self.assertEqual(search_all("", fixtures=FIXTURES, records=RECORDS), [])

    def test_a_result_line_names_the_kind(self):
        line = describe_result({"kind": "Fixture", "description": "Arsenal vs Chelsea", "meta": "15:00"})
        self.assertTrue(line.startswith("Fixture · "))
        self.assertIn("15:00", line)
