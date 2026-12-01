from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from openfooty_home_away_evidence import (
    OpenFootyHomeAwayEvidenceError,
    adapt_openfooty_home_away_evidence,
    validate_openfooty_home_away_evidence,
)

HOME = "11111111-1111-4111-8111-111111111111"
AWAY = "22222222-2222-4222-8222-222222222222"
OPPONENT = "33333333-3333-4333-8333-333333333333"
FIXTURE = "44444444-4444-4444-8444-444444444444"
CURRENT = "eng-pl:2026-27"
PREVIOUS = "eng-pl:2025-26"


def stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def component(matches):
    count = len(matches)
    points = sum(row["points"] for row in matches)
    gf = sum(row["goals_for"] for row in matches)
    ga = sum(row["goals_against"] for row in matches)
    return {
        "match_count": count, "form": "".join(row["outcome"] for row in matches),
        "points": points, "points_rate": round(points / (3 * count), 6),
        "goals_for": gf, "goals_against": ga,
        "goals_for_per_match": round(gf / count, 6),
        "goals_against_per_match": round(ga / count, 6),
        "goal_difference_per_match": round((gf - ga) / count, 6),
    }


def summary(matches):
    count = len(matches)
    points = sum(row["points"] for row in matches)
    gf = sum(row["goals_for"] for row in matches)
    ga = sum(row["goals_against"] for row in matches)
    return {
        "match_count": count, "points": points,
        "points_rate": round(points / (3 * count), 6) if count else None,
        "goals_for": gf, "goals_against": ga, "goal_difference": gf - ga,
    }


def team(team_id, role):
    start = datetime(2026, 5, 1, 15, tzinfo=timezone.utc)
    matches = []
    for index in range(10):
        kickoff = start + timedelta(days=index * 20)
        gf, ga = (2, 1) if index % 3 else (0, 1)
        points = 3 if gf > ga else 1 if gf == ga else 0
        outcome = "W" if points == 3 else "D" if points == 1 else "L"
        matches.append({
            "source_fixture_id": f"{team_id}-fixture-{index}",
            "competition_id": "eng-pl",
            "season_id": PREVIOUS if index < 8 else CURRENT,
            "kickoff_at_utc": stamp(kickoff),
            "venue": "home" if index % 2 == 0 else "away",
            "canonical_opponent_id": OPPONENT,
            "goals_for": gf, "goals_against": ga,
            "score_semantics": "provider_final", "score_correction": None,
            "outcome": outcome, "points": points,
            "source_provenance": [
                {
                    "evidence_role": "fixture", "source_id": "test-source",
                    "source_record_id": f"fixture-{index}", "record_hash": f"{index + 1:064x}",
                    "source_url": "https://example.test/fixtures.csv",
                    "retrieved_at_utc": stamp(kickoff + timedelta(hours=1)),
                    "parser_version": "test-v1", "payload_sha256": None,
                    "validation_status": "accepted", "raw_evidence_ref": None,
                },
                {
                    "evidence_role": "result", "source_id": "test-source",
                    "source_record_id": f"result-{index}", "record_hash": f"{index + 100:064x}",
                    "source_url": "https://example.test/results.csv",
                    "retrieved_at_utc": stamp(kickoff + timedelta(hours=2)),
                    "parser_version": "test-v1", "payload_sha256": None,
                    "validation_status": "accepted", "raw_evidence_ref": None,
                },
            ],
        })
    latest, preceding = component(matches[-5:]), component(matches[:5])
    weighted = {
        "latest_five_weight": 0.6, "preceding_five_weight": 0.4,
        "weighted_points_rate": round(0.6 * latest["points_rate"] + 0.4 * preceding["points_rate"], 6),
        "weighted_goals_for_per_match": round(0.6 * latest["goals_for_per_match"] + 0.4 * preceding["goals_for_per_match"], 6),
        "weighted_goals_against_per_match": round(0.6 * latest["goals_against_per_match"] + 0.4 * preceding["goals_against_per_match"], 6),
        "weighted_goal_difference_per_match": round(0.6 * latest["goal_difference_per_match"] + 0.4 * preceding["goal_difference_per_match"], 6),
    }
    return {
        "canonical_team_id": team_id, "target_role": role,
        "profile_version": "openfooty-canonical-team-history-profile-v1",
        "history_match_count": 10, "history_complete": True,
        "matches": matches,
        "home_venue": summary([row for row in matches if row["venue"] == "home"]),
        "away_venue": summary([row for row in matches if row["venue"] == "away"]),
        "form_last_10": "".join(row["outcome"] for row in matches),
        "latest_five": latest, "preceding_five": preceding, "weighted_features": weighted,
        "quality_flags": [],
    }


def payload():
    return {
        "feature_version": "home-away-performance-evidence-v2",
        "target_fixture": {
            "canonical_fixture_id": FIXTURE, "source_id": "test-source",
            "source_fixture_id": "target-source-1", "source_record_hash": "a" * 64,
            "source_url": "https://example.test/target.json",
            "retrieved_at_utc": "2026-11-29T12:00:00Z",
            "competition_id": "eng-pl", "season_id": CURRENT,
            "kickoff_at_utc": "2026-11-30T18:00:00Z",
            "canonical_home_team_id": HOME, "canonical_away_team_id": AWAY,
        },
        "history_policy": {
            "current_season_id": CURRENT, "previous_season_id": PREVIOUS,
            "history_season_ids": [CURRENT, PREVIOUS], "history_window": 10,
            "latest_five_weight": 0.6, "preceding_five_weight": 0.4,
            "same_competition_only": True, "as_of_target_kickoff_only": True,
            "missing_data_policy": "preserve incomplete history and empty venue samples; no imputation",
            "model_score_computed": False,
        },
        "home_team": team(HOME, "home"), "away_team": team(AWAY, "away"),
    }


