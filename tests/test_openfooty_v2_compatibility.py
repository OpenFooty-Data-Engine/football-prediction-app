"""Offline tests for the OpenFooty v2 identity compatibility bridge."""
from __future__ import annotations

import copy
import unittest
from pathlib import Path

from openfooty_v2_compatibility import (
    OpenFootyV2ContractError,
    adapt_openfooty_v2_response_to_model_profiles,
    validate_openfooty_v2_response,
)

SCHEMA_PATH = Path(__file__).parents[1] / "contracts" / "prediction-data-response.v2.schema.json"
FIXTURE_ID = "20000000-0000-4000-8000-000000000001"
HOME_ID = "10000000-0000-4000-8000-000000000001"
AWAY_ID = "10000000-0000-4000-8000-000000000002"
REQUEST_ID = "request:openfooty:20261129:0001"


def history_provenance(record_id):
    return {
        "source_id": "provider-a", "source_record_id": record_id,
        "source_url": "https://example.org/history",
        "retrieved_at_utc": "2026-11-11T08:00:00Z",
        "source_updated_at_utc": None, "payload_sha256": None,
        "parser_version": "parser-v1", "validation_status": "accepted",
        "raw_evidence_ref": None,
    }


def payload():
    return {
        "contract_version": "openfooty-prediction-data-v2",
        "request_correlation_id": REQUEST_ID,
        "generated_at_utc": "2026-11-29T18:00:00Z",
        "response_status": "DATA_AVAILABLE",
        "identity_namespace": {
            "canonical_id_namespace": "openfooty-canonical-uuid-v1",
            "team_identity_registry_version": "team-registry-v1",
            "fixture_identity_registry_version": "fixture-registry-v1",
            "fixture_projection_version": "fixture-projection-v1",
            "schedule_evidence_registry_version": "openfooty-fixture-schedule-evidence-v2",
            "readiness_assessment_version": "openfooty-fixture-readiness-assessment-v2",
        },
        "fixture": {
            "canonical_identity": {
                "fixture_id": FIXTURE_ID, "home_team_id": HOME_ID,
                "away_team_id": AWAY_ID, "status": "evidence_reviewed",
            },
            "source_identity": {
                "source_id": "provider-a", "source_fixture_id": "native-123",
                "source_record_hash": "a" * 64,
            },
            "competition_id": "league-1", "season_id": "season-2026-27",
            "home_team_name": "Home FC", "away_team_name": "Away FC",
            "lifecycle": {
                "source_reported_status": "scheduled",
                "confirmed_status": "scheduled", "confirmation_status": "confirmed",
            },
            "schedule_evidence": {
                "source_publisher": "Competition organiser",
                "source_url": "https://official.example/fixture",
                "retrieved_at_utc": "2026-11-29T17:30:00Z",
                "payload_sha256": "c" * 64,
                "retained_artifact_ref": "artifact:official-schedule:123",
                "evidence_refs": ["official:fixture-page"],
                "kickoff_date": "2026-11-30", "kickoff_time_local": "19:00",
                "kickoff_timezone": "Europe/London", "kickoff_at_utc": "2026-11-30T19:00:00Z",
                "kickoff_evidence_status": "exact",
                "reviewer_id": "reviewer-1", "reviewed_at_utc": "2026-11-29T18:00:00Z",
                "freshness_status": "fresh", "age_hours": 0.5, "limit_hours": 24,
            },
            "kickoff": {
                "kickoff_at_utc": "2026-11-30T19:00:00Z", "evidence_status": "exact",
            },
            "provenance": {
                "source_url": "https://example.org/fixture",
                "retrieved_at_utc": "2026-11-29T17:30:00Z",
                "parser_version": "parser-v1", "snapshot_artifact_id": "artifact-1",
                "snapshot_run_id": "run-1", "collection_commit_sha": "a" * 40,
                "payload_sha256": "b" * 64,
            },
            "freshness": {"status": "fresh", "age_hours": 0.5, "limit_hours": 24},
        },
        "fixture_readiness": {"selection_ready": True, "blockers": []},
        "model_readiness": {
            "status": "blocked", "approved_evidence_ref": None,
            "blockers": ["approved_model_component_evidence_missing"],
        },
        "prediction_action_ready": False,
        "team_profiles": {
            "home": {
                "canonical_team_id": HOME_ID, "team_name": "Home FC",
                "profile_version": "openfooty-canonical-team-history-profile-v1",
                "history_match_count": 1, "history_complete": False,
                "recent_matches": [{
                    "source_fixture_id": "history-1",
                    "kickoff_at_utc": "2026-11-10T15:00:00Z",
                    "venue": "home", "canonical_opponent_id": AWAY_ID,
                    "opponent_name": "Away FC", "goals_for": 2,
                    "goals_against": 1, "statistics": {},
                    "source_provenance": [
                        history_provenance("fixture-1"), history_provenance("result-1")
                    ],
                }],
                "availability": None,
                "source_provenance": [
                    history_provenance("fixture-1"), history_provenance("result-1")
                ],
            },
            "away": {
                "canonical_team_id": AWAY_ID, "team_name": "Away FC",
                "profile_version": "openfooty-canonical-team-history-profile-v1",
                "history_match_count": 0, "history_complete": False,
                "recent_matches": [], "availability": None, "source_provenance": [],
            },
        },
        "diagnostics": {
            "missing_fields": [], "invalid_observations": [], "conflicts": [],
            "blockers": [], "warnings": [],
        },
        "error": None,
    }



