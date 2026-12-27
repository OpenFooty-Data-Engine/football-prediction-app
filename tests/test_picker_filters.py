"""Tests for the viewer-side catalogue filters and sort order."""
from __future__ import annotations

import unittest
from datetime import UTC, datetime

from ui_shared import (
    ALL_COMPETITIONS,
    ALL_PERIODS,
    PERIOD_COMPLETED,
    PERIOD_UPCOMING,
    SORT_COMPETITION,
    SORT_KICKOFF_EARLIEST,
    SORT_KICKOFF_LATEST,
    SORT_TEAM,
    catalogue_counts,
    competition_options,
    filter_rows,
    sort_rows,
    upcoming_count,
)

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def row(home, away, kickoff, competition="Premier League", status="scheduled", ready=True):
    return {
        "home_team": home,
        "away_team": away,
        "competition_name": competition,
        "kickoff_utc": kickoff,
        "lifecycle_status": status,
        "selection_ready": ready,
    }


ROWS = [
    row("Arsenal", "Chelsea", "2026-12-20T15:00:00Z"),
    row("Bayern", "Dortmund", "2026-12-19T17:30:00Z", "Bundesliga", ready=False),
    row("AC Milan", "Inter", "", "Serie A"),
    row("Real Madrid", "Barcelona", "2026-12-01T20:00:00Z", "La Liga", "completed"),
]


class CompetitionOptionTests(unittest.TestCase):
    def test_options_are_sorted_and_unique(self):
        self.assertEqual(
            competition_options(ROWS),
            ["Bundesliga", "La Liga", "Premier League", "Serie A"],
        )

    def test_missing_and_blank_names_are_dropped(self):
        self.assertEqual(competition_options([{}, {"competition_name": ""}, "junk"]), [])

    def test_counts_split_total_from_selectable(self):
        self.assertEqual(catalogue_counts(ROWS), (4, 3))


class FilterTests(unittest.TestCase):
    def test_competition_filter_matches_exactly(self):
        self.assertEqual(
            filter_rows(ROWS, competition="Bundesliga"), [ROWS[1]]
        )

    def test_the_all_competitions_label_matches_everything(self):
        self.assertEqual(len(filter_rows(ROWS, competition=ALL_COMPETITIONS)), 4)

    def test_team_filter_is_case_insensitive_and_matches_away_teams(self):
        self.assertEqual(filter_rows(ROWS, team="arsenal"), [ROWS[0]])
        self.assertEqual(filter_rows(ROWS, team="  barcelona "), [ROWS[3]])

    def test_completed_period_selects_by_lifecycle_status(self):
        self.assertEqual(filter_rows(ROWS, period=PERIOD_COMPLETED), [ROWS[3]])

    def test_upcoming_period_compares_instants_not_text(self):
        # The 7-day window is inclusive at both ends: exactly now+7d counts,
        # exactly now-1s and now+7d+1s do not, and a naive kick-off reads as UTC.
        rows = [
            row("Window", "FC", "2026-12-22T11:59:00Z"),  # now+7d-1m
            row("Boundary", "FC", "2026-12-22T12:00:00Z"),  # now+7d exactly
            row("OneSecond", "FC", "2026-12-22T12:00:01Z"),  # now+7d+1s
            row("Later", "FC", "2026-12-25T15:00:00Z"),  # now+10d
            row("Past", "FC", "2026-12-01T15:00:00Z"),
            row("Naive", "FC", "2026-12-20T15:00:00"),  # read as UTC, inside
            row("Garbage", "FC", "not a time"),
            row("Missing", "FC", None),
        ]

        visible = filter_rows(rows, period=PERIOD_UPCOMING, now=NOW)

        self.assertEqual(
            [item["home_team"] for item in visible], ["Window", "Boundary", "Naive"]
        )

    def test_all_fixtures_label_applies_no_period_filter(self):
        self.assertEqual(len(filter_rows(ROWS, period=ALL_PERIODS, now=NOW)), 4)

    def test_selectable_only_excludes_unready_rows(self):
        self.assertNotIn(ROWS[1], filter_rows(ROWS, selectable_only=True))

    def test_filters_combine(self):
        self.assertEqual(
            filter_rows(ROWS, competition="Premier League", team="chelsea", now=NOW),
            [ROWS[0]],
        )


