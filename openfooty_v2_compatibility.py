"""Loss-preserving compatibility bridge for OpenFooty prediction response v2."""
from __future__ import annotations

from typing import Any, Mapping

from openfooty_v2_contract import (
    OpenFootyV2ContractError,
    validate_openfooty_v2_response,
)

ADAPTER_VERSION = "openfooty-model-evidence-adapter-v2"
MODEL_SCORE_FIELDS = (
    "home_rating", "away_rating", "player_availability", "playing_style",
    "defensive_structure", "attacking_approach", "tactical_compatibility",
)


def _profile(profile: Mapping[str, Any] | None, side: str) -> dict[str, Any] | None:
    if not isinstance(profile, Mapping):
        return None
    mapped = {
        "id": profile.get("canonical_team_id"),
        "name": profile.get("team_name"),
        "profile_version": profile.get("profile_version"),
        "history_match_count": profile.get("history_match_count"),
        "history_complete": profile.get("history_complete"),
        "matches": [dict(item) for item in profile.get("recent_matches", [])],
        "availability_evidence": profile.get("availability"),
        "source_provenance": [dict(item) for item in profile.get("source_provenance", [])],
        "model_role": side,
    }
    for field in MODEL_SCORE_FIELDS:
        mapped[field] = None
    return mapped


def adapt_openfooty_v2_response_to_model_profiles(
    payload: Mapping[str, Any], *, expected_request_id: str
) -> dict[str, Any]:
    """Map v2 evidence without translating source-native IDs into canonical IDs."""
    response = validate_openfooty_v2_response(
        payload, expected_request_id=expected_request_id
    )
    fixture = response.get("fixture")
    fixture_context = None
    if isinstance(fixture, Mapping):
        identity = fixture["canonical_identity"]
        fixture_context = {
            "id": identity.get("fixture_id"),
            "fixture_id": identity.get("fixture_id"),
            "competition_id": fixture.get("competition_id"),
            "season_id": fixture.get("season_id"),
            "home_team_id": identity.get("home_team_id"),
            "away_team_id": identity.get("away_team_id"),
            "home_team": fixture.get("home_team_name"),
            "away_team": fixture.get("away_team_name"),
            "starting_at": fixture.get("kickoff", {}).get("kickoff_at_utc"),
            "status": fixture.get("lifecycle", {}).get("confirmed_status"),
            "source_identity": dict(fixture.get("source_identity", {})),
            "source_provenance": dict(fixture.get("provenance", {})),
            "freshness": dict(fixture.get("freshness", {})),
            "canonical_identity_status": identity.get("status"),
        }
    available = response["response_status"] == "DATA_AVAILABLE"
    source_profiles = response["team_profiles"]
    profiles = (
        {
            "home": _profile(source_profiles.get("home"), "home"),
            "away": _profile(source_profiles.get("away"), "away"),
        }
        if available else {"home": None, "away": None}
    )
    return {
        "adapter_version": ADAPTER_VERSION,
        "contract_version": response["contract_version"],
        "request_id": response["request_correlation_id"],
        "request_correlation_id": response["request_correlation_id"],
        "response_status": response["response_status"],
        "status": "mapped_evidence" if available else "blocked_response",
        "fixture_context": fixture_context,
        "fixture_readiness": dict(response["fixture_readiness"]),
        "model_readiness": dict(response["model_readiness"]),
        "profiles": profiles,
        "diagnostics": dict(response["diagnostics"]),
        "model_score_fields_unavailable_from_v2": list(MODEL_SCORE_FIELDS),
        "prediction_action_ready": response["prediction_action_ready"],
        "prediction_execution_enabled": False,
        "prediction_executed": False,
        "ledger_write_performed": False,
        "missing_data_imputed": False,
        "weights_redistributed": False,
    }
