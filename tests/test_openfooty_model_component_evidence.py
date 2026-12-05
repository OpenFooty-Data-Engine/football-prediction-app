from __future__ import annotations

import json
from pathlib import Path

import pytest

from openfooty_model_component_evidence import (
    OpenFootyModelComponentEvidenceError,
    validate_openfooty_model_component_evidence,
)

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = {
    "recent_form": 20,
    "goals_scored": 10,
    "goals_conceded": 10,
    "home_away": 10,
    "strength_of_schedule": 15,
    "player_availability": 5,
    "playing_style": 6,
    "defensive_structure": 7,
    "attacking_approach": 7,
    "tactical_compatibility": 10,
}


def fixture_identity():
    return {
        "fixture_id": "20000000-0000-4000-8000-000000000001",
        "home_team_id": "10000000-0000-4000-8000-000000000001",
        "away_team_id": "10000000-0000-4000-8000-000000000002",
        "competition_id": "league-1",
        "season_id": "season-2026-27",
        "kickoff_at_utc": "2026-11-30T19:00:00Z",
        "source_id": "provider-a",
        "source_fixture_id": "native-123",
    }


def evidence_payload():
    identity = fixture_identity()
    return {
        "contract_version": "openfooty-model-component-evidence-v1",
        "weight_config_id": "openfooty-original-model-weights-v1",
        "generated_at_utc": "2026-11-29T18:00:00Z",
        "scoring_enabled": False,
        "target_fixture": {
            "canonical_fixture_id": identity["fixture_id"],
            "canonical_home_team_id": identity["home_team_id"],
            "canonical_away_team_id": identity["away_team_id"],
            "competition_id": identity["competition_id"],
            "season_id": identity["season_id"],
            "kickoff_at_utc": identity["kickoff_at_utc"],
        },
        "components": {
            name: {
                "weight_percent": weight,
                "status": "not_supplied",
                "score": None,
                "score_unit": None,
                "algorithm_version": None,
                "evidence_refs": [],
                "blockers": ["fixture_specific_feature_record_not_available"],
            }
            for name, weight in WEIGHTS.items()
        },
        "blockers": [
            "fixture_specific_feature_record_not_available",
            "weighted_scoring_not_implemented",
            "prediction_and_training_use_disabled",
        ],
    }


def test_validates_fixture_bound_blocked_component_evidence():
    result = validate_openfooty_model_component_evidence(
        evidence_payload(), expected_fixture_identity=fixture_identity()
    )
    assert result["scoring_enabled"] is False
    assert len(result["components"]) == 10
    assert sum(item["weight_percent"] for item in result["components"].values()) == 100


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("fixture_id", "different-fixture"),
        ("home_team_id", "different-home"),
        ("away_team_id", "different-away"),
        ("competition_id", "different-competition"),
        ("season_id", "different-season"),
        ("kickoff_at_utc", "2026-11-30T20:00:00Z"),
    ],
)
def test_rejects_fixture_identity_mismatch(field, value):
    expected = fixture_identity()
    expected[field] = value
    with pytest.raises(OpenFootyModelComponentEvidenceError, match="identity mismatch"):
        validate_openfooty_model_component_evidence(
            evidence_payload(), expected_fixture_identity=expected
        )


def test_rejects_changed_component_weight():
    payload = evidence_payload()
    payload["components"]["recent_form"]["weight_percent"] = 19
    with pytest.raises(OpenFootyModelComponentEvidenceError):
        validate_openfooty_model_component_evidence(
            payload, expected_fixture_identity=fixture_identity()
        )


def test_rejects_non_null_score_for_unapproved_component():
    payload = evidence_payload()
    payload["components"]["recent_form"]["score"] = 0
    with pytest.raises(OpenFootyModelComponentEvidenceError):
        validate_openfooty_model_component_evidence(
            payload, expected_fixture_identity=fixture_identity()
        )


def test_rejects_missing_component():
    payload = evidence_payload()
    del payload["components"]["recent_form"]
    with pytest.raises(OpenFootyModelComponentEvidenceError):
        validate_openfooty_model_component_evidence(
            payload, expected_fixture_identity=fixture_identity()
        )
