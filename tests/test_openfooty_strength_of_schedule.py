from __future__ import annotations

from datetime import datetime, timedelta, timezone

import unittest

from openfooty_strength_of_schedule import (
    OpenFootyStrengthOfScheduleError,
    adapt_openfooty_strength_of_schedule_feature,
    validate_openfooty_strength_of_schedule_feature,
)


def _stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _provenance(match_id: str, kickoff: datetime, retrieved: datetime) -> dict:
    return {
        "match_id": match_id,
        "season_id": "2026-27",
        "kickoff_utc": _stamp(kickoff),
        "source_id": "offline-test-source",
        "source_record_id": match_id,
        "record_hash": f"sha256-{match_id}",
        "source_url": "https://example.test/matches.json",
        "retrieved_at_utc": _stamp(retrieved),
    }


def _feature() -> dict:
    target_kickoff = datetime(2026, 11, 25, 18, tzinfo=timezone.utc)
    target_retrieved = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)
    home_matches = []
    opponents = []
    home_provenance = []
    for i in range(10):
        match_id = f"team-match-{i}"
        match_kickoff = datetime(2026, 11, 1, 15, tzinfo=timezone.utc) + timedelta(days=i)
        home_matches.append(match_id)
        home_provenance.append(_provenance(
            match_id, match_kickoff, datetime(2026, 11, 24, 12, tzinfo=timezone.utc)
        ))
        opponent = f"O{i}"
        rating_ids = [f"{opponent}-prior-{j}" for j in range(10)]
        rating_provenance = []
        for j, rating_id in enumerate(rating_ids):
            prior_kickoff = datetime(2026, 10, 1, 12, tzinfo=timezone.utc) + timedelta(days=j)
            rating_provenance.append(_provenance(
                rating_id, prior_kickoff, datetime(2026, 10, 31, 11, tzinfo=timezone.utc)
            ))
        opponents.append({
            "team_match_id": match_id,
            "team_match_kickoff_utc": _stamp(match_kickoff),
            "opponent_team_id": opponent,
            "opponent_strength": {
                "opponent_team_id": opponent,
                "as_of_kickoff_utc": _stamp(match_kickoff),
                "required_matches": 10,
                "available_completed_matches": 10,
                "used_match_count": 10,
                "coverage_complete": True,
                "coverage_status": "limited",
                "weighted_points_rate": 0.5,
                "points_per_game": 1.5,
                "ppg_x100": 50.0,
                "rating_basis": "ppg38_x100",
                "rating_window": 38,
                "history_match_ids": rating_ids,
                "history_season_ids": ["2026-27"],
                "provenance": rating_provenance,
                "excluded_history_counts": {},
                "quality_flags": [],
            },
        })
    return {
        "feature_version": "opponent-strength-asof-v2",
        "target_fixture": {
            "fixture_id": "fixture-123",
            "competition_id": "premier-league",
            "season_id": "2026-27",
            "kickoff_utc": _stamp(target_kickoff),
            "source_id": "offline-test-source",
            "source_record_id": "fixture-123",
            "record_hash": "sha256-target",
            "source_url": "https://example.test/fixtures.json",
            "retrieved_at_utc": _stamp(target_retrieved),
        },
        "history_policy": {
            "current_season_id": "2026-27",
            "previous_season_id": "2025-26",
            "active_season_ids": ["2026-27", "2025-26"],
            "target_fixtures_current_season_only": True,
            "opponent_strength_as_of_historical_match_kickoff": True,
            "strict_kickoff_and_retrieval_time_boundaries": True,
            "same_competition_only": True,
            "history_window": 10,
            "minimum_matches": 10,
            "opponent_rating_window": 38,
            "opponent_rating_minimum_matches": 10,
            "opponent_rating_basis": "ppg38_x100",
            "latest_five_weight": 0.6,
            "preceding_five_weight": 0.4,
            "older_season_fallback": False,
            "missing_data_policy": "preserve incomplete coverage; no imputation",
        },
        "as_of_kickoff_utc": _stamp(target_kickoff),
        "home_team": {
            "team_id": "team-home",
            "target_role": "home",
            "required_matches": 10,
            "available_completed_matches": 10,
            "used_match_count": 10,
            "team_history_complete": True,
            "coverage_status": "full",
            "opponent_ratings_complete": True,
            "rated_opponent_count": 10,
            "fully_rated_opponent_count": 10,
            "opponent_coverage_status": "full",
            "opponent_rating_coverage": {"rated": 10, "required": 10, "full": 10},
            "weighted_strength_of_schedule": 0.5,
            "latest_five_weight": 0.6,
            "preceding_five_weight": 0.4,
            "history_match_ids": home_matches,
            "history_season_ids": ["2026-27"],
            "opponents": opponents,
            "provenance": home_provenance,
            "excluded_history_counts": {},
            "quality_flags": [],
        },
        "away_team": {
            "team_id": "team-away",
            "target_role": "away",
            "required_matches": 10,
            "available_completed_matches": 0,
            "used_match_count": 0,
            "team_history_complete": False,
            "coverage_status": "insufficient",
            "opponent_ratings_complete": False,
            "rated_opponent_count": 0,
            "fully_rated_opponent_count": 0,
            "opponent_coverage_status": "insufficient",
            "opponent_rating_coverage": {"rated": 0, "required": 10, "full": 10},
            "weighted_strength_of_schedule": None,
            "latest_five_weight": 0.6,
            "preceding_five_weight": 0.4,
            "history_match_ids": [],
            "history_season_ids": [],
            "opponents": [],
            "provenance": [],
            "excluded_history_counts": {},
            "quality_flags": ["INCOMPLETE_TEAM_LAST_10_HISTORY"],
        },
    }


