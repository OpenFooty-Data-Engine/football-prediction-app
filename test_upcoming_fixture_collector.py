import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from upcoming_fixture_collector import (
    FIXTURE_INCLUDE,
    collect_upcoming_fixtures,
    build_safe_collection_report,
    normalize_upcoming_fixtures,
    select_highlighted_fixtures,
)


NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)


def fixture(fid, kickoff, *, state="NS", league_id=8, season_id=2026,
            home_id=None, away_id=None):
    home_id = home_id if home_id is not None else fid * 2
    away_id = away_id if away_id is not None else fid * 2 + 1
    return {
        "id": fid,
        "league_id": league_id,
        "season_id": season_id,
        "starting_at_timestamp": int(kickoff.timestamp()),
        "state": {"short_name": state, "name": state},
        "league": {"id": league_id, "name": "Premier League",
                   "country": {"name": "England"}},
        "season": {"id": season_id, "name": "2026/2027"},
        "participants": [
            {"id": home_id, "name": f"Home {home_id}",
             "meta": {"location": "home"}},
            {"id": away_id, "name": f"Away {away_id}",
             "meta": {"location": "away"}},
        ],
    }


class FakeClient:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def fixtures_between_all_pages(self, start_date, end_date, **params):
        self.calls.append((start_date, end_date, params))
        return self.rows


