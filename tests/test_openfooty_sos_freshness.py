import unittest

from openfooty_sos_freshness import assess_openfooty_sos_freshness


def selected(retrieved="2026-12-02T11:00:00Z"):
    return {
        "provenance": {"retrieved_at_utc": retrieved},
        "schedule_evidence": {"retrieved_at_utc": retrieved},
    }


def sos(retrieved="2026-12-02T11:00:00Z"):
    provenance = [{"retrieved_at_utc": retrieved}]
    return {
        "target_fixture": {"retrieved_at_utc": retrieved},
        "home_team": {"provenance": provenance, "opponents": []},
        "away_team": {"provenance": provenance, "opponents": []},
    }


class OpenFootySoSFreshnessTests(unittest.TestCase):
    def assess(self, feature=None, fixture=None, at="2026-12-02T12:00:00Z"):
        return assess_openfooty_sos_freshness(
            sos_feature=feature or sos(),
            selected_fixture=fixture or selected(),
            assessment_time_utc=at,
        )

    def test_all_source_observations_within_24_hours_are_fresh(self):
        result = self.assess()
        self.assertEqual(result["status"], "fresh")
        self.assertEqual(result["limit_hours"], 24)
        self.assertEqual(result["observations_checked"], 5)
        self.assertFalse(result["feature_eligible"])

    def test_any_history_observation_older_than_24_hours_blocks(self):
        result = self.assess(feature=sos("2026-12-01T11:59:00Z"))
        self.assertEqual(result["status"], "stale")
        self.assertGreater(result["stale_observations"][0]["age_hours"], 24)

    def test_missing_schedule_timestamp_is_unknown(self):
        fixture = selected()
        fixture["schedule_evidence"] = None
        result = self.assess(fixture=fixture)
        self.assertEqual(result["status"], "unknown")
        self.assertIn("selected_fixture_schedule", result["missing_observations"])

    def test_future_timestamp_blocks(self):
        result = self.assess(feature=sos("2026-12-03T00:00:00Z"))
        self.assertEqual(result["status"], "future_timestamp")

    def test_naive_timestamp_is_unknown(self):
        result = self.assess(fixture=selected("2026-12-02T11:00:00"))
        self.assertEqual(result["status"], "unknown")
        self.assertIn("selected_fixture_source", result["missing_observations"])

    def test_empty_history_provenance_is_unknown(self):
        feature = sos()
        feature["home_team"]["provenance"] = []
        result = self.assess(feature=feature)
        self.assertEqual(result["status"], "unknown")
        self.assertIn("home_team_history_provenance", result["missing_observations"])


if __name__ == "__main__":
    unittest.main()
