"""Boundary and partition rules for the shared "upcoming" definition."""
from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from typing import Any, Mapping

from fixture_windows import (
    UPCOMING_WINDOW_DAYS,
    is_upcoming,
    split_by_kickoff,
    upcoming_bounds,
)

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def row(kickoff: Any) -> dict:
    return {"kickoff_utc": kickoff, "home_team": "A", "away_team": "B"}


def _utc(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


class WindowBoundaryTests(unittest.TestCase):
    def test_window_ends_inclusively(self):
        self.assertTrue(is_upcoming(row(_utc(NOW)), now=NOW))
        self.assertTrue(
            is_upcoming(row(_utc(NOW + timedelta(days=7))), now=NOW)
        )

    def test_fixtures_one_second_outside_are_excluded(self):
        self.assertFalse(is_upcoming(row(_utc(NOW - timedelta(seconds=1))), now=NOW))
        self.assertFalse(
            is_upcoming(
                row(_utc(NOW + timedelta(days=7) + timedelta(seconds=1))), now=NOW
            )
        )

    def test_naive_kickoff_is_read_as_utc(self):
        naive = (NOW + timedelta(days=1)).replace(tzinfo=None).isoformat()
        self.assertTrue(is_upcoming(row(naive), now=NOW))

    def test_junk_and_missing_kickoffs_are_never_upcoming(self):
        self.assertFalse(is_upcoming(row("not a time"), now=NOW))
        self.assertFalse(is_upcoming(row(None), now=NOW))
        self.assertFalse(is_upcoming(row(""), now=NOW))
        self.assertFalse(is_upcoming("not-a-row", now=NOW))

    def test_upcoming_bounds_span_seven_days(self):
        start, end = upcoming_bounds(NOW)
        self.assertEqual(start, NOW)
        self.assertEqual(end - start, timedelta(days=UPCOMING_WINDOW_DAYS))


class SplitByKickoffTests(unittest.TestCase):
    def test_parts_add_up_to_the_mapping_rows(self):
        rows = [
            row(_utc(NOW + timedelta(days=3))),
            row(_utc(NOW + timedelta(days=10))),
            row(_utc(NOW - timedelta(days=1))),
            row(None),
            "not-a-row",
        ]
        parts = split_by_kickoff(rows, now=NOW)
        mapping_rows = sum(isinstance(item, Mapping) for item in rows)
        self.assertEqual(len(parts["upcoming"]), 1)
        self.assertEqual(len(parts["later"]), 1)
        self.assertEqual(len(parts["past"]), 1)
        self.assertEqual(len(parts["undated"]), 1)
        self.assertEqual(
            len(parts["upcoming"])
            + len(parts["later"])
            + len(parts["past"])
            + len(parts["undated"]),
            mapping_rows,
        )

    def test_window_boundaries_fall_in_upcoming_and_later(self):
        parts = split_by_kickoff(
            [
                row(_utc(NOW)),
                row(_utc(NOW + timedelta(days=7))),
                row(_utc(NOW + timedelta(days=7) + timedelta(seconds=1))),
            ],
            now=NOW,
        )
        self.assertEqual(len(parts["upcoming"]), 2)
        self.assertEqual(len(parts["later"]), 1)
        self.assertEqual(parts["past"], [])
        self.assertEqual(parts["undated"], [])

    def test_none_rows_yield_empty_parts(self):
        parts = split_by_kickoff(None, now=NOW)
        self.assertEqual(parts, {"upcoming": [], "later": [], "past": [], "undated": []})


if __name__ == "__main__":
    unittest.main()