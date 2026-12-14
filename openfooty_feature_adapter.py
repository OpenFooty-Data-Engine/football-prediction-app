"""Loss-preserving OpenFooty v1 to model-profile evidence adapter.

This module maps validated source observations into the existing model profile
shape. It deliberately does not calculate ratings, impute missing values, or
enable prediction execution.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

from openfooty_contract import validate_openfooty_response
from openfooty_v2_compatibility import adapt_openfooty_v2_response_to_model_profiles
from openfooty_v3_compatibility import adapt_openfooty_v3_response_to_model_profiles

ADAPTER_VERSION = "openfooty-model-evidence-adapter-v1"

MODEL_SCORE_FIELDS = (
    "home_rating",
    "away_rating",
    "player_availability",
    "playing_style",
    "defensive_structure",
    "attacking_approach",
    "tactical_compatibility",
)


def _model_match(match: Mapping[str, Any]) -> dict[str, Any]:
    """Map one history observation without changing values or chronology."""
    return {
        "fixture_id": match.get("fixture_id"),
        "kickoff_at_utc": match.get("kickoff_at_utc"),
        "kickoff_at": match.get("kickoff_at_utc"),
        "venue": match.get("venue"),
        "opponent_id": match.get("opponent_id"),
        "opponent_name": match.get("opponent_name"),
        "goals_for": match.get("goals_for"),
        "goals_against": match.get("goals_against"),
        "opponent_strength": match.get("opponent_strength"),
        "statistics": match.get("statistics"),
        "source_provenance": match.get("source_provenance"),
    }


def _model_profile(profile: Mapping[str, Any] | None, side: str) -> dict[str, Any] | None:
    if not isinstance(profile, Mapping):
        return None
    source_matches = [
        _model_match(match)
        for match in profile.get("recent_matches", [])
        if isinstance(match, Mapping)
    ]
    # The engine's form/tactical analyzers expect newest-first input. Sort by
    # the verified UTC instant instead of assuming the source array's order.
    model_matches = sorted(
        source_matches,
        key=lambda match: datetime.fromisoformat(
            match["kickoff_at_utc"].replace("Z", "+00:00")
        ),
        reverse=True,
    )
    mapped = {
        "id": profile.get("team_id"),
        "name": profile.get("team_name"),
        "matches": model_matches,
        "source_recent_matches": source_matches,
        "source_history_order": "as_received",
        "model_history_order": "newest_first",
        "availability_evidence": profile.get("availability"),
        "source_provenance": profile.get("source_provenance"),
    }
    # v1 provides evidence, not approved model component scores. Keep these
    # explicitly null so the existing strict component gate remains fail-closed.
    for field in MODEL_SCORE_FIELDS:
        mapped[field] = None
    mapped["model_role"] = side
    return mapped


def adapt_openfooty_response_to_model_profiles(
    payload: Mapping[str, Any],
    *,
    expected_request_id: str,
) -> dict[str, Any]:
    """Return loss-preserving model-shaped evidence from a validated v1 response.

    A non-DATA_AVAILABLE response is returned as blocked metadata with no
    model profiles. Even DATA_AVAILABLE never enables prediction execution.
    """
    if payload.get("contract_version") == "openfooty-prediction-data-v3":
        return adapt_openfooty_v3_response_to_model_profiles(
            payload, expected_request_id=expected_request_id
        )
    if payload.get("contract_version") == "openfooty-prediction-data-v2":
        return adapt_openfooty_v2_response_to_model_profiles(
            payload, expected_request_id=expected_request_id
        )
    response = validate_openfooty_response(
        payload, expected_request_id=expected_request_id
    )
    fixture = response.get("fixture")
    diagnostics = response["diagnostics"]
    fixture_context = None
    if isinstance(fixture, Mapping):
        fixture_context = {
            "id": fixture.get("fixture_id"),
            "fixture_id": fixture.get("fixture_id"),
            "competition_id": fixture.get("competition_id"),
            "season_id": fixture.get("season_id"),
            "home_team_id": fixture.get("home_team_id"),
            "away_team_id": fixture.get("away_team_id"),
            "home_team": fixture.get("home_team"),
            "away_team": fixture.get("away_team"),
            "starting_at": fixture.get("kickoff_at_utc"),
            "status": fixture.get("status"),
            "source_provenance": fixture.get("source_provenance"),
        }

    available = response["response_status"] == "DATA_AVAILABLE"
    source_profiles = response["team_profiles"]
    profiles = (
        {
            "home": _model_profile(source_profiles.get("home"), "home"),
            "away": _model_profile(source_profiles.get("away"), "away"),
        }
        if available
        else {"home": None, "away": None}
    )
    return {
        "adapter_version": ADAPTER_VERSION,
        "contract_version": response["contract_version"],
        "request_id": response["request_id"],
        "response_status": response["response_status"],
        "status": "mapped_evidence" if available else "blocked_response",
        "fixture_context": fixture_context,
        "profiles": profiles,
        "diagnostics": diagnostics,
        "model_score_fields_unavailable_from_v1": list(MODEL_SCORE_FIELDS),
        "prediction_execution_enabled": False,
        "prediction_executed": False,
        "ledger_write_performed": False,
        "missing_data_imputed": False,
        "weights_redistributed": False,
    }
