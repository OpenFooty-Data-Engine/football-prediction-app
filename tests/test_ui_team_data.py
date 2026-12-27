"""Records, form and comparisons count verified results only."""
from __future__ import annotations

from datetime import UTC, datetime

import unittest

import ui_team_data as data

NOW = datetime(2026, 1, 10, 12, tzinfo=UTC)

ROWS = [
    {
        "fixture_id": "f1", "home_team": "Arsenal", "away_team": "Chelsea",
        "home_team_id": "1", "away_team_id": "2", "competition_name": "Premier League",
        "season_name": "2025/26", "kickoff_utc": "2026-01-01T15:00:00Z",
        "core_input_status": "core_inputs_present", "team_statistic_count": 2,
        "player_statistic_count": 20, "home_tactical_profile_present": True,
        "away_tactical_profile_present": False,
    },
    {
        "fixture_id": "f2", "home_team": "Liverpool", "away_team": "Arsenal",
        "competition_name": "Premier League", "season_name": "2025/26",
        "kickoff_utc": "2026-01-05T15:00:00Z",
        "core_input_status": "core_inputs_missing", "team_statistic_count": 0,
        "player_statistic_count": 0, "home_tactical_profile_present": False,
        "away_tactical_profile_present": True,
    },
    {
        "fixture_id": "f3", "home_team": "Arsenal", "away_team": "Liverpool",
        "competition_name": "Premier League", "season_name": "2025/26",
        "kickoff_utc": "2026-01-12T15:00:00Z",
        "core_input_status": "core_inputs_present", "team_statistic_count": 2,
        "player_statistic_count": 22, "home_tactical_profile_present": True,
        "away_tactical_profile_present": True,
    },
    {
        "fixture_id": "f4", "home_team": "Chelsea", "away_team": "Liverpool",
        "competition_name": "Premier League", "season_name": "2025/26",
        "kickoff_utc": "2026-01-20T15:00:00Z",
        "core_input_status": "core_inputs_present",
    },
    {
        "fixture_id": "f5", "home_team": "Arsenal", "away_team": "Everton",
        "competition_name": "FA Cup", "season_name": "2025/26", "kickoff_utc": None,
        "core_input_status": None,
    },
]

RESULTS = [
    {"fixture_id": "f1", "home_score": 2, "away_score": 1, "result_basis": "verified",
     "source_url": "https://example.org/f1", "observed_at": "2026-01-01T17:00:00Z"},
    {"fixture_id": "f2", "home_score": 0, "away_score": 0, "result_basis": "verified",
     "source_url": "https://example.org/f2", "observed_at": "2026-01-05T17:00:00Z"},
    {"fixture_id": "f2", "home_score": 1, "away_score": 1, "result_basis": "verified",
     "source_url": "https://example.org/f2b", "observed_at": "2026-01-05T18:00:00Z"},
    {"fixture_id": "f5", "home_score": 1, "away_score": 0, "result_basis": "verified"},
    {"fixture_id": "f3", "home_score": None, "away_score": None},
]


class TeamListTests(unittest.TestCase):
    def test_teams_are_sorted_and_unique(self):
        self.assertEqual(data.all_teams(ROWS), ["Arsenal", "Chelsea", "Everton", "Liverpool"])

    def test_a_teams_fixtures_are_dated_first_then_undated(self):
        ids = [row["fixture_id"] for row in data.team_fixtures(ROWS, "Arsenal")]
        self.assertEqual(ids, ["f1", "f2", "f3", "f5"])

    def test_side_and_opponent_read_the_right_end(self):
        row = ROWS[1]
        self.assertEqual(data.side_of(row, "Arsenal"), data.AWAY)
        self.assertEqual(data.opponent(row, "Arsenal"), "Liverpool")
        self.assertIsNone(data.side_of(row, "Chelsea"))
        self.assertEqual(data.opponent(row, "Chelsea"), "")

    def test_competitions_and_seasons_come_from_the_fixtures(self):
        self.assertEqual(data.team_competitions(ROWS, "Arsenal"), ["FA Cup", "Premier League"])
        self.assertEqual(data.team_seasons(ROWS, "Arsenal"), ["2025/26"])


class ResultTests(unittest.TestCase):
    def test_a_scoreline_needs_both_goals(self):
        self.assertEqual(data.verified_score({"home_score": 2, "away_score": 1}), (2, 1))
        self.assertIsNone(data.verified_score({"home_score": 2}))
        self.assertIsNone(data.verified_score(None))

    def test_the_newest_result_wins_and_disagreements_are_reported(self):
        newest = data.results_by_fixture(RESULTS)
        self.assertEqual(data.verified_score(newest["f2"]), (0, 0))
        self.assertEqual(data.conflicting_result_fixtures(RESULTS), ["f2"])

    def test_a_home_win_reads_from_either_end(self):
        home = data.match_entry(ROWS[0], RESULTS[0], "Arsenal")
        away = data.match_entry(ROWS[0], RESULTS[0], "Chelsea")
        self.assertEqual((home["outcome"], home["goals_for"], home["goals_against"]), (data.WIN, 2, 1))
        self.assertEqual((away["outcome"], away["goals_for"], away["goals_against"]), (data.LOSS, 1, 2))
        self.assertEqual(home["venue"], data.HOME)
        self.assertEqual(home["source_url"], "https://example.org/f1")

    def test_an_unverified_fixture_is_not_a_match(self):
        self.assertIsNone(data.match_entry(ROWS[2], None, "Arsenal"))
        self.assertNotIn("f3", [m["fixture_id"] for m in data.team_matches(ROWS, RESULTS, "Arsenal")])

    def test_matches_are_newest_first_and_undated_entries_sort_last(self):
        ids = [m["fixture_id"] for m in data.team_matches(ROWS, RESULTS, "Arsenal")]
        self.assertEqual(ids, ["f2", "f1", "f5"])