class SortTests(unittest.TestCase):
    def test_earliest_first_puts_undated_rows_last(self):
        ordered = sort_rows(ROWS, SORT_KICKOFF_EARLIEST)

        self.assertEqual(
            [item["home_team"] for item in ordered],
            ["Real Madrid", "Bayern", "Arsenal", "AC Milan"],
        )

    def test_latest_first_reverses_the_dated_rows_and_keeps_undated_last(self):
        ordered = sort_rows(ROWS, SORT_KICKOFF_LATEST)

        self.assertEqual(
            [item["home_team"] for item in ordered],
            ["Arsenal", "Bayern", "Real Madrid", "AC Milan"],
        )

    def test_sorting_uses_instants_across_a_non_utc_offset(self):
        rows = [
            row("Offset", "FC", "2026-12-20T13:00:00+01:00"),  # 12:00 UTC
            row("Utc", "FC", "2026-12-20T12:30:00Z"),  # later
        ]

        ordered = sort_rows(rows, SORT_KICKOFF_EARLIEST)

        self.assertEqual([item["home_team"] for item in ordered], ["Offset", "Utc"])

    def test_team_sort_is_case_insensitive(self):
        ordered = sort_rows(ROWS, SORT_TEAM)

        self.assertEqual(
            [item["home_team"] for item in ordered],
            ["AC Milan", "Arsenal", "Bayern", "Real Madrid"],
        )

    def test_competition_sort_breaks_ties_by_kickoff(self):
        rows = [
            row("B", "FC", "2026-12-20T15:00:00Z", "League"),
            row("A", "FC", "2026-12-19T15:00:00Z", "League"),
            row("C", "FC", "2026-12-21T15:00:00Z", "Cup"),
        ]

        ordered = sort_rows(rows, SORT_COMPETITION)

        self.assertEqual([item["home_team"] for item in ordered], ["C", "A", "B"])

    def test_sorting_does_not_mutate_the_caller_list(self):
        original = list(ROWS)

        sort_rows(ROWS, SORT_KICKOFF_LATEST)

        self.assertEqual(ROWS, original)

    def test_an_unknown_option_falls_back_to_earliest_first(self):
        self.assertEqual(
            sort_rows(ROWS, "nonsense"), sort_rows(ROWS, SORT_KICKOFF_EARLIEST)
        )


if __name__ == "__main__":
    unittest.main()


class UpcomingCountTests(unittest.TestCase):
    """The UI must be able to tell "no upcoming fixtures" from "filtered out"."""

    NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)

    def _rows(self):
        return [
            {"kickoff_utc": "2026-12-10T20:00:00Z", "home_team": "A", "away_team": "B"},
            {"kickoff_utc": "2026-12-20T20:00:00Z", "home_team": "C", "away_team": "D"},
            {"kickoff_utc": "2026-12-20T20:00:00+00:00", "home_team": "E", "away_team": "F"},
            {"kickoff_utc": "2026-12-28T20:00:00Z", "home_team": "I", "away_team": "J"},  # beyond the 7-day window
            {"kickoff_utc": None, "home_team": "G", "away_team": "H"},
            "not-a-row",
        ]

    def test_kickoffs_within_the_7_day_window_are_counted(self):
        self.assertEqual(upcoming_count(self._rows(), now=self.NOW), 2)

    def test_an_all_completed_catalogue_reports_no_upcoming_rows(self):
        rows = [row for row in self._rows() if isinstance(row, dict)]
        rows = [row for row in rows if upcoming_count([row], now=self.NOW) == 0]
        self.assertEqual(upcoming_count(rows, now=self.NOW), 0)

    def test_the_count_ignores_the_other_filters(self):
        rows = self._rows()
        self.assertEqual(
            upcoming_count(rows, now=self.NOW),
            len(filter_rows(rows, period=PERIOD_UPCOMING, now=self.NOW)),
        )