class UpcomingFixtureCollectorTests(unittest.TestCase):
    def test_collects_only_scheduled_fixtures_inside_seven_day_rolling_window(self):
        valid = fixture(1, NOW + timedelta(hours=1))
        past = fixture(2, NOW - timedelta(seconds=1))
        too_late = fixture(3, NOW + timedelta(days=7, seconds=1))
        live = fixture(4, NOW + timedelta(hours=2), state="LIVE")
        result = normalize_upcoming_fixtures(
            [valid, past, too_late, live], now=NOW, window_days=7
        )
        self.assertEqual([row["id"] for row in result["fixtures"]], ["1"])
        self.assertEqual(result["window_days"], 7)
        self.assertEqual(result["excluded"]["outside_window"], 2)
        self.assertEqual(result["excluded"]["not_scheduled"], 1)

    def test_safe_report_breaks_down_fixture_counts_by_competition(self):
        rows = [
            fixture(1, NOW + timedelta(hours=1)),
            fixture(2, NOW + timedelta(hours=2)),
            fixture(3, NOW + timedelta(days=1), league_id=564),
        ]
        result = normalize_upcoming_fixtures(rows, now=NOW)
        report = build_safe_collection_report(result)
        summary = report["competition_summary"]
        self.assertEqual(len(summary), 2)
        premier = next(row for row in summary if row["league_id"] == "8")
        self.assertEqual(premier["competition_name"], "Premier League")
        self.assertEqual(premier["country"], "England")
        self.assertEqual(premier["fixtures_found"], 2)
        self.assertEqual(sum(premier["daily_counts_utc"].values()), 2)
        self.assertNotIn("fixtures", report)
        self.assertNotIn("highlighted_fixtures", report)
        serialized = str(report)
        self.assertNotIn("Home 2", serialized)
        self.assertNotIn('"id": "1"', serialized)

    def test_rejects_fixtures_with_missing_identity_or_kickoff(self):
        missing_team = fixture(1, NOW + timedelta(hours=1))
        missing_team["participants"] = missing_team["participants"][:1]
        missing_competition = fixture(2, NOW + timedelta(hours=2))
        missing_competition.pop("league_id")
        missing_competition["league"] = {}
        missing_kickoff = fixture(3, NOW + timedelta(hours=3))
        missing_kickoff.pop("starting_at_timestamp")
        missing_kickoff.pop("starting_at", None)
        result = normalize_upcoming_fixtures(
            [missing_team, missing_competition, missing_kickoff],
            now=NOW,
        )
        self.assertEqual(result["fixtures"], [])
        self.assertEqual(result["excluded"]["missing_home_or_away"], 1)
        self.assertEqual(result["excluded"]["missing_competition_or_season"], 1)
        self.assertEqual(result["excluded"]["missing_or_invalid_kickoff"], 1)

    def test_deduplicates_provider_fixture_ids_and_orders_by_kickoff(self):
        later = fixture(2, NOW + timedelta(hours=3))
        earlier = fixture(1, NOW + timedelta(hours=1))
        duplicate = fixture(1, NOW + timedelta(hours=2))
        result = normalize_upcoming_fixtures(
            [later, earlier, duplicate], now=NOW
        )
        self.assertEqual([row["id"] for row in result["fixtures"]], ["1", "2"])
        self.assertEqual(result["excluded"]["duplicate_fixture_id"], 1)

    def test_reports_every_valid_fixture_without_daily_targets(self):
        rows = [
            fixture(index + 1, NOW + timedelta(minutes=index + 1), league_id=8 + index % 3)
            for index in range(175)
        ]
        result = normalize_upcoming_fixtures(rows, now=NOW)
        self.assertEqual(result["fixtures_found"], 175)
        self.assertEqual(result["highlighted_count"], 175)
        self.assertEqual(len(result["fixtures"]), 175)
        self.assertEqual(len(result["highlighted_fixtures"]), 175)
        self.assertEqual(result["competitions_found"], 3)
        self.assertEqual(sum(result["daily_fixture_counts_utc"].values()), 175)
        self.assertEqual(result["partial_boundary_days_utc"], {
            "2026-11-10": 175, "2026-11-17": 0,
        })
        self.assertNotIn("daily_target", result)
        self.assertNotIn("target_met", result)
        self.assertNotIn("target_shortfall", result)

    def test_highlights_major_leagues_before_earlier_lower_tier_fixtures(self):
        major_earlier = fixture(1, NOW + timedelta(hours=2), league_id=8)
        major_earlier["league"]["name"] = "Premier League"
        lower_tier_earlier = fixture(2, NOW + timedelta(hours=1), league_id=99)
        lower_tier_earlier["league"]["name"] = "Kenyan Premier League"
        result = normalize_upcoming_fixtures(
            [lower_tier_earlier, major_earlier], now=NOW
        )
        self.assertEqual(result["highlighted_fixtures"][0]["id"], "1")
        self.assertEqual(result["highlighted_fixtures"][0]["highlight_priority"], 1)
        self.assertEqual(result["fixtures_found"], 2)
        self.assertEqual(result["highlighted_count"], 2)

    def test_highlight_selection_includes_all_fixtures_and_keeps_major_tier_order(self):
        rows = []
        for index in range(175):
            row = fixture(index + 1, NOW + timedelta(minutes=index + 1))
            row["league"]["name"] = (
                "UEFA Champions League" if index < 8 else "Unknown Competition"
            )
            rows.append(row)
        result = normalize_upcoming_fixtures(rows, now=NOW)
        self.assertEqual(result["fixtures_found"], 175)
        self.assertEqual(result["highlighted_count"], 175)
        self.assertEqual(len(result["highlighted_fixtures"]), 175)
        self.assertTrue(all(
            row["highlight_priority"] == 1
            for row in result["highlighted_fixtures"][:8]
        ))
        self.assertTrue(all(row["is_highlighted"] for row in result["fixtures"]))

    def test_postponed_fixture_with_new_kickoff_is_retained_in_window(self):
        postponed = fixture(77, NOW + timedelta(days=2), state="Postponed")
        result = normalize_upcoming_fixtures([postponed], now=NOW, window_days=7)
        self.assertEqual(result["fixtures_found"], 1)
        self.assertEqual(result["fixtures"][0]["id"], "77")
        self.assertEqual(result["fixtures"][0]["state"]["short_name"], "Postponed")

    def test_rejects_window_longer_than_one_week(self):
        with self.assertRaises(ValueError):
            normalize_upcoming_fixtures([], now=NOW, window_days=8)

    def test_legacy_sportmonks_collector_is_retired(self):
        client = FakeClient([fixture(10, NOW + timedelta(hours=2))])
        with self.assertRaisesRegex(RuntimeError, "not an approved future-fixture"):
            collect_upcoming_fixtures(
                client=client, now=NOW, database_url="postgresql://example"
            )
        self.assertEqual(client.calls, [])

    def test_unimplemented_future_fixture_provider_fails_closed(self):
        client = FakeClient([])
        with patch(
            "upcoming_fixture_collector.default_provider_registry"
        ) as registry_factory:
            registry_factory.return_value.primary_sources.return_value = [
                "livescore_football", "openligadb"
            ]
            with self.assertRaisesRegex(RuntimeError, "not an approved future-fixture"):
                collect_upcoming_fixtures(client=client, now=NOW)
        self.assertEqual(client.calls, [])

    def test_invalid_window_is_rejected_before_provider_call(self):
        client = FakeClient([])
        with self.assertRaises(ValueError):
            collect_upcoming_fixtures(client=client, now=NOW, window_days=8)
        self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