class FormAndRecordTests(unittest.TestCase):
    def setUp(self):
        self.matches = data.team_matches(ROWS, RESULTS, "Arsenal")

    def test_form_is_the_newest_outcomes(self):
        self.assertEqual(data.form(self.matches), ["draw", "win", "win"])
        self.assertEqual(data.form(self.matches, limit=2), ["draw", "win"])

    def test_the_record_adds_up_and_names_rates(self):
        record = data.record(self.matches)
        self.assertEqual(
            (record["played"], record["wins"], record["draws"], record["losses"]), (3, 2, 1, 0)
        )
        self.assertEqual((record["goals_for"], record["goals_against"]), (3, 1))
        self.assertEqual(record["goal_difference"], 2)
        self.assertEqual(record["goals_for_per_match"], 1.0)
        self.assertEqual(record["win_share"], 0.667)

    def test_an_empty_record_has_no_rates(self):
        record = data.record([])
        self.assertEqual(record["played"], 0)
        self.assertIsNone(record["goals_for_per_match"])
        self.assertIsNone(record["win_share"])

    def test_home_and_away_are_split(self):
        split = data.split_home_away(self.matches)
        self.assertEqual(split[data.HOME]["played"], 2)
        self.assertEqual(split[data.AWAY]["played"], 1)


class HeadToHeadTests(unittest.TestCase):
    def test_verified_meetings_only_and_from_the_named_team(self):
        meetings = data.head_to_head(ROWS, RESULTS, "Arsenal", "Liverpool")
        self.assertEqual([m["fixture_id"] for m in meetings], ["f2"])
        self.assertEqual(meetings[0]["venue"], data.AWAY)

    def test_the_same_team_has_no_head_to_head(self):
        self.assertEqual(data.head_to_head(ROWS, RESULTS, "Arsenal", "Arsenal"), [])


class ComparisonTests(unittest.TestCase):
    def test_a_side_without_verified_matches_is_unknown_not_zero(self):
        rows = data.comparison_metrics(data.team_matches(ROWS, RESULTS, "Arsenal"), [])
        played = rows[0]
        self.assertEqual(played["home"], 3)
        self.assertIsNone(played["away"])
        self.assertTrue(played["away_unknown"])
        self.assertFalse(played["comparable"])

    def test_both_sides_are_comparable_when_both_have_matches(self):
        rows = data.comparison_metrics(
            data.team_matches(ROWS, RESULTS, "Arsenal"),
            data.team_matches(ROWS, RESULTS, "Chelsea"),
        )
        self.assertTrue(rows[0]["comparable"])


class CompletenessTests(unittest.TestCase):
    def test_counts_and_an_explicit_availability_gap(self):
        counts = data.team_completeness(ROWS, "Arsenal")
        self.assertEqual(counts["fixtures"], 4)
        self.assertEqual(counts["core_inputs"], 2)
        self.assertEqual(counts["team_statistics"], 2)
        self.assertEqual(counts["tactical_profiles"], 3)
        self.assertIsNone(counts["availability"])

    def test_upcoming_uses_the_shared_seven_day_window(self):
        windows = data.upcoming_for(ROWS, "Arsenal", now=NOW)
        self.assertEqual([row["fixture_id"] for row in windows["upcoming"]], ["f3"])
        self.assertEqual(windows["later"], [])
        self.assertEqual([row["fixture_id"] for row in windows["undated"]], ["f5"])
        self.assertEqual(len(windows["completed"]), 2)


class CompetitionTests(unittest.TestCase):
    def test_a_hub_counts_teams_fixtures_and_readiness(self):
        hub = data.competition_hub(ROWS, "Premier League")
        self.assertEqual(len(hub["fixtures"]), 4)
        self.assertEqual(hub["teams"], ["Arsenal", "Chelsea", "Liverpool"])
        self.assertEqual(hub["core_ready"], 3)
        self.assertEqual(hub["seasons"], ["2025/26"])

    def test_options_are_ordered_by_fixture_count(self):
        self.assertEqual(data.competition_options(ROWS), ["Premier League", "FA Cup"])

    def test_season_options_are_newest_first(self):
        self.assertEqual(data.season_options(ROWS), ["2025/26"])


class StrengthOfScheduleTests(unittest.TestCase):
    def test_strength_of_schedule_is_not_invented(self):
        value, reason = data.opponent_strength()
        self.assertIsNone(value)
        self.assertIn("not exposed", reason)