class OpenFootyStrengthOfScheduleConsumerTests(unittest.TestCase):
    def test_app_accepts_and_preserves_engine_strength_of_schedule_evidence(self):
        feature = _feature()
        validated = validate_openfooty_strength_of_schedule_feature(feature)
        adapted = adapt_openfooty_strength_of_schedule_feature(
            validated,
            expected_fixture_id="fixture-123",
            expected_competition_id="premier-league",
            expected_season_id="2026-27",
            expected_kickoff_utc=feature["target_fixture"]["kickoff_utc"],
            expected_home_team_id="team-home",
            expected_away_team_id="team-away",
        )
        self.assertEqual(adapted["status"], "incomplete")
        self.assertEqual(adapted["home"]["weighted_strength_of_schedule"], 0.5)
        self.assertIsNone(adapted["away"]["weighted_strength_of_schedule"])
        self.assertEqual(adapted["raw_feature"], feature)
        self.assertFalse(adapted["prediction_execution_enabled"])
        self.assertIsNone(adapted["prediction_score"])

    def test_app_rejects_strength_of_schedule_for_another_fixture_or_team(self):
        feature = _feature()
        with self.assertRaisesRegex(OpenFootyStrengthOfScheduleError, "target fixture"):
            adapt_openfooty_strength_of_schedule_feature(
                feature,
                expected_fixture_id="different-fixture",
                expected_competition_id="premier-league",
                expected_season_id="2026-27",
                expected_kickoff_utc=feature["target_fixture"]["kickoff_utc"],
                expected_home_team_id="team-home",
                expected_away_team_id="team-away",
            )
        with self.assertRaisesRegex(OpenFootyStrengthOfScheduleError, "team IDs"):
            adapt_openfooty_strength_of_schedule_feature(
                feature,
                expected_fixture_id="fixture-123",
                expected_competition_id="premier-league",
                expected_season_id="2026-27",
                expected_kickoff_utc=feature["target_fixture"]["kickoff_utc"],
                expected_home_team_id="wrong-home-team",
                expected_away_team_id="team-away",
            )

    def test_app_rejects_non_null_schedule_strength_with_incomplete_opponent_evidence(self):
        feature = _feature()
        rating = feature["home_team"]["opponents"][0]["opponent_strength"]
        rating["used_match_count"] = 9
        rating["coverage_status"] = "insufficient"
        rating["coverage_complete"] = False
        rating["weighted_points_rate"] = None
        rating["points_per_game"] = None
        rating["ppg_x100"] = None
        rating["history_match_ids"].pop()
        rating["provenance"].pop()
        with self.assertRaisesRegex(
            OpenFootyStrengthOfScheduleError, "opponent rating completeness"
        ):
            validate_openfooty_strength_of_schedule_feature(feature)
