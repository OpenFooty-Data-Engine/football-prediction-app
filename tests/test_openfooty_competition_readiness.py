import copy
import json
from pathlib import Path

import pytest

from openfooty_competition_readiness import (
    MODEL_BLOCKER,
    summarize_openfooty_competition_readiness,
)
from openfooty_v2_catalogue import OpenFootyV2CatalogueError

EXAMPLE = (
    Path(__file__).resolve().parent
    / "contracts"
    / "examples"
    / "fixture-selection-catalogue.v2.example.json"
)


def payload():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def test_blocked_catalogue_reports_competition_season_blockers_and_no_prediction_readiness():
    source = payload()
    report = summarize_openfooty_competition_readiness(
        source, expected_request_id=source["request_id"]
    )

    assert report["summary"] == {
        "competition_season_count": 1,
        "candidate_fixture_count": 1,
        "selection_ready_fixture_count": 0,
        "blocked_fixture_count": 1,
        "prediction_ready_competition_season_count": 0,
    }
    row = report["competition_seasons"][0]
    assert row["competition_id"] == "eng-pl"
    assert row["season_id"] == "eng-pl:2026-27"
    assert row["status"] == "not_ready"
    assert row["fixture_selection_status"] == "blocked"
    assert row["prediction_ready"] is False
    assert row["blocker_counts"]["kickoff_timezone_missing"] == 1
    assert row["blocker_counts"]["team_identity_registry_missing"] == 1
    assert MODEL_BLOCKER in row["blockers"]


def test_selectable_fixture_only_makes_competition_partially_ready_not_prediction_ready():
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
    ready["freshness"] = {"status": "fresh", "age_hours": 1.0, "limit_hours": 36}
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

    assert row["candidate_fixture_count"] == 2
    assert row["selection_ready_fixture_count"] == 1
    assert row["blocked_fixture_count"] == 1
    assert row["fixture_selection_status"] == "selectable"
    assert row["status"] == "partially_ready"
    assert row["prediction_ready"] is False
    assert report["summary"]["prediction_ready_competition_season_count"] == 0
    assert report["model_readiness"]["prediction_ready"] is False
    assert MODEL_BLOCKER in row["blockers"]


def test_empty_catalogue_returns_no_competition_rows_and_no_prediction_readiness():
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
    assert report["competition_seasons"] == []
    assert report["summary"]["competition_season_count"] == 0
    assert report["summary"]["prediction_ready_competition_season_count"] == 0
    assert report["model_readiness"]["prediction_ready"] is False


def test_wrong_request_id_fails_closed():
    source = payload()
    with pytest.raises(OpenFootyV2CatalogueError):
        summarize_openfooty_competition_readiness(
            source, expected_request_id="different-request-id"
        )


def test_summary_does_not_mutate_the_catalogue_payload():
    source = payload()
    before = copy.deepcopy(source)
    summarize_openfooty_competition_readiness(
        source, expected_request_id=source["request_id"]
    )
    assert source == before
