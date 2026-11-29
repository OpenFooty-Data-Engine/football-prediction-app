from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from openfooty_home_away_evidence import (
    OpenFootyHomeAwayEvidenceError,
    adapt_openfooty_home_away_evidence,
    validate_openfooty_home_away_evidence,
)

HOME_ID = "11111111-1111-4111-8111-111111111111"
AWAY_ID = "22222222-2222-4222-8222-222222222222"
OPPONENT_ID = "33333333-3333-4333-8333-333333333333"
FIXTURE_ID = "44444444-4444-4444-8444-444444444444"


def _stamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _summary(rows):
    count = len(rows)
    points = sum(row["points"] for row in rows)
    gf = sum(row["goals_for"] for row in rows)
    ga = sum(row["goals_against"] for row in rows)
    return {
        "match_count": count,
        "points": points,
        "points_rate": round(points / (3 * count), 6) if count else None,
        "goals_for": gf,
        "goals_against": ga,
        "goal_difference": gf - ga,
    }


def _team(team_id, role, count=10):
    rows = []
    start = datetime(2026, 10, 1, 15, tzinfo=timezone.utc)
    for index in range(count):
        kickoff = start + timedelta(days=index * 2)
        gf, ga = (2, 0) if index % 2 == 0 else (1, 1)
        points = 3 if gf > ga else 1 if gf == ga else 0
        rows.append({
            "source_fixture_id": f"{role}-fixture-{index}",
            "competition_id": "premier-league",
            "season_id": "2026-27",
            "kickoff_at_utc": _stamp(kickoff),
            "venue": "home" if index % 2 == 0 else "away",
            "canonical_opponent_id": OPPONENT_ID,
            "goals_for": gf,
            "goals_against": ga,
            "outcome": "W" if points == 3 else "D" if points == 1 else "L",
            "points": points,
            "source_provenance": [
                {
                    "evidence_role": "fixture",
                    "source_id": "test-source",
                    "source_record_id": f"fixture-{role}-{index}",
                    "source_url": "https://example.test/fixtures.csv",
                    "retrieved_at_utc": _stamp(kickoff + timedelta(hours=1)),
                    "parser_version": "test-v1",
                    "payload_sha256": None,
                    "validation_status": "accepted",
                    "raw_evidence_ref": None,
                },
                {
                    "evidence_role": "result",
                    "source_id": "test-source",
                    "source_record_id": f"result-{role}-{index}",
                    "source_url": "https://example.test/results.csv",
                    "retrieved_at_utc": _stamp(kickoff + timedelta(hours=2)),
                    "parser_version": "test-v1",
                    "payload_sha256": None,
                    "validation_status": "accepted",
                    "raw_evidence_ref": None,
                },
            ],
        })
    home_rows = [row for row in rows if row["venue"] == "home"]
    away_rows = [row for row in rows if row["venue"] == "away"]
    return {
        "canonical_team_id": team_id,
        "target_role": role,
        "profile_version": "openfooty-canonical-team-history-profile-v1",
        "history_match_count": count,
        "history_complete": count == 10,
        "matches": rows,
        "home_venue": _summary(home_rows),
        "away_venue": _summary(away_rows),
        "quality_flags": [] if count == 10 else ["INCOMPLETE_LAST_10_HISTORY"],
    }


def _payload():
    return {
        "feature_version": "home-away-performance-evidence-v1",
        "target_fixture": {
            "canonical_fixture_id": FIXTURE_ID,
            "source_id": "test-source",
            "source_fixture_id": "source-target-1",
            "source_record_hash": "a" * 64,
            "source_url": "https://example.test/target.json",
            "retrieved_at_utc": "2026-11-25T12:00:00Z",
            "competition_id": "premier-league",
            "season_id": "2026-27",
            "kickoff_at_utc": "2026-11-25T18:00:00Z",
            "canonical_home_team_id": HOME_ID,
            "canonical_away_team_id": AWAY_ID,
        },
        "history_policy": {
            "history_window": 10,
            "same_competition_and_season_only": True,
            "as_of_target_kickoff_only": True,
            "summary_method": "unweighted descriptive totals and points rate split by venue",
            "missing_data_policy": "preserve incomplete history and empty venue samples; no imputation",
            "model_score_computed": False,
        },
        "home_team": _team(HOME_ID, "home", 10),
        "away_team": _team(AWAY_ID, "away", 9),
    }


class OpenFootyHomeAwayConsumerTests(unittest.TestCase):
    def test_accepts_exact_fixture_and_preserves_incomplete_evidence(self):
        payload = _payload()
        result = adapt_openfooty_home_away_evidence(
            payload,
            expected_fixture_id=FIXTURE_ID,
            expected_competition_id="premier-league",
            expected_season_id="2026-27",
            expected_kickoff_utc="2026-11-25T18:00:00Z",
            expected_home_team_id=HOME_ID,
            expected_away_team_id=AWAY_ID,
        )
        self.assertEqual(result["status"], "incomplete")
        self.assertTrue(result["home"]["history_complete"])
        self.assertFalse(result["away"]["history_complete"])
        self.assertEqual(result["raw_evidence"], payload)
        self.assertIsNone(result["home_away_model_score"])
        self.assertFalse(result["prediction_execution_enabled"])

    def test_rejects_different_fixture_and_team_identity(self):
        payload = _payload()
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "selected canonical fixture"):
            adapt_openfooty_home_away_evidence(
                payload,
                expected_fixture_id="55555555-5555-4555-8555-555555555555",
                expected_competition_id="premier-league",
                expected_season_id="2026-27",
                expected_kickoff_utc="2026-11-25T18:00:00Z",
                expected_home_team_id=HOME_ID,
                expected_away_team_id=AWAY_ID,
            )
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "team IDs"):
            adapt_openfooty_home_away_evidence(
                payload,
                expected_fixture_id=FIXTURE_ID,
                expected_competition_id="premier-league",
                expected_season_id="2026-27",
                expected_kickoff_utc="2026-11-25T18:00:00Z",
                expected_home_team_id=AWAY_ID,
                expected_away_team_id=HOME_ID,
            )

    def test_rejects_temporal_leakage_and_score_contradictions(self):
        payload = _payload()
        payload["home_team"]["matches"][0]["kickoff_at_utc"] = "2026-11-26T18:00:00Z"
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "same-time or future"):
            validate_openfooty_home_away_evidence(payload)

        payload = _payload()
        payload["home_team"]["matches"][0]["points"] = 0
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "contradict"):
            validate_openfooty_home_away_evidence(payload)

    def test_rejects_missing_fixture_or_result_provenance(self):
        payload = _payload()
        payload["away_team"]["matches"][0]["source_provenance"].pop()
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "fixture and result provenance"):
            validate_openfooty_home_away_evidence(payload)


if __name__ == "__main__":
    unittest.main()
