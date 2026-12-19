"""Tests for the viewer-side catalogue filters."""
from __future__ import annotations

import unittest

from picker_filters import (
    ALL_COMPETITIONS,
    SORT_COMPETITION,
    SORT_KICKOFF_EARLIEST,
    SORT_KICKOFF_LATEST,
    SORT_TEAM,
    catalogue_counts,
    competition_options,
    filter_rows,
    sort_rows,
)


def row(home, away, kickoff, competition="epl", ready=True):
    return {
        "home_team_name": home,
        "away_team_name": away,
        "competition_id": competition,
        "kickoff": {"kickoff_at_utc": kickoff},
        "selection_ready": ready,
    }


ROWS = [
    row("Arsenal FC", "Chelsea FC", "2026-12-20T15:00:00Z", "epl"),
    row("Bayern Munchen", "Dortmund", "2026-12-19T17:30:00Z", "bundesliga", ready=False),
    row("AC Milan", "Inter", "", "serie-a"),
]


class CompetitionOptionTests(unittest.TestCase):
    def test_options_are_sorted_and_unique(self):
        self.assertEqual(competition_options(ROWS), ["bundesliga", "epl", "serie-a"])

    def test_missing_and_blank_identifiers_are_dropped(self):
        rows = [{"competition_id": ""}, {"competition_id": None}, {}]

        self.assertEqual(competition_options(rows), [])


class CatalogueCountTests(unittest.TestCase):
    def test_counts_total_and_selectable(self):
        self.assertEqual(catalogue_counts(ROWS), (3, 2))

    def test_non_mapping_rows_are_ignored(self):
        self.assertEqual(catalogue_counts([None, "x", ROWS[0]]), (1, 1))


class FilterTests(unittest.TestCase):
    def test_no_filters_returns_every_row(self):
        self.assertEqual(filter_rows(ROWS), ROWS)

    def test_competition_filter_matches_exactly(self):
        visible = filter_rows(ROWS, competition="bundesliga")

        self.assertEqual([r["home_team_name"] for r in visible], ["Bayern Munchen"])

    def test_team_filter_is_case_insensitive_and_matches_away_teams(self):
        visible = filter_rows(ROWS, team="chelsea")

        self.assertEqual([r["home_team_name"] for r in visible], ["Arsenal FC"])

    def test_team_filter_ignores_surrounding_whitespace(self):
        self.assertEqual(len(filter_rows(ROWS, team="  inter  ")), 1)

    def test_selectable_only_excludes_unready_rows(self):
        visible = filter_rows(ROWS, selectable_only=True)

        self.assertEqual(len(visible), 2)
        self.assertNotIn("Bayern Munchen", [r["home_team_name"] for r in visible])

    def test_filters_combine(self):
        self.assertEqual(filter_rows(ROWS, competition="epl", team="arsenal", selectable_only=True), [ROWS[0]])

    def test_no_match_returns_empty_list(self):
        self.assertEqual(filter_rows(ROWS, team="nobody"), [])


class SortTests(unittest.TestCase):
    def test_earliest_first_puts_undated_rows_last(self):
        ordered = sort_rows(ROWS, SORT_KICKOFF_EARLIEST)

        self.assertEqual(
            [r["home_team_name"] for r in ordered],
            ["Bayern Munchen", "Arsenal FC", "AC Milan"],
        )

    def test_latest_first_puts_undated_rows_last(self):
        ordered = sort_rows(ROWS, SORT_KICKOFF_LATEST)

        self.assertEqual(
            [r["home_team_name"] for r in ordered],
            ["Arsenal FC", "Bayern Munchen", "AC Milan"],
        )

    def test_team_sort_is_case_insensitive(self):
        ordered = sort_rows(ROWS, SORT_TEAM)

        self.assertEqual(
            [r["home_team_name"] for r in ordered],
            ["AC Milan", "Arsenal FC", "Bayern Munchen"],
        )

    def test_competition_sort_breaks_ties_by_kickoff(self):
        rows = [
            row("B", "B2", "2026-12-21T15:00:00Z", "epl"),
            row("A", "A2", "2026-12-20T15:00:00Z", "epl"),
            row("C", "C2", "2026-12-22T15:00:00Z", "bundesliga"),
        ]
        ordered = sort_rows(rows, SORT_COMPETITION)

        self.assertEqual([r["home_team_name"] for r in ordered], ["C", "A", "B"])

    def test_sort_does_not_mutate_the_input(self):
        original = list(ROWS)
        sort_rows(ROWS, SORT_KICKOFF_LATEST)

        self.assertEqual(ROWS, original)

    def test_unknown_sort_option_falls_back_to_kickoff(self):
        ordered = sort_rows(ROWS, "nonsense")

        self.assertEqual([r["home_team_name"] for r in ordered],
                         [r["home_team_name"] for r in sort_rows(ROWS, SORT_KICKOFF_EARLIEST)])

    def test_all_competitions_label_is_not_a_real_identifier(self):
        self.assertEqual(filter_rows(ROWS, competition=ALL_COMPETITIONS), [])


if __name__ == "__main__":
    unittest.main()
