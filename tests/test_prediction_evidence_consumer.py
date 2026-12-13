"""Tests for consuming the engine evidence package and storing stages."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from openfooty_strength_of_schedule import (
    adapt_openfooty_strength_of_schedule_feature,
    validate_openfooty_strength_of_schedule_feature,
)
from prediction_evidence_consumer import (
    PredictionEvidenceError,
    consume_prediction_evidence_package,
)
from prediction_stage_store import (
    ImmutableStageConflict,
    PredictionStageStoreError,
    load_prediction_stages,
    save_prediction_stage,
    verify_stage_chain,
)

FIXTURE = Path(__file__).parent / "fixtures" / "prediction_evidence_package_v1.json"


def _package() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _rehash(package: dict) -> dict:
    body = {key: value for key, value in package.items() if key != "package_sha256"}
    package["package_sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return package


def _rehash_record(record: dict) -> dict:
    body = {key: value for key, value in record.items() if key != "record_sha256"}
    record["record_sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return record


def _mapper(home: float = 0.5, draw: float = 0.25, away: float = 0.25):
    return lambda _evidence: {"home": home, "draw": draw, "away": away}


def _consume(package: dict, **overrides):
    fixture = package.get("fixture") or {}
    kwargs = {
        "stage": "early",
        "predicted_at_utc": "2026-11-30T12:00:00Z",
        "expected_fixture_id": fixture.get("fixture_id"),
    }
    kwargs.update(overrides)
    return consume_prediction_evidence_package(package, **kwargs)


def test_engine_package_is_consumed_as_scores_only_without_inventing_probabilities():
    package = _package()
    record = _consume(package)

    assert record["status"] == "SCORES_ONLY"
    assert record["probabilities"] is None
    assert record["mapping_version"] is None
    assert record["model_version"] == "V1"
    assert record["component_scores"] is not None
    home = record["component_scores"]["home"]["components"]
    assert set(home) == {
        "recent_form",
        "goals_scored",
        "goals_conceded",
        "home_away",
        "strength_of_schedule",
    }
    assert "player_availability" not in home
    assert record["component_scores"]["home"]["tactical_rating"] is not None
    difference = record["component_difference"]
    assert difference["weights_redistributed"] is False
    assert difference["availability_included"] is False
    assert difference["terms"]["player_availability"] is None
    assert difference["weight_total_used"] == pytest.approx(0.95)
    assert "home:availability_unknown" in record["flags"]
    assert "home:tactics_provisional" in record["flags"]
    assert record["weights_redistributed"] is False
    assert record["missing_data_imputed"] is False
    assert len(record["record_sha256"]) == 64


def test_fitted_mapping_returns_valid_probabilities():
    record = _consume(_package(), probability_mapper=_mapper(), mapping_version="mapping:v1")
    assert record["status"] == "LIMITED"
    assert record["probabilities"] == {"home": 0.5, "draw": 0.25, "away": 0.25}
    assert sum(record["probabilities"].values()) == 1.0
    assert record["mapping_version"] == "mapping:v1"


def test_postponed_fixture_blocks_the_forecast():
    package = _package()
    package["fixture"]["lifecycle_status"] = "postponed"
    _rehash(package)
    record = _consume(package, probability_mapper=_mapper())
    assert record["status"] == "BLOCKED"
    assert "FIXTURE_POSTPONED" in record["blockers"]
    assert record["probabilities"] is None


def test_final_stage_requires_a_confirmed_xi():
    record = _consume(
        _package(),
        stage="final",
        predicted_at_utc="2026-12-07T18:00:00Z",
        probability_mapper=_mapper(),
    )
    assert record["status"] == "BLOCKED"
    assert "NO_CONFIRMED_XI" in record["blockers"]
    assert record["probabilities"] is None


def test_final_stage_accepts_confirmed_xi_and_known_availability():
    package = _package()
    for side in ("home", "away"):
        package["coverage"][side]["starting_xi_count"] = 11
        package["availability"][side]["status"] = "confirmed_available"
    _rehash(package)
    record = _consume(
        package,
        stage="final",
        predicted_at_utc="2026-12-07T18:00:00Z",
        probability_mapper=_mapper(),
    )
    assert "NO_CONFIRMED_XI" not in record["blockers"]
    assert record["status"] != "BLOCKED"
    assert "home:availability_unknown" not in record["flags"]
    assert record["probabilities"] == {"home": 0.5, "draw": 0.25, "away": 0.25}


def test_tampered_package_is_rejected():
    package = _package()
    package["coverage"]["home"]["recent_matches"] = 99
    with pytest.raises(PredictionEvidenceError, match="package_sha256"):
        _consume(package)


def test_engine_sos_feature_is_accepted_by_the_app_adapter():
    package = _package()
    feature = package["strength_of_schedule"]
    validate_openfooty_strength_of_schedule_feature(feature)
    fixture = package["fixture"]
    adapted = adapt_openfooty_strength_of_schedule_feature(
        feature,
        expected_fixture_id=fixture["fixture_id"],
        expected_competition_id=fixture["competition_id"],
        expected_season_id=fixture["season_id"],
        expected_kickoff_utc=fixture["kickoff_at_utc"],
        expected_home_team_id=fixture["home_team_id"],
        expected_away_team_id=fixture["away_team_id"],
    )
    assert adapted["complete"] is True
    assert adapted["prediction_score"] is None
    assert adapted["prediction_probabilities"] is None


def test_stage_store_keeps_every_stage_immutable_and_is_idempotent(tmp_path):
    package = _package()
    database = tmp_path / "predictions.sqlite3"
    early = _consume(package)
    updated = _consume(package, stage="updated", predicted_at_utc="2026-12-05T12:00:00Z")

    save_prediction_stage(database, early)
    save_prediction_stage(database, updated)
    save_prediction_stage(database, early)  # identical content is idempotent

    records = load_prediction_stages(database, fixture_id=early["fixture_id"])
    assert [record["stage"] for record in records] == ["early", "updated"]
    assert records[0]["component_scores"] == early["component_scores"]
    assert records[0]["record_sha256"] == early["record_sha256"]

    chain = verify_stage_chain(database, fixture_id=early["fixture_id"])
    assert chain == {
        "fixture_id": early["fixture_id"],
        "stages": ["early", "updated"],
        "record_count": 2,
        "immutable": True,
        "rewritten": False,
    }


def test_stage_store_rejects_rewriting_a_saved_stage(tmp_path):
    package = _package()
    database = tmp_path / "predictions.sqlite3"
    early = _consume(package)
    save_prediction_stage(database, early)

    rewritten = copy.deepcopy(early)
    rewritten["status"] = "FULL"
    _rehash_record(rewritten)
    with pytest.raises(ImmutableStageConflict):
        save_prediction_stage(database, rewritten)

    records = load_prediction_stages(database, fixture_id=early["fixture_id"])
    assert len(records) == 1
    assert records[0]["status"] == "SCORES_ONLY"


def test_three_stage_chain_keeps_early_and_updated_forecasts_unchanged(tmp_path):
    early_package = _package()
    final_package = _package()
    for side in ("home", "away"):
        final_package["coverage"][side]["starting_xi_count"] = 11
        final_package["availability"][side]["status"] = "confirmed_available"
    _rehash(final_package)

    database = tmp_path / "predictions.sqlite3"
    early = _consume(early_package, probability_mapper=_mapper())
    updated = _consume(
        early_package,
        stage="updated",
        predicted_at_utc="2026-12-05T12:00:00Z",
        probability_mapper=_mapper(),
    )
    final = _consume(
        final_package,
        stage="final",
        predicted_at_utc="2026-12-07T18:00:00Z",
        probability_mapper=_mapper(),
    )
    assert final["status"] != "BLOCKED"
    for record in (early, updated, final):
        save_prediction_stage(database, record)

    records = load_prediction_stages(database, fixture_id=early["fixture_id"])
    assert [record["stage"] for record in records] == ["early", "updated", "final"]
    assert records[0]["record_sha256"] == early["record_sha256"]
    assert records[1]["record_sha256"] == updated["record_sha256"]
    assert records[2]["record_sha256"] == final["record_sha256"]
    assert records[0]["probabilities"] == {"home": 0.5, "draw": 0.25, "away": 0.25}
    assert records[2]["probabilities"] == {"home": 0.5, "draw": 0.25, "away": 0.25}
    assert verify_stage_chain(database, fixture_id=early["fixture_id"])["stages"] == [
        "early",
        "updated",
        "final",
    ]


def test_stage_store_rejects_a_tampered_record_hash(tmp_path):
    record = _consume(_package())
    record["status"] = "FULL"
    with pytest.raises(PredictionStageStoreError, match="record_sha256"):
        save_prediction_stage(tmp_path / "predictions.sqlite3", record)


def test_probability_mapping_must_sum_to_one():
    with pytest.raises(PredictionEvidenceError, match="sum to one"):
        _consume(_package(), probability_mapper=_mapper(0.6, 0.3, 0.3))


def test_blocked_stage_never_calls_the_probability_mapping():
    package = _package()
    package["fixture"]["lifecycle_status"] = "postponed"
    _rehash(package)
    called = False

    def mapper(_evidence):
        nonlocal called
        called = True
        return {"home": 0.5, "draw": 0.25, "away": 0.25}

    record = _consume(package, probability_mapper=mapper)
    assert record["status"] == "BLOCKED"
    assert called is False
    assert record["probabilities"] is None


def test_blocked_engine_response_is_reported_without_scores():
    package = _package()
    package["response_status"] = "BLOCKED"
    package["fixture"] = None
    package["strength_of_schedule"] = None
    package["coverage"] = None
    package["availability"] = None
    package["readiness"] = {
        "status": "BLOCKED",
        "blockers": ["fixture_evidence_unavailable"],
        "flags": [],
        "policy_version": "pdf-minimum-v1",
    }
    package["missing_fields"] = ["fixture"]
    package["blockers"] = ["fixture_evidence_unavailable"]
    _rehash(package)

    record = _consume(package, expected_fixture_id=None)
    assert record["status"] == "BLOCKED"
    assert record["component_scores"] is None
    assert record["probabilities"] is None
    assert record["fixture_id"] is None
