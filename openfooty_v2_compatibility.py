"""Loss-preserving compatibility bridge for OpenFooty prediction response v2."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

from openfooty_home_away_evidence import adapt_openfooty_home_away_evidence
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
    source_matches = [dict(item) for item in profile.get("recent_matches", [])]
    # Preserve the engine's source-native fields, while adding the exact aliases
    # expected by the existing app feature-snapshot schema. The source view above
    # remains unchanged and oldest-to-newest.
    model_source_matches = [
        {
            **item,
            "fixture_id": item.get("source_fixture_id"),
            "kickoff_at": item.get("kickoff_at_utc"),
        }
        for item in source_matches
    ]
    # Contract v2 carries history oldest-to-newest; the existing app analyzers
    # consume newest-first. Keep the source sequence and create a separate,
    # timestamp-ordered model view so the 60/40 recency policy is not reversed.
    model_matches = sorted(
        model_source_matches,
        key=lambda match: datetime.fromisoformat(
            match["kickoff_at_utc"].replace("Z", "+00:00")
        ),
        reverse=True,
    )
    mapped = {
        "id": profile.get("canonical_team_id"),
        "name": profile.get("team_name"),
        "profile_version": profile.get("profile_version"),
        "history_match_count": profile.get("history_match_count"),
        "history_complete": profile.get("history_complete"),
        "matches": model_matches,
        "source_recent_matches": source_matches,
        "source_history_order": "oldest_to_newest",
        "model_history_order": "newest_first",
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
            "schedule_evidence": dict(fixture["schedule_evidence"]) if isinstance(fixture.get("schedule_evidence"), Mapping) else None,
            "freshness": dict(fixture.get("freshness", {})),
            "canonical_identity_status": identity.get("status"),
        }
    home_away_source = response.get("home_away_evidence")
    home_away_evidence = None
    if home_away_source is not None and fixture_context is not None:
        home_away_evidence = adapt_openfooty_home_away_evidence(
            home_away_source,
            expected_fixture_id=fixture_context["fixture_id"],
            expected_competition_id=fixture_context["competition_id"],
            expected_season_id=fixture_context["season_id"],
            expected_kickoff_utc=fixture_context["starting_at"],
            expected_home_team_id=fixture_context["home_team_id"],
            expected_away_team_id=fixture_context["away_team_id"],
        )
    available = response[
        "response_status"
    ] == "DATA_AVAILABLE"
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
        "home_away_evidence": home_away_evidence,
        "diagnostics": dict(response["diagnostics"]),
        "model_score_fields_unavailable_from_v2": list(MODEL_SCORE_FIELDS),
        "prediction_action_ready": response["prediction_action_ready"],
        "prediction_execution_enabled": False,
        "prediction_executed": False,
        "ledger_write_performed": False,
        "missing_data_imputed": False,
        "weights_redistributed": False,
    }