def home_away_feature():
    target = {
        "canonical_fixture_id": FIXTURE_ID,
        "source_id": "provider-a",
        "source_fixture_id": "native-123",
        "source_record_hash": "a" * 64,
        "source_url": "https://example.org/fixture",
        "retrieved_at_utc": "2026-11-29T17:30:00Z",
        "competition_id": "league-1",
        "season_id": "season-2026-27",
        "kickoff_at_utc": "2026-11-30T19:00:00Z",
        "canonical_home_team_id": HOME_ID,
        "canonical_away_team_id": AWAY_ID,
    }
    match = {
        "source_fixture_id": "history-1",
        "competition_id": "league-1",
        "season_id": "season-2026-27",
        "kickoff_at_utc": "2026-11-10T15:00:00Z",
        "venue": "home",
        "canonical_opponent_id": AWAY_ID,
        "goals_for": 2,
        "goals_against": 1,
        "outcome": "W",
        "points": 3,
        "source_provenance": [
            {
                "evidence_role": role,
                "source_id": "provider-a",
                "source_record_id": record_id,
                "source_url": "https://example.org/history",
                "retrieved_at_utc": "2026-11-11T08:00:00Z",
                "parser_version": "parser-v1",
                "payload_sha256": None,
                "validation_status": "accepted",
                "raw_evidence_ref": None,
            }
            for role, record_id in (("fixture", "fixture-1"), ("result", "result-1"))
        ],
    }
    empty_summary = {
        "match_count": 0, "points": 0, "points_rate": None,
        "goals_for": 0, "goals_against": 0, "goal_difference": 0,
    }
    home_summary = {
        "match_count": 1, "points": 3, "points_rate": 1.0,
        "goals_for": 2, "goals_against": 1, "goal_difference": 1,
    }
    return {
        "feature_version": "home-away-performance-evidence-v1",
        "target_fixture": target,
        "history_policy": {
            "history_window": 10,
            "same_competition_and_season_only": True,
            "as_of_target_kickoff_only": True,
            "summary_method": "unweighted descriptive totals and points rate split by venue",
            "missing_data_policy": "preserve incomplete history and empty venue samples; no imputation",
            "model_score_computed": False,
        },
        "home_team": {
            "canonical_team_id": HOME_ID,
            "target_role": "home",
            "profile_version": "openfooty-canonical-team-history-profile-v1",
            "history_match_count": 1,
            "history_complete": False,
            "matches": [match],
            "home_venue": home_summary,
            "away_venue": empty_summary,
            "quality_flags": ["INCOMPLETE_LAST_10_HISTORY"],
        },
        "away_team": {
            "canonical_team_id": AWAY_ID,
            "target_role": "away",
            "profile_version": "openfooty-canonical-team-history-profile-v1",
            "history_match_count": 0,
            "history_complete": False,
            "matches": [],
            "home_venue": empty_summary,
            "away_venue": empty_summary,
            "quality_flags": ["INCOMPLETE_LAST_10_HISTORY"],
        },
    }


