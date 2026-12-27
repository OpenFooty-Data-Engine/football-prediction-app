"""Dashboard snapshot and readiness rules, on fabricated catalogue rows."""
from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

from ui_dashboard import catalogue_snapshot, readiness_snapshot
from utc_time import as_utc

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def row(kickoff, ready=True):
    return {
        "kickoff_utc": kickoff,
        "home_team": "A",
        "away_team": "B",
        "competition_name": "League",
        "core_input_status": "core_inputs_present" if ready else "core_inputs_missing",
        "team_statistic_count": 1,
        "player_statistic_count": 0,
    }


def _utc(moment):
    return moment.isoformat().replace("+00:00", "Z")


class CatalogueSnapshotTests(unittest.TestCase):
    def test_the_window_splits_upcoming_later_past_and_undated(self):
        snapshot = catalogue_snapshot(
            [
                row(_utc(NOW + timedelta(days=3))),
                row(_utc(NOW + timedelta(days=10))),
                row(_utc(NOW - timedelta(days=1))),
                row(None),
                "not-a-row",
            ],
            now=NOW,
        )
        self.assertEqual(snapshot["total"], 4)
        self.assertEqual(snapshot["upcoming"], 1)
        self.assertEqual(snapshot["later"], 1)
        self.assertEqual(snapshot["past"], 1)
        self.assertEqual(snapshot["undated"], 1)
        self.assertEqual(
            snapshot["total"],
            snapshot["upcoming"] + snapshot["later"] + snapshot["past"] + snapshot["undated"],
        )

    def test_later_fixtures_do_not_feed_the_ready_count(self):
        snapshot = catalogue_snapshot([row(_utc(NOW + timedelta(days=10)))], now=NOW)
        self.assertEqual(snapshot["upcoming"], 0)
        self.assertEqual(snapshot["later"], 1)
        self.assertEqual(snapshot["ready_upcoming"], 0)
        self.assertEqual(snapshot["awaiting_data"], 0)

    def test_next_kickoff_is_the_nearest_future_even_when_windowed(self):
        snapshot = catalogue_snapshot(
            [
                row(_utc(NOW + timedelta(days=10))),
                row(_utc(NOW + timedelta(days=2))),
            ],
            now=NOW,
        )
        self.assertEqual(snapshot["upcoming"], 1)
        self.assertEqual(snapshot["later"], 1)
        self.assertEqual(snapshot["next_kickoff_utc"], as_utc(NOW + timedelta(days=2)))

    def test_no_rows_leaves_every_count_unknown(self):
        snapshot = catalogue_snapshot(None, now=NOW)
        self.assertIsNone(snapshot["total"])
        self.assertIsNone(snapshot["later"])


class ReadinessSnapshotTests(unittest.TestCase):
    def test_only_later_fixtures_are_named_instead_of_all_past(self):
        catalogue = catalogue_snapshot([row(_utc(NOW + timedelta(days=10)))], now=NOW)
        readiness = readiness_snapshot(catalogue)
        self.assertEqual(readiness["state"], "zero")
        self.assertIn("next 7 days", readiness["headline"])
        self.assertIn("1 fixture kicks", readiness["detail"])
        self.assertNotIn("already kicked off", readiness["detail"])

    def test_later_plural_form(self):
        catalogue = catalogue_snapshot(
            [
                row(_utc(NOW + timedelta(days=10))),
                row(_utc(NOW + timedelta(days=11))),
            ],
            now=NOW,
        )
        readiness = readiness_snapshot(catalogue)
        self.assertIn("2 fixtures kick off", readiness["detail"])

    def test_all_fixtures_past_state(self):
        catalogue = catalogue_snapshot([row(_utc(NOW - timedelta(days=5)))], now=NOW)
        readiness = readiness_snapshot(catalogue)
        self.assertEqual(readiness["state"], "zero")
        self.assertIn("already kicked off", readiness["detail"])

    def test_ready_counts_use_the_window(self):
        catalogue = catalogue_snapshot(
            [
                row(_utc(NOW + timedelta(days=1)), ready=True),
                row(_utc(NOW + timedelta(days=2)), ready=False),
            ],
            now=NOW,
        )
        readiness = readiness_snapshot(catalogue)
        self.assertEqual(readiness["state"], "partial")
        self.assertIn("next 7 days", readiness["headline"])


if __name__ == "__main__":
    unittest.main()