"""Offline tests for the OpenFooty stage-to-result ledger join."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from prediction_evaluation import (
    OPENFOOTY_RESULT_VERIFICATION,
    evaluate_prediction_ledger,
    load_openfooty_ledger_rows,
)
from prediction_lab_data import resolve_stage_to_ledger

FIXTURE_ID = "20000000-0000-4000-8000-000000000001"
HOME_ID = "10000000-0000-4000-8000-000000000000"
AWAY_ID = "10000000-0000-4000-8000-000000000001"
KICKOFF = "2026-12-07T19:45:00Z"


def stage_record(**overrides):
    record = {
        "fixture_id": FIXTURE_ID,
        "stage": "early",
        "predicted_at_utc": "2026-12-01T00:00:00Z",
        "kickoff_at_utc": KICKOFF,
        "model_version": "V1",
        "mapping_version": "pm:v1:test",
        "probabilities": {"home": 0.5, "draw": 0.3, "away": 0.2},
    }
    record.update(overrides)
    return record


def fixture_record(**overrides):
    record = {
        "fixture_id": FIXTURE_ID,
        "competition_id": "eng-pl",
        "competition_name": "Premier League",
        "season_id": "eng-pl:2026-27",
        "season_name": "2026/27",
        "home_team_id": HOME_ID,
        "home_team": "Arsenal",
        "away_team_id": AWAY_ID,
        "away_team": "Chelsea",
        "kickoff_utc": KICKOFF,
    }
    record.update(overrides)
    return record


def result_record(**overrides):
    record = {
        "fixture_id": FIXTURE_ID,
        "home_score": 2,
        "away_score": 0,
        "result_basis": "90_minute",
        "recorded_at": "2026-12-07T22:00:00Z",
        "evidence_id": "evidence-1",
        "source_url": "https://example.org/result",
    }
    record.update(overrides)
    return record


def build_rows(*, stages=None, fixtures=None, results=None, openfooty_url="postgresql://neon"):
    return load_openfooty_ledger_rows(
        "postgresql://app",
        openfooty_database_url=openfooty_url,
        stage_loader=lambda _: list(stages if stages is not None else [stage_record()]),
        result_loader=lambda _, ids: list(results if results is not None else [result_record()]),
        fixture_loader=lambda _, ids: list(fixtures if fixtures is not None else [fixture_record()]),
    )


class OpenFootyResultLedgerTests(unittest.TestCase):
    def test_builds_a_verified_openfooty_ledger_row(self):
        rows = build_rows()

        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["fixture_provider"], "openfooty")
        self.assertEqual(row["fixture_id"], FIXTURE_ID)
        self.assertEqual(row["stage"], "early")
        self.assertEqual(row["model_home_win"], 50.0)
        self.assertEqual(row["actual_home_goals"], 2)
        self.assertEqual(row["actual_away_goals"], 0)
        self.assertEqual(row["actual_result_provider"], "openfooty")
        self.assertEqual(row["actual_result_fixture_id"], FIXTURE_ID)
        self.assertEqual(row["actual_result_evidence_id"], "evidence-1")
        self.assertEqual(
            row["actual_result_verification"], OPENFOOTY_RESULT_VERIFICATION
        )
        self.assertEqual(row["actual_result_competition_id"], "eng-pl")
        self.assertEqual(row["actual_result_season_id"], "eng-pl:2026-27")
        self.assertEqual(row["actual_result_home_team_id"], HOME_ID)
        self.assertEqual(row["actual_result_away_team_id"], AWAY_ID)

    def test_the_built_row_scores_in_the_ledger(self):
        report = evaluate_prediction_ledger(build_rows())
        self.assertEqual(report["completed_pre_match_predictions"], 1)
        self.assertEqual(report["model"]["matches"], 1)

    def test_missing_evidence_id_drops_the_row(self):
        self.assertEqual(build_rows(results=[result_record(evidence_id="")]), [])

    def test_missing_recorded_at_drops_the_row(self):
        self.assertEqual(build_rows(results=[result_record(recorded_at="")]), [])

    def test_non_utc_recorded_at_drops_the_row(self):
        self.assertEqual(
            build_rows(results=[result_record(recorded_at="2026-12-07T23:00:00+01:00")]),
            [],
        )

    def test_mismatched_result_fixture_drops_the_row(self):
        self.assertEqual(
            build_rows(results=[result_record(fixture_id="20000000-0000-4000-8000-000000000099")]),
            [],
        )

    def test_mismatched_stage_and_fixture_kickoff_drops_the_row(self):
        self.assertEqual(
            build_rows(stages=[stage_record(kickoff_at_utc="2026-12-08T19:45:00Z")]),
            [],
        )

    def test_missing_canonical_identity_drops_the_row(self):
        self.assertEqual(build_rows(fixtures=[fixture_record(competition_id="")]), [])
        self.assertEqual(build_rows(fixtures=[fixture_record(season_id="")]), [])
        self.assertEqual(build_rows(fixtures=[fixture_record(home_team_id="")]), [])
        self.assertEqual(build_rows(fixtures=[fixture_record(away_team_id="")]), [])

    def test_latest_recorded_result_is_used(self):
        rows = build_rows(
            results=[
                result_record(home_score=1, recorded_at="2026-12-07T21:00:00Z"),
                result_record(home_score=3, recorded_at="2026-12-07T22:00:00Z"),
            ]
        )
        self.assertEqual(rows[0]["actual_home_goals"], 3)

    def test_equal_timestamp_conflicting_results_are_dropped(self):
        rows = build_rows(
            results=[
                result_record(home_score=1, recorded_at="2026-12-07T22:00:00Z"),
                result_record(home_score=3, recorded_at="2026-12-07T22:00:00Z"),
            ]
        )
        self.assertEqual(rows, [])

    def test_stage_resolves_to_its_ledger_row(self):
        stage = stage_record()
        row = build_rows()[0]
        self.assertEqual(resolve_stage_to_ledger(stage, [row]), row)

    def test_neon_url_is_required(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            load_openfooty_ledger_rows(
                "postgresql://app",
                stage_loader=lambda _: [],
                result_loader=lambda _, ids: [],
                fixture_loader=lambda _, ids: [],
            )


if __name__ == "__main__":
    unittest.main()