class OpenFootyV2CompatibilityTests(unittest.TestCase):
    def test_v2_schema_and_correlation_are_validated(self):
        checked = validate_openfooty_v2_response(payload(), expected_request_id=REQUEST_ID)
        self.assertEqual(checked["contract_version"], "openfooty-prediction-data-v2")
        self.assertTrue(SCHEMA_PATH.is_file())

    def test_stale_schedule_evidence_cannot_claim_fresh_selection(self):
        source = payload()
        source["fixture"]["schedule_evidence"]["age_hours"] = 25
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(source, expected_request_id=REQUEST_ID)

    def test_schedule_freshness_limit_cannot_override_adp01(self):
        source = payload()
        source["fixture"]["freshness"]["limit_hours"] = 36
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(source, expected_request_id=REQUEST_ID)

    def test_fixture_kickoff_must_match_reviewed_schedule_evidence(self):
        source = payload()
        source["fixture"]["schedule_evidence"]["kickoff_at_utc"] = "2026-11-30T20:00:00Z"
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(source, expected_request_id=REQUEST_ID)

    def test_future_source_age_cannot_claim_fresh_selection(self):
        source = payload()
        source["fixture"]["freshness"]["status"] = "future_timestamp"
        source["fixture"]["freshness"]["age_hours"] = -0.5
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(source, expected_request_id=REQUEST_ID)

    def test_canonical_and_source_ids_remain_separate(self):
        source = payload()
        mapped = adapt_openfooty_v2_response_to_model_profiles(
            source, expected_request_id=REQUEST_ID
        )
        context = mapped["fixture_context"]
        self.assertEqual(context["fixture_id"], FIXTURE_ID)
        self.assertEqual(context["home_team_id"], HOME_ID)
        self.assertEqual(context["source_identity"]["source_fixture_id"], "native-123")
        self.assertNotEqual(context["fixture_id"], context["source_identity"]["source_fixture_id"])

    def test_team_profiles_use_only_canonical_team_ids(self):
        mapped = adapt_openfooty_v2_response_to_model_profiles(
            payload(), expected_request_id=REQUEST_ID
        )
        self.assertEqual(mapped["profiles"]["home"]["id"], HOME_ID)
        self.assertEqual(mapped["profiles"]["away"]["id"], AWAY_ID)

    def test_canonical_history_evidence_is_preserved_without_enabling_prediction(self):
        source = payload()
        history = [
            {
                "source_fixture_id": "past-001",
                "kickoff_at_utc": "2026-11-10T15:00:00Z",
                "venue": "home",
                "canonical_opponent_id": AWAY_ID,
                "opponent_name": "Away FC",
                "goals_for": 2,
                "goals_against": 1,
                "statistics": {"Shots": 12.0},
                "source_provenance": [
                    history_provenance("fixture-001"), history_provenance("result-001")
                ],
            },
            {
                "source_fixture_id": "past-002",
                "kickoff_at_utc": "2026-11-17T19:00:00Z",
                "venue": "away",
                "canonical_opponent_id": AWAY_ID,
                "opponent_name": "Away FC",
                "goals_for": 0,
                "goals_against": 0,
                "statistics": {},
                "source_provenance": [
                    history_provenance("fixture-002"), history_provenance("result-002")
                ],
            },
        ]
        source["team_profiles"]["home"]["recent_matches"] = history
        source["team_profiles"]["home"]["history_match_count"] = len(history)
        source["diagnostics"]["missing_fields"] = [
            "team_profiles.home.history_fewer_than_10_verified_completed_matches"
        ]
        source["diagnostics"]["blockers"] = ["team_profiles_home_history_incomplete"]

        mapped = adapt_openfooty_v2_response_to_model_profiles(
            source, expected_request_id=REQUEST_ID
        )

        model_matches = mapped["profiles"]["home"]["matches"]
        self.assertEqual(
            [item["source_fixture_id"] for item in model_matches],
            [item["source_fixture_id"] for item in reversed(history)],
        )
        for model_match, source_match in zip(model_matches, reversed(history)):
            self.assertEqual(model_match["fixture_id"], source_match["source_fixture_id"])
            self.assertEqual(model_match["kickoff_at"], source_match["kickoff_at_utc"])
        self.assertEqual(mapped["profiles"]["home"]["source_recent_matches"], history)
        self.assertEqual(mapped["profiles"]["home"]["source_history_order"], "oldest_to_newest")
        self.assertEqual(mapped["profiles"]["home"]["model_history_order"], "newest_first")
        self.assertEqual(mapped["profiles"]["home"]["id"], HOME_ID)
        self.assertEqual(mapped["profiles"]["home"]["profile_version"], "openfooty-canonical-team-history-profile-v1")
        self.assertEqual(mapped["profiles"]["home"]["history_match_count"], 2)
        self.assertFalse(mapped["profiles"]["home"]["history_complete"])
        self.assertEqual(mapped["profiles"]["home"]["availability_evidence"], None)
        self.assertFalse(mapped["prediction_action_ready"])
        self.assertFalse(mapped["prediction_execution_enabled"])
        self.assertEqual(mapped["diagnostics"]["blockers"], ["team_profiles_home_history_incomplete"])
        for field in mapped["model_score_fields_unavailable_from_v2"]:
            self.assertIsNone(mapped["profiles"]["home"][field])

    def test_history_profile_schema_rejects_unknown_match_fields(self):
        source = payload()
        source["team_profiles"]["home"]["recent_matches"][0]["opponent_strength"] = 0.9
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(source, expected_request_id=REQUEST_ID)

    def test_history_profile_semantics_reject_inconsistent_count(self):
        source = payload()
        source["team_profiles"]["home"]["history_match_count"] = 10
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(source, expected_request_id=REQUEST_ID)

    def test_history_profile_semantics_reject_non_chronological_matches(self):
        source = payload()
        first = copy.deepcopy(source["team_profiles"]["home"]["recent_matches"][0])
        second = copy.deepcopy(first)
        second["source_fixture_id"] = "history-2"
        second["kickoff_at_utc"] = "2026-11-09T15:00:00Z"
        source["team_profiles"]["home"]["recent_matches"] = [first, second]
        source["team_profiles"]["home"]["history_match_count"] = 2
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(source, expected_request_id=REQUEST_ID)

    def test_complete_ten_match_engine_history_profile_is_consumed_losslessly(self):
        source = payload()
        matches = []
        for index in range(1, 11):
            matches.append({
                "source_fixture_id": f"past-{index:02d}",
                "kickoff_at_utc": f"2026-11-{index:02d}T15:00:00Z",
                "venue": "home" if index % 2 else "away",
                "canonical_opponent_id": AWAY_ID,
                "opponent_name": "Away FC",
                "goals_for": index % 4,
                "goals_against": (index + 1) % 3,
                "statistics": {"shots": float(10 + index)},
                "source_provenance": [
                    history_provenance(f"fixture-{index:02d}"),
                    history_provenance(f"result-{index:02d}"),
                ],
            })
        source["team_profiles"]["home"].update({
            "history_match_count": 10,
            "history_complete": True,
            "recent_matches": matches,
            "source_provenance": [
                provenance for match in matches for provenance in match["source_provenance"]
            ],
        })

        mapped = adapt_openfooty_v2_response_to_model_profiles(
            source, expected_request_id=REQUEST_ID
        )

        profile = mapped["profiles"]["home"]
        self.assertEqual(profile["history_match_count"], 10)
        self.assertTrue(profile["history_complete"])
        self.assertEqual(
            [item["source_fixture_id"] for item in profile["matches"]],
            [item["source_fixture_id"] for item in reversed(matches)],
        )
        self.assertEqual(profile["matches"][0]["fixture_id"], "past-10")
        self.assertEqual(profile["matches"][0]["kickoff_at"], "2026-11-10T15:00:00Z")
        self.assertEqual(profile["matches"][0]["source_fixture_id"], "past-10")
        self.assertEqual(profile["matches"][-1]["source_fixture_id"], "past-01")
        self.assertEqual(profile["source_recent_matches"], matches)
        self.assertEqual(profile["source_history_order"], "oldest_to_newest")
        self.assertEqual(profile["model_history_order"], "newest_first")
        self.assertFalse(mapped["prediction_action_ready"])
        self.assertFalse(mapped["prediction_execution_enabled"])
        for field in mapped["model_score_fields_unavailable_from_v2"]:
            self.assertIsNone(profile[field])

    def test_missing_model_scores_remain_null(self):
        mapped = adapt_openfooty_v2_response_to_model_profiles(
            payload(), expected_request_id=REQUEST_ID
        )
        for side in ("home", "away"):
            for field in mapped["model_score_fields_unavailable_from_v2"]:
                self.assertIsNone(mapped["profiles"][side][field])

    def test_unreviewed_identity_cannot_be_selection_ready(self):
        source = payload()
        source["fixture"]["canonical_identity"]["status"] = "identity_unresolved"
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(source, expected_request_id=REQUEST_ID)

    def test_stale_fixture_cannot_be_selection_ready(self):
        source = payload()
        source["fixture"]["freshness"]["status"] = "stale"
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(source, expected_request_id=REQUEST_ID)

    def test_wrong_correlation_is_rejected(self):
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(payload(), expected_request_id="other-request")

    def test_source_payload_is_not_mutated(self):
        source = payload()
        before = copy.deepcopy(source)
        adapt_openfooty_v2_response_to_model_profiles(source, expected_request_id=REQUEST_ID)
        self.assertEqual(source, before)

    def test_non_available_response_cannot_expose_selection_ready_fixture(self):
        source = payload()
        source["response_status"] = "DATA_INCOMPLETE"
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(source, expected_request_id=REQUEST_ID)



    def test_v2_embedded_home_away_evidence_is_consumed_without_prediction(self):
        source = payload()
        source["home_away_evidence"] = home_away_feature()

        mapped = adapt_openfooty_v2_response_to_model_profiles(
            source, expected_request_id=REQUEST_ID
        )

        self.assertEqual(mapped["home_away_evidence"]["status"], "incomplete")
        self.assertEqual(mapped["home_away_evidence"]["home"]["history_match_count"], 1)
        self.assertEqual(mapped["home_away_evidence"]["away"]["history_match_count"], 0)
        self.assertEqual(mapped["home_away_evidence"]["home"]["home_venue"]["points"], 3)
        self.assertIsNone(mapped["home_away_evidence"]["home_away_model_score"])
        self.assertFalse(mapped["prediction_action_ready"])
        self.assertFalse(mapped["prediction_execution_enabled"])

    def test_v2_rejects_home_away_evidence_with_mismatched_canonical_side(self):
        source = payload()
        source["home_away_evidence"] = home_away_feature()
        source["home_away_evidence"]["target_fixture"]["canonical_home_team_id"] = AWAY_ID
        with self.assertRaises(OpenFootyV2ContractError):
            validate_openfooty_v2_response(source, expected_request_id=REQUEST_ID)


if __name__ == "__main__":
    unittest.main()
