import unittest
from unittest.mock import Mock

from data_layer2 import _standings_rank_map, collect_team_profile
from form_analyzer import venue_rating


class Layer2NormalizationTests(unittest.TestCase):
    def test_standings_are_normalized_within_competition(self):
        rows = [{
            "league": {
                "standings": [[
                    {"rank": 1, "team": {"id": 10}},
                    {"rank": 2, "team": {"id": 20}},
                    {"rank": 3, "team": {"id": 30}},
                ]]
            }
        }]
        result = _standings_rank_map(rows)
        self.assertEqual(result[10], 100.0)
        self.assertAlmostEqual(result[20], 200.0 / 3)
        self.assertAlmostEqual(result[30], 100.0 / 3)

    def test_venue_rating_uses_latest_five_sixty_percent_weight(self):
        latest_wins = [
            {"venue": "home", "goals_for": 2, "goals_against": 0}
            for _ in range(5)
        ]
        previous_losses = [
            {"venue": "home", "goals_for": 0, "goals_against": 2}
            for _ in range(5)
        ]
        self.assertEqual(venue_rating(latest_wins + previous_losses, "home"), 60.0)
        self.assertEqual(venue_rating(previous_losses + latest_wins, "home"), 40.0)

    def test_venue_rating_keeps_recency_positions_before_venue_filtering(self):
        matches = [
            {"venue": "away", "goals_for": 0, "goals_against": 1},
            {"venue": "home", "goals_for": 2, "goals_against": 0},
            {"venue": "away", "goals_for": 0, "goals_against": 1},
            {"venue": "home", "goals_for": 2, "goals_against": 0},
            {"venue": "away", "goals_for": 0, "goals_against": 1},
            {"venue": "home", "goals_for": 0, "goals_against": 2},
            {"venue": "away", "goals_for": 0, "goals_against": 1},
            {"venue": "home", "goals_for": 0, "goals_against": 2},
            {"venue": "away", "goals_for": 0, "goals_against": 1},
            {"venue": "home", "goals_for": 0, "goals_against": 2},
        ]
        # Home results are two recent wins (weight 0.24) and three older
        # losses (weight 0.24), so the recency-aware venue rating is 50%.
        self.assertEqual(venue_rating(matches, "home"), 50.0)

    def test_history_is_sorted_by_absolute_utc_kickoff_not_timestamp_text(self):
        client = Mock()
        client.last_fixtures.return_value = [
            {
                "fixture": {"id": 1, "date": "2026-11-02T00:30:00+03:00", "status": {"short": "FT"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 2, "name": "B"}},
                "goals": {"home": 1, "away": 0},
            },
            {
                "fixture": {"id": 2, "date": "2026-11-01T23:00:00Z", "status": {"short": "FT"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 3, "name": "C"}},
                "goals": {"home": 2, "away": 0},
            },
        ]
        client.injuries.return_value = []
        client.next_fixture.return_value = None
        result = collect_team_profile(
            client, {"id": 1, "name": "A"}, 39, 2026, [], include_match_statistics=False
        )
        self.assertEqual([row["fixture_id"] for row in result["matches"]], [2, 1])
        self.assertEqual(result["data_quality"]["season_id"], 2026)

    def test_non_final_fixtures_are_excluded(self):
        client = Mock()
        client.last_fixtures.return_value = [
            {
                "fixture": {"id": 1, "date": "2026-11-01T15:00:00+00:00", "status": {"short": "FT"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 2, "name": "B"}},
                "goals": {"home": 2, "away": 1},
            },
            {
                "fixture": {"id": 2, "date": "2026-11-08T15:00:00+00:00", "status": {"short": "NS"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 2, "name": "B"}},
                "goals": {"home": None, "away": None},
            },
        ]
        client.injuries.return_value = []
        client.next_fixture.return_value = None
        profile = collect_team_profile(
            client, {"id": 1, "name": "A"}, 39, 2026, [], include_match_statistics=False
        )
        self.assertEqual(profile["data_quality"]["matches_returned"], 1)
        self.assertEqual(profile["matches"][0]["fixture_id"], 1)


    def test_fetches_wider_candidate_window_then_selects_ten_latest_valid_matches(self):
        client = Mock()
        fixtures = []
        for fixture_id in range(1, 13):
            date = (
                f"2026-11-{fixture_id:02d}T15:00:00"
                if fixture_id >= 11
                else f"2026-11-{fixture_id:02d}T15:00:00Z"
            )
            fixtures.append({
                "fixture": {
                    "id": fixture_id, "date": date,
                    "status": {"short": "FT"},
                },
                "teams": {
                    "home": {"id": 1, "name": "A"},
                    "away": {"id": fixture_id + 1, "name": f"Opponent {fixture_id}"},
                },
                "goals": {"home": 2, "away": 1},
            })
        client.last_fixtures.return_value = fixtures
        client.fixture_statistics.return_value = []
        client.injuries.return_value = []
        client.next_fixture.return_value = None

        profile = collect_team_profile(
            client, {"id": 1, "name": "A"}, 39, 2026, [],
            include_match_statistics=True,
        )

        client.last_fixtures.assert_called_once_with(1, 2026, last=20, league_id=39)
        self.assertEqual(
            [row["fixture_id"] for row in profile["matches"]],
            list(range(10, 0, -1)),
        )
        self.assertEqual(client.fixture_statistics.call_count, 10)
        self.assertEqual(profile["data_quality"]["matches_returned"], 10)
        self.assertEqual(profile["data_quality"]["history_candidate_window"], 20)
        self.assertFalse(profile["data_quality"]["history_candidate_window_exhausted"])
        self.assertEqual(profile["data_quality"]["history_shortfall"], 0)


    def test_conflicting_api_football_statistic_duplicates_are_excluded_with_provenance(self):
        from data_layer2 import _stat_map_with_diagnostics

        rows = [
            {
                "team": {"id": 1},
                "statistics": [
                    {"type": "Ball Possession", "value": "55%"},
                    {"type": "Total Shots", "value": 12},
                    {"type": "Total Shots", "value": 14},
                ],
            },
            {
                "team": {"id": 2},
                "statistics": [{"type": "Ball Possession", "value": "45%"}],
            },
        ]
        statistics, conflicts, provenance = _stat_map_with_diagnostics(rows, 1)

        self.assertEqual(statistics, {"Ball Possession": "55%"})
        self.assertEqual(conflicts, ["Total Shots"])
        self.assertEqual(len(provenance), 3)
        self.assertTrue(all(row["provider"] == "api_football" for row in provenance))
        self.assertTrue(all(row["team_id"] == 1 for row in provenance))


    def test_api_football_profile_rejects_fractional_boolean_and_negative_scores(self):
        client = Mock()
        client.last_fixtures.return_value = [
            {
                "fixture": {"id": 1, "date": "2026-11-01T15:00:00Z", "status": {"short": "FT"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 2, "name": "B"}},
                "goals": {"home": 2.5, "away": 1},
            },
            {
                "fixture": {"id": 2, "date": "2026-11-02T15:00:00Z", "status": {"short": "FT"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 3, "name": "C"}},
                "goals": {"home": True, "away": 0},
            },
            {
                "fixture": {"id": 3, "date": "2026-11-03T15:00:00Z", "status": {"short": "FT"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 4, "name": "D"}},
                "goals": {"home": -1, "away": 0},
            },
            {
                "fixture": {"id": 4, "date": "2026-11-04T15:00:00Z", "status": {"short": "FT"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 5, "name": "E"}},
                "goals": {"home": "3", "away": "0"},
            },
            {
                "fixture": {"id": 5, "date": "2026-11-05T15:00:00Z", "status": {"short": "FT"}},
                "teams": {"home": {"id": 6, "name": "F"}, "away": {"id": 1, "name": "A"}},
                "goals": {"home": 1.0, "away": 2.0},
            },
        ]
        client.injuries.return_value = []
        client.next_fixture.return_value = None

        profile = collect_team_profile(
            client, {"id": 1, "name": "A"}, 39, 2026, [],
            include_match_statistics=False,
        )

        self.assertEqual([row["fixture_id"] for row in profile["matches"]], [5, 4])
        self.assertEqual(
            [(row["goals_for"], row["goals_against"]) for row in profile["matches"]],
            [(2, 1), (3, 0)],
        )
        self.assertEqual(profile["data_quality"]["invalid_score_count"], 3)
        self.assertEqual(profile["data_quality"]["invalid_score_fixture_ids"], ["1", "2", "3"])


    def test_api_football_profile_excludes_duplicate_and_missing_fixture_ids(self):
        client = Mock()
        client.last_fixtures.return_value = [
            {
                "fixture": {"id": 1, "date": "2026-11-01T15:00:00Z", "status": {"short": "FT"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 2, "name": "B"}},
                "goals": {"home": 2, "away": 1},
            },
            {
                "fixture": {"id": 1, "date": "2026-11-02T15:00:00Z", "status": {"short": "FT"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 3, "name": "C"}},
                "goals": {"home": 3, "away": 0},
            },
            {
                "fixture": {"date": "2026-11-03T15:00:00Z", "status": {"short": "FT"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 4, "name": "D"}},
                "goals": {"home": 1, "away": 0},
            },
            {
                "fixture": {"id": 2, "date": "2026-11-04T15:00:00Z", "status": {"short": "FT"}},
                "teams": {"home": {"id": 1, "name": "A"}, "away": {"id": 5, "name": "E"}},
                "goals": {"home": 1, "away": 0},
            },
        ]
        client.injuries.return_value = []
        client.next_fixture.return_value = None

        profile = collect_team_profile(
            client, {"id": 1, "name": "A"}, 39, 2026, [],
            include_match_statistics=False,
        )

        self.assertEqual([row["fixture_id"] for row in profile["matches"]], [2])
        self.assertEqual(profile["data_quality"]["invalid_fixture_id_count"], 1)
        self.assertEqual(profile["data_quality"]["duplicate_fixture_ids"], ["1"])
        self.assertEqual(profile["data_quality"]["duplicate_fixture_row_count"], 2)


if __name__ == "__main__":
    unittest.main()
