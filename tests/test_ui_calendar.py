"""The calendar places a fixture on the local date of its kick-off."""
from __future__ import annotations

from datetime import date, datetime, UTC

import unittest

import ui_calendar as calendar


ROWS = [
    {"fixture_id": "a", "kickoff_utc": "2026-01-05T23:30:00Z", "core_input_status": "core_inputs_present"},
    {"fixture_id": "b", "kickoff_utc": "2026-01-05T12:00:00Z", "core_input_status": "core_inputs_missing"},
    {"fixture_id": "c", "kickoff_utc": None},
]


class DayGroupTests(unittest.TestCase):
    def test_rows_are_grouped_by_utc_date_by_default(self):
        groups = calendar.day_groups(ROWS)
        self.assertEqual(list(groups), [date(2026, 1, 5)])
        self.assertEqual([row["fixture_id"] for row in groups[date(2026, 1, 5)]], ["b", "a"])

    def test_a_late_kickoff_can_fall_on_the_next_day_in_tokyo(self):
        groups = calendar.day_groups(ROWS, tz_name="Asia/Tokyo")
        self.assertEqual(list(groups), [date(2026, 1, 5), date(2026, 1, 6)])
        self.assertEqual([row["fixture_id"] for row in groups[date(2026, 1, 5)]], ["b"])
        self.assertEqual([row["fixture_id"] for row in groups[date(2026, 1, 6)]], ["a"])

    def test_a_new_york_kickoff_stays_on_the_same_day(self):
        groups = calendar.day_groups(ROWS, tz_name="America/New_York")
        self.assertEqual(list(groups), [date(2026, 1, 5)])

    def test_an_unknown_timezone_falls_back_to_utc(self):
        self.assertEqual(calendar.to_local("2026-01-05T23:30:00Z", "Not/AZone").isoformat(),
                         "2026-01-05T23:30:00+00:00")

    def test_undated_rows_are_reported_and_never_placed(self):
        self.assertEqual([row["fixture_id"] for row in calendar.undated_rows(ROWS)], ["c"])
        self.assertNotIn("c", [row["fixture_id"] for rows in calendar.day_groups(ROWS).values() for row in rows])


class CellTests(unittest.TestCase):
    def test_every_day_in_the_window_has_a_cell(self):
        cells = calendar.day_cells(ROWS, start=date(2026, 1, 4), days=4)
        self.assertEqual([cell["date"] for cell in cells], [date(2026, 1, d) for d in range(4, 8)])
        self.assertEqual([cell["count"] for cell in cells], [0, 2, 0, 0])

    def test_a_cell_counts_fixtures_with_core_inputs(self):
        cells = calendar.day_cells(ROWS, start=date(2026, 1, 5), days=1)
        self.assertEqual(cells[0]["ready"], 1)

    def test_an_empty_day_says_so(self):
        cell = {"count": 0}
        self.assertIn("No fixture", calendar.day_summary(cell))
        self.assertIn("2 fixtures", calendar.day_summary({"count": 2, "ready": 1}))


class MonthTests(unittest.TestCase):
    def test_a_month_grid_starts_on_monday_and_marks_outside_days(self):
        weeks = calendar.month_weeks(ROWS, year=2026, month=1)
        self.assertEqual(weeks[0][0]["date"], date(2025, 12, 29))
        self.assertFalse(weeks[0][0]["in_month"])
        self.assertTrue(any(cell["in_month"] and cell["count"] == 2 for week in weeks for cell in week))
        self.assertTrue(all(len(week) == 7 for week in weeks))

    def test_month_bounds_handle_december(self):
        self.assertEqual(calendar.month_bounds(2026, 12), (date(2026, 12, 1), date(2026, 12, 31)))

    def test_the_default_start_is_today_when_today_has_fixtures(self):
        now = datetime(2026, 1, 5, 9, tzinfo=UTC)
        self.assertEqual(calendar.default_start(ROWS, now=now), date(2026, 1, 5))

    def test_the_default_start_moves_to_the_next_fixture_day(self):
        now = datetime(2026, 1, 1, 9, tzinfo=UTC)
        self.assertEqual(calendar.default_start(ROWS, now=now), date(2026, 1, 5))

    def test_without_fixtures_the_default_start_is_today(self):
        now = datetime(2026, 1, 1, 9, tzinfo=UTC)
        self.assertEqual(calendar.default_start([], now=now), date(2026, 1, 1))
