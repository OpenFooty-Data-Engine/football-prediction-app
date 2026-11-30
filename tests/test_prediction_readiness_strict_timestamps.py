import unittest
from datetime import datetime, timezone

from prediction_readiness import build_prediction_readiness


NOW = datetime(2026, 11, 7, 12, 0, tzinfo=timezone.utc)


def profile(name):
    return {
        "name": name,
        "matches": [{"goals_for": 1, "goals_against": 0} for _ in range(10)],
        "data_quality": {"matches_returned": 10},
    }


def fixture():
    return {
        "id": 123,
        "season_id": 2026,
        "starting_at_timestamp": int(datetime(2026, 11, 8, 15, tzinfo=timezone.utc).timestamp()),
        "state": {"short_name": "NS"},
        "fixture_details_fetched_at": "2026-11-07T11:30:00Z",
        "participants": [
            {"id": 10, "meta": {"location": "home"}},
            {"id": 20, "meta": {"location": "away"}},
        ],
    }


class StrictPredictionReadinessTimestampTests(unittest.TestCase):
    def report(self, row):
        return build_prediction_readiness(
            profile("Home"), profile("Away"),
            selected_fixture=row, home_team_id=10, away_team_id=20,
            season_id=2026, now=NOW,
        )

    def test_timezone_aware_future_fixture_with_fresh_fetch_is_ready(self):
        result = self.report(fixture())
        self.assertTrue(result["fixture"]["verified"])
        self.assertEqual(result["fixture"]["source_freshness"], "fresh")
        self.assertEqual(result["overall_status"], "ready")

    def test_naive_fixture_kickoff_is_not_verified(self):
        row = fixture()
        row.pop("starting_at_timestamp")
        row["starting_at"] = "2026-11-08T15:00:00"
        result = self.report(row)
        self.assertFalse(result["fixture"]["verified"])
        self.assertIn(
            "kickoff is missing, invalid or not in the future",
            result["fixture"]["reason"],
        )

    def test_naive_fetch_timestamp_is_unknown_and_not_ready(self):
        row = fixture()
        row["fixture_details_fetched_at"] = "2026-11-07T11:30:00"
        result = self.report(row)
        self.assertEqual(result["fixture"]["source_freshness"], "unknown")
        self.assertEqual(result["overall_status"], "fixture_freshness_unverified")

    def test_missing_fetch_timestamp_is_unknown_and_not_ready(self):
        row = fixture()
        row.pop("fixture_details_fetched_at")
        result = self.report(row)
        self.assertEqual(result["fixture"]["source_freshness"], "unknown")
        self.assertEqual(result["overall_status"], "fixture_freshness_unverified")

    def test_stale_fetch_timestamp_is_not_ready(self):
        row = fixture()
        row["fixture_details_fetched_at"] = "2026-11-06T11:59:59Z"
        result = self.report(row)
        self.assertEqual(result["fixture"]["source_freshness"], "stale")
        self.assertEqual(result["overall_status"], "fixture_freshness_unverified")


if __name__ == "__main__":
    unittest.main()