class OpenFootyHomeAwayEvidenceV2Tests(unittest.TestCase):
    def test_app_accepts_two_season_history_and_adapts_exact_fixture(self):
        evidence = validate_openfooty_home_away_evidence(payload())
        mapped = adapt_openfooty_home_away_evidence(
            evidence, expected_fixture_id=FIXTURE, expected_competition_id="eng-pl",
            expected_season_id=CURRENT, expected_kickoff_utc="2026-11-30T18:00:00Z",
            expected_home_team_id=HOME, expected_away_team_id=AWAY,
        )
        self.assertTrue(mapped["complete"])
        self.assertEqual(mapped["feature_version"], "home-away-performance-evidence-v2")
        self.assertEqual(mapped["home"]["weighted_features"]["latest_five_weight"], 0.6)
        self.assertFalse(mapped["prediction_execution_enabled"])

    def test_app_rejects_tampered_weighting_and_out_of_scope_season(self):
        bad_weight = payload()
        bad_weight["home_team"]["weighted_features"]["latest_five_weight"] = 0.5
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "Schema validation"):
            validate_openfooty_home_away_evidence(bad_weight)

        bad_season = payload()
        bad_season["home_team"]["matches"][0]["season_id"] = "eng-pl:2024-25"
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "season scope"):
            validate_openfooty_home_away_evidence(bad_season)


    def test_app_rejects_cross_provider_fixture_and_result_join(self):
        bad_source = payload()
        bad_source["home_team"]["matches"][0]["source_provenance"][1]["source_id"] = "other-provider"
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "across providers"):
            validate_openfooty_home_away_evidence(bad_source)


    def test_app_preserves_correction_lineage_and_checks_regulation_score_orientation(self):
        corrected = payload()
        match = corrected["home_team"]["matches"][0]
        match["score_semantics"] = "After90Minutes"
        match["score_correction"] = {
            "correction_id": "openfootball-wm26-2026-001",
            "basis": "CC0 reference with explicit regulation score",
            "source_id": "openfootball",
            "source_license": "CC0-1.0",
            "source_urls": ["https://github.com/openfootball/worldcup.json/blob/master/2026/worldcup.json"],
            "source_blob_sha": "b" * 64,
            "verified_at_utc": "2026-11-29T12:00:00Z",
            "regulation_score": [0, 1],
        }
        match["source_provenance"].append({
            "evidence_role": "model_feature_score", "source_id": "test-source",
            "source_record_id": "model-feature-0", "record_hash": "c" * 64,
            "source_url": "https://example.test/model-features.csv",
            "retrieved_at_utc": "2026-11-29T12:00:00Z",
            "parser_version": "test-v1", "payload_sha256": None,
            "validation_status": "NOT_APPLICABLE", "raw_evidence_ref": "openfootball-wm26-2026-001",
        })
        self.assertIsNotNone(validate_openfooty_home_away_evidence(corrected)["home_team"]["matches"][0]["score_correction"])

        bad = payload()
        bad_match = bad["home_team"]["matches"][0]
        bad_match["score_semantics"] = "After90Minutes"
        bad_match["score_correction"] = {
            "correction_id": "openfootball-wm26-2026-001",
            "basis": "CC0 reference with explicit regulation score",
            "source_id": "openfootball",
            "source_license": "CC0-1.0",
            "source_urls": ["https://github.com/openfootball/worldcup.json/blob/master/2026/worldcup.json"],
            "source_blob_sha": "b" * 64,
            "verified_at_utc": "2026-11-29T12:00:00Z",
            "regulation_score": [1, 0],
        }
        bad_match["source_provenance"].append({
            "evidence_role": "model_feature_score", "source_id": "test-source",
            "source_record_id": "model-feature-0", "record_hash": "c" * 64,
            "source_url": "https://example.test/model-features.csv",
            "retrieved_at_utc": "2026-11-29T12:00:00Z",
            "parser_version": "test-v1", "payload_sha256": None,
            "validation_status": "NOT_APPLICABLE", "raw_evidence_ref": "openfootball-wm26-2026-001",
        })
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "orientation"):
            validate_openfooty_home_away_evidence(bad)


    def test_app_rejects_source_updates_at_or_after_target_kickoff(self):
        bad_target = payload()
        bad_target["target_fixture"]["source_updated_at_utc"] = "2026-12-01T00:00:00Z"
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "source was updated"):
            validate_openfooty_home_away_evidence(bad_target)

        bad_history = payload()
        bad_history["home_team"]["matches"][0]["source_provenance"][0]["source_updated_at_utc"] = "2026-12-01T00:00:00Z"
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "source evidence was updated"):
            validate_openfooty_home_away_evidence(bad_history)

    def test_app_rejects_wrong_fixture_identity(self):
        with self.assertRaisesRegex(OpenFootyHomeAwayEvidenceError, "does not match"):
            adapt_openfooty_home_away_evidence(
                payload(), expected_fixture_id="55555555-5555-4555-8555-555555555555",
                expected_competition_id="eng-pl", expected_season_id=CURRENT,
                expected_kickoff_utc="2026-11-30T18:00:00Z",
                expected_home_team_id=HOME, expected_away_team_id=AWAY,
            )


if __name__ == "__main__":
    unittest.main()
