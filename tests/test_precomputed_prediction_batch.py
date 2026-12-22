import unittest
from datetime import datetime, timedelta, timezone

from precomputed_prediction_batch import (
    TOP_EIGHT_COMPETITIONS,
    PrecomputedPredictionError,
    build_precomputed_prediction_batch,
    select_precompute_fixtures,
    validate_competition_scope,
)


NOW = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
SCOPE = {name: f"canonical-{index}" for index, name in enumerate(TOP_EIGHT_COMPETITIONS)}


def fixture(**overrides):
    row = {
        "fixture_id": "fixture-1",
        "league_id": SCOPE["Premier League"],
        "season_id": "season-1",
        "home_team_id": "team-home",
        "away_team_id": "team-away",
        "home_team": "Home",
        "away_team": "Away",
        "starting_at": (NOW + timedelta(days=2)).isoformat(),
        "source_fetched_at": (NOW - timedelta(hours=2)).isoformat(),
        "identity_review_status": "approved",
        "schedule_confirmation_status": "confirmed",
        "lifecycle_status": "scheduled",
    }
    row.update(overrides)
    return row


def predictor(_fixture):
    return {
        "readiness": {
            "prediction_allowed": True,
            "fixture": {"verified": True},
        },
        "probabilities": {"home_win": 0.5, "draw": 0.25, "away_win": 0.25},
        "feature_snapshot": {"schema_version": "test-v1", "features": {"form": 0.5}},
    }


class PrecomputedPredictionBatchTests(unittest.TestCase):
    def test_requires_exact_eight_competition_scope(self):
        with self.assertRaisesRegex(PrecomputedPredictionError, "exactly the approved eight"):
            validate_competition_scope({"Premier League": "pl"})

    def test_selects_only_approved_fresh_confirmed_fixtures_in_seven_days(self):
        rows = [
            fixture(),
            fixture(fixture_id="outside", starting_at=(NOW + timedelta(days=8)).isoformat()),
            fixture(fixture_id="stale", source_fetched_at=(NOW - timedelta(hours=25)).isoformat()),
            fixture(fixture_id="unapproved", identity_review_status="pending"),
            fixture(fixture_id="unconfirmed", schedule_confirmation_status="unconfirmed"),
        ]
        selected, excluded = select_precompute_fixtures(rows, competition_ids=SCOPE, now=NOW)
        self.assertEqual([row["fixture_id"] for row in selected], ["fixture-1"])
        self.assertEqual(len(excluded), 4)

    def test_batch_records_are_cache_only_not_training_records(self):
        batch = build_precomputed_prediction_batch(
            [fixture()], competition_ids=SCOPE, predict_fixture=predictor,
            model_version="weighted-football-model-v1", now=NOW,
        )
        self.assertEqual(batch["prediction_count"], 1)
        record = batch["records"][0]
        self.assertTrue(record["cache_only"])
        self.assertFalse(record["prediction_ledger_write"])
        self.assertFalse(record["training_eligible"])
        self.assertEqual(batch["side_effects"]["provider_requests"], 0)

    def test_readiness_failure_prevents_prediction(self):
        def blocked(_fixture):
            return {
                "readiness": {"prediction_allowed": False, "fixture": {"verified": True}},
                "probabilities": {"home_win": 0.4, "draw": 0.3, "away_win": 0.3},
                "feature_snapshot": {"features": {"form": 0.5}},
            }
        batch = build_precomputed_prediction_batch(
            [fixture()], competition_ids=SCOPE, predict_fixture=blocked,
            model_version="weighted-football-model-v1", now=NOW,
        )
        self.assertEqual(batch["prediction_count"], 0)
        self.assertEqual(batch["prediction_failure_count"], 1)

    def test_non_finite_and_boolean_probabilities_are_rejected(self):
        invalid_values = (
            {"home_win": float("nan"), "draw": 0.25, "away_win": 0.75},
            {"home_win": 0.5, "draw": float("nan"), "away_win": 0.5},
            {"home_win": 0.5, "draw": 0.25, "away_win": float("nan")},
            {"home_win": float("inf"), "draw": 0.0, "away_win": 0.0},
            {"home_win": float("-inf"), "draw": 0.0, "away_win": 1.0},
            {"home_win": "nan", "draw": 0.25, "away_win": 0.75},
            {"home_win": True, "draw": 0.0, "away_win": 0.0},
            {"home_win": 0.5, "draw": False, "away_win": 0.5},
        )
        for probabilities in invalid_values:
            with self.subTest(probabilities=probabilities):
                def invalid(_fixture):
                    return {
                        "readiness": {"prediction_allowed": True, "fixture": {"verified": True}},
                        "probabilities": probabilities,
                        "feature_snapshot": {"features": {"form": 0.5}},
                    }
                batch = build_precomputed_prediction_batch(
                    [fixture()], competition_ids=SCOPE, predict_fixture=invalid,
                    model_version="weighted-football-model-v1", now=NOW,
                )
                self.assertEqual(batch["prediction_count"], 0)
                self.assertEqual(batch["prediction_failure_count"], 1)

    def test_invalid_probability_sum_is_rejected(self):
        def invalid(_fixture):
            return {
                "readiness": {"prediction_allowed": True, "fixture": {"verified": True}},
                "probabilities": {"home_win": 0.5, "draw": 0.3, "away_win": 0.3},
                "feature_snapshot": {"features": {"form": 0.5}},
            }
        batch = build_precomputed_prediction_batch(
            [fixture()], competition_ids=SCOPE, predict_fixture=invalid,
            model_version="weighted-football-model-v1", now=NOW,
        )
        self.assertEqual(batch["prediction_count"], 0)
        self.assertIn("sum to 1.0", batch["prediction_failures"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
