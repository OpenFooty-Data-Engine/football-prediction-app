import copy
import json
import unittest
from pathlib import Path

from openfooty_competition_readiness import (
    MODEL_BLOCKER,
    summarize_openfooty_competition_readiness,
)
from openfooty_v2_catalogue import OpenFootyV2CatalogueError

EXAMPLE = (
    Path(__file__).resolve().parents[1]
    / "contracts"
    / "examples"
    / "fixture-selection-catalogue.v2.example.json"
)


def payload():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


class OpenFootyCompetitionReadinessTests(unittest.TestCase):
    def test_blocked_catalogue_reports_competition_season_blockers_and_no_prediction_readiness(self):
        source = payload()
        report = summarize_openfooty_competition_readiness(
            source, expected_request_id=source["request_id"]
        )

        self.assertEqual(report["summary"], {
            "competition_season_count": 1,
            "candidate_fixture_count": 1,
            "selection_ready_fixture_count": 0,
            "blocked_fixture_count": 1,
            "prediction_ready_competition_season_count": 0,
        })
        row = report["competition_seasons"][0]
        self.assertEqual(row["competition_id"], "eng-pl")
        self.assertEqual(row["season_id"], "eng-pl:2026-27")
        self.assertEqual(row["status"], "not_ready")
        self.assertEqual(row["fixture_selection_status"], "blocked")
        self.assertFalse(row["prediction_ready"])
        self.assertEqual(row["blocker_counts"]["kickoff_timezone_missing"], 1)
        self.assertEqual(row["blocker_counts"]["team_identity_registry_missing"], 1)
        self.assertIn(MODEL_BLOCKER, row["blockers"])

    def test_selectable_fixture_only_makes_competition_partially_ready_not_prediction_ready(self):
        source = payload()
        ready = copy.deepcopy(source["fixtures"][0])
        ready["canonical_identity"] = {
            "fixture_id": "10000000-0000-4000-8000-000000000001",
            "home_team_id": "20000000-0000-4000-8000-000000000001",
            "away_team_id": "20000000-0000-4000-8000-000000000002",
            "status": "evidence_reviewed",
        }
        ready["kickoff"] = {
            "kickoff_at_utc": "2026-12-01T20:00:00Z",
            "evidence_status": "exact",
        }
        ready["lifecycle"] = {
            "source_reported_status": "scheduled",
            "confirmed_status": "scheduled",
            "confirmation_status": "confirmed",
        }
        ready["schedule_evidence"] = {
            "source_publisher": "Competition organiser",
            "source_url": "https://official.example/fixture",
            "retrieved_at_utc": "2026-11-28T11:00:00Z",
            "payload_sha256": "d" * 64,
            "retained_artifact_ref": "artifact:official-schedule:ready-fixture",
            "kickoff_date": "2026-12-01",
            "kickoff_time_local": "20:00",
            "kickoff_timezone": "Europe/London",
            "kickoff_at_utc": "2026-12-01T20:00:00Z",
            "kickoff_evidence_status": "exact",
            "evidence_refs": ["official:fixture-page"],
            "reviewer_id": "reviewer-1",
            "reviewed_at_utc": "2026-11-28T11:30:00Z",
            "freshness_status": "fresh", "age_hours": 1.0, "limit_hours": 24,
        }
        ready["freshness"] = {"status": "fresh", "age_hours": 1.0, "limit_hours": 24}
        ready["blockers"] = []
        ready["selection_ready"] = True
        ready["source_identity"]["source_fixture_id"] = "future-2"

        source["fixtures"].append(ready)
        source["response_status"] = "CATALOGUE_AVAILABLE"
        source["diagnostics"]["returned_count"] = 2
        source["diagnostics"]["selection_ready_count"] = 1
        source["diagnostics"]["blocked_count"] = 1
        source["diagnostics"]["matched_count"] = 2

        report = summarize_openfooty_competition_readiness(
            source, expected_request_id=source["request_id"]
        )
        row = report["competition_seasons"][0]

        self.assertEqual(row["candidate_fixture_count"], 2)
        self.assertEqual(row["selection_ready_fixture_count"], 1)
        self.assertEqual(row["blocked_fixture_count"], 1)
        self.assertEqual(row["fixture_selection_status"], "selectable")
        self.assertEqual(row["status"], "partially_ready")
        self.assertFalse(row["prediction_ready"])
        self.assertEqual(report["summary"]["prediction_ready_competition_season_count"], 0)
        self.assertFalse(report["model_readiness"]["prediction_ready"])
        self.assertIn(MODEL_BLOCKER, row["blockers"])

    def test_empty_catalogue_returns_no_competition_rows_and_no_prediction_readiness(self):
        source = payload()
        source["fixtures"] = []
        source["response_status"] = "NO_FIXTURES_FOUND"
        source["diagnostics"]["matched_count"] = 0
        source["diagnostics"]["returned_count"] = 0
        source["diagnostics"]["selection_ready_count"] = 0
        source["diagnostics"]["blocked_count"] = 0

        report = summarize_openfooty_competition_readiness(
            source, expected_request_id=source["request_id"]
        )
        self.assertEqual(report["competition_seasons"], [])
        self.assertEqual(report["summary"]["competition_season_count"], 0)
        self.assertEqual(report["summary"]["prediction_ready_competition_season_count"], 0)
        self.assertFalse(report["model_readiness"]["prediction_ready"])

    def test_wrong_request_id_fails_closed(self):
        source = payload()
        with self.assertRaises(OpenFootyV2CatalogueError):
            summarize_openfooty_competition_readiness(
                source, expected_request_id="different-request-id"
            )

    def test_summary_does_not_mutate_the_catalogue_payload(self):
        source = payload()
        before = copy.deepcopy(source)
        summarize_openfooty_competition_readiness(
            source, expected_request_id=source["request_id"]
        )
        self.assertEqual(source, before)


if __name__ == "__main__":
    unittest.main()
