import unittest
from datetime import datetime, timezone

from prediction_input_quality import build_prediction_input_quality_report


NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)


def profile(team_id):
    return {
        "id": team_id,
        "name": f"Team {team_id}",
        "matches": [
            {
                "fixture_id": f"{team_id}-{index}",
                "date": datetime(2026, 11, 9-index, 12, tzinfo=timezone.utc).isoformat(),
                "goals_for": 1,
                "goals_against": 0,
            }
            for index in range(6)
        ],
        "data_quality": {
            "matches_returned": 6,
            "season_id": 2026,
            "history_collection_fetched_at": NOW.isoformat(),
        },
    }


class StrictHistoryTimestampTests(unittest.TestCase):
    def report(self, home):
        return build_prediction_input_quality_report(
            home, profile(20), home_team_id=10, away_team_id=20, now=NOW,
        )

    def test_timezone_aware_history_passes(self):
        result = self.report(profile(10))
        self.assertTrue(result["prediction_allowed"])
        self.assertEqual(result["status"], "passed")

    def test_naive_match_timestamp_blocks(self):
        home = profile(10)
        home["matches"][0]["date"] = "2026-11-09T12:00:00"
        result = self.report(home)
        self.assertFalse(result["prediction_allowed"])
        self.assertEqual(result["status"], "blocked")

    def test_naive_history_fetch_timestamp_is_not_treated_as_utc(self):
        home = profile(10)
        home["data_quality"]["history_collection_fetched_at"] = "2026-11-10T11:00:00"
        result = self.report(home)
        self.assertTrue(result["prediction_allowed"])
        freshness = next(
            check for check in result["teams"]["home"]["checks"]
            if check["check"] == "history_evidence_freshness"
        )
        self.assertEqual(freshness["status"], "warning")


if __name__ == "__main__":
    unittest.main()
