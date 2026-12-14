"""Strict, read-only validation for the pinned OpenFooty prediction response v3."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator, FormatChecker

CONTRACT_VERSION = "openfooty-prediction-data-v3"
AVAILABILITY_STATUSES = {
    "confirmed_available",
    "confirmed_unavailable",
    "doubtful",
    "unknown",
}
TACTICS_BASES = {"measured", "provisional", "rule_scored", "unavailable"}
TACTIC_SUB_SCORES = (
    "playing_style",
    "defensive_structure",
    "attacking_approach",
    "tactical_compatibility",
)

_SCHEMA_PATH = Path(__file__).resolve().parent / "contracts" / "prediction-data-response.v3.schema.json"


class OpenFootyV3ContractError(ValueError):
    """An OpenFooty v3 response fails schema or semantic validation."""


def _status(count: int, minimum: int, full: int) -> str:
    if count >= full:
        return "full"
    if count >= minimum:
        return "limited"
    return "insufficient"


def _check_coverage(block: Any, *, count: int, label: str) -> None:
    if not isinstance(block, Mapping):
        raise OpenFootyV3ContractError(f"{label} evidence coverage must be an object.")
    if block.get("count") != count:
        raise OpenFootyV3ContractError(f"{label} coverage count does not match its matches.")
    minimum = block.get("minimum")
    full = block.get("full")
    if (
        isinstance(minimum, bool)
        or isinstance(full, bool)
        or not isinstance(minimum, int)
        or not isinstance(full, int)
        or not 0 <= minimum <= full
    ):
        raise OpenFootyV3ContractError(f"{label} coverage thresholds are invalid.")
    if block.get("status") != _status(count, minimum, full):
        raise OpenFootyV3ContractError(f"{label} coverage status contradicts its count.")


def _validate_v3_profile(side: str, profile: Mapping[str, Any]) -> None:
    matches = profile["recent_matches"]
    coverage = profile["evidence_coverage"]
    _check_coverage(coverage["recent_matches"], count=len(matches), label=f"{side}.recent_matches")
    venue_count = sum(1 for item in matches if item.get("venue") == side)
    _check_coverage(coverage["venue_matches"], count=venue_count, label=f"{side}.venue_matches")
    rated_count = sum(
        1 for item in matches if item.get("opponent_strength_status") == "rated"
    )
    _check_coverage(coverage["rated_opponents"], count=rated_count, label=f"{side}.rated_opponents")

    availability = profile["availability"]
    if availability["status"] not in AVAILABILITY_STATUSES:
        raise OpenFootyV3ContractError(f"{side} availability status is not recognised.")
    if availability["status"] == "unknown" and availability["players"]:
        raise OpenFootyV3ContractError(f"{side} unknown availability cannot carry confirmed players.")

    tactics = profile["tactics"]
    if tactics["assessment_basis"] not in TACTICS_BASES:
        raise OpenFootyV3ContractError(f"{side} tactics assessment basis is not recognised.")
    if tactics["assessment_basis"] == "unavailable" and any(
        tactics.get(name) is not None for name in TACTIC_SUB_SCORES
    ):
        raise OpenFootyV3ContractError(f"{side} unavailable tactics cannot carry sub-scores.")
    if tactics["assessment_basis"] == "rule_scored":
        if tactics["matches_reviewed"] < 3:
            raise OpenFootyV3ContractError(
                f"{side} rule-scored tactics require at least three reviewed matches."
            )
        if not tactics.get("rules_version"):
            raise OpenFootyV3ContractError(
                f"{side} rule-scored tactics require a rules version."
            )
        for name in TACTIC_SUB_SCORES:
            value = tactics.get(name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise OpenFootyV3ContractError(
                    f"{side} rule-scored tactics require numeric {name}."
                )

    for item in matches:
        status = item.get("opponent_strength_status")
        value = item.get("opponent_strength")
        rated = isinstance(value, (int, float)) and not isinstance(value, bool)
        if status == "rated" and not rated:
            raise OpenFootyV3ContractError(f"{side} rated opponent strength must be numeric.")
        if status != "rated" and value is not None:
            raise OpenFootyV3ContractError(f"{side} unrated opponent strength must be null.")
        if status not in {"rated", "unrated"}:
            raise OpenFootyV3ContractError(f"{side} opponent strength status is not recognised.")
        if value is None and not item.get("opponent_strength_unavailable_reason"):
            raise OpenFootyV3ContractError(
                f"{side} null opponent strength requires an unavailable reason."
            )
        if status == "rated" and item.get("opponent_strength_basis") not in {"points_rate_x100", "ppg38_x100"}:
            raise OpenFootyV3ContractError(f"{side} rated opponent strength basis is invalid.")
        if status == "unrated" and item.get("opponent_strength_basis") != "unavailable":
            raise OpenFootyV3ContractError(f"{side} unrated opponent strength basis is invalid.")


def validate_openfooty_v3_response(
    payload: Mapping[str, Any], *, expected_request_id: str
) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise OpenFootyV3ContractError("Response must be a JSON object.")
    if not isinstance(expected_request_id, str) or not expected_request_id:
        raise OpenFootyV3ContractError("Expected request correlation ID is required.")
    detached = json.loads(json.dumps(dict(payload), ensure_ascii=False, allow_nan=False))
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(detached),
        key=lambda error: (list(map(str, error.absolute_path)), error.message),
    )
    if errors:
        error = errors[0]
        path = ".".join(str(part) for part in error.absolute_path) or "<root>"
        raise OpenFootyV3ContractError(f"Schema validation failed at {path}: {error.message}")
    if detached["contract_version"] != CONTRACT_VERSION:
        raise OpenFootyV3ContractError("Unsupported prediction response contract version.")
    if not str(detached.get("policy_version") or "").strip():
        raise OpenFootyV3ContractError("v3 response requires a policy_version.")
    if detached["request_correlation_id"] != expected_request_id:
        raise OpenFootyV3ContractError(
            "Response request_correlation_id does not match the originating request."
        )

    fixture = detached["fixture"]
    selection = detached["fixture_readiness"]
    model = detached["model_readiness"]
    selection_ready = selection["selection_ready"] is True
    action_ready = detached["prediction_action_ready"] is True
    if action_ready and not selection_ready:
        raise OpenFootyV3ContractError(
            "prediction action cannot be ready when fixture selection is blocked."
        )
    if action_ready and (
        model["status"] != "approved" or not model["approved_evidence_ref"]
    ):
        raise OpenFootyV3ContractError(
            "prediction action requires approved model evidence and an evidence reference."
        )
    if selection_ready:
        if not isinstance(fixture, Mapping):
            raise OpenFootyV3ContractError("selection-ready response requires a fixture object.")
        identity = fixture["canonical_identity"]
        lifecycle = fixture["lifecycle"]
        kickoff = fixture["kickoff"]
        provenance = fixture["provenance"]
        freshness = fixture["freshness"]
        schedule_evidence = fixture["schedule_evidence"]
        valid_selection = (
            identity["status"] == "evidence_reviewed"
            and bool(identity["fixture_id"])
            and bool(identity["home_team_id"])
            and bool(identity["away_team_id"])
            and lifecycle["confirmation_status"] == "confirmed"
            and lifecycle["confirmed_status"] == "scheduled"
            and kickoff["evidence_status"] == "exact"
            and bool(kickoff["kickoff_at_utc"])
            and bool(provenance["source_url"])
            and bool(provenance["retrieved_at_utc"])
            and bool(provenance["parser_version"])
            and freshness["status"] == "fresh"
            and freshness["limit_hours"] == 24
            and isinstance(freshness["age_hours"], (int, float))
            and not isinstance(freshness["age_hours"], bool)
            and 0 <= freshness["age_hours"] <= 24
            and isinstance(schedule_evidence, Mapping)
            and schedule_evidence["freshness_status"] == "fresh"
            and bool(schedule_evidence["source_publisher"])
            and bool(schedule_evidence["source_url"])
            and bool(schedule_evidence["retrieved_at_utc"])
            and bool(schedule_evidence["payload_sha256"])
            and bool(schedule_evidence["retained_artifact_ref"])
            and bool(schedule_evidence["evidence_refs"])
            and bool(schedule_evidence["reviewer_id"])
            and bool(schedule_evidence["reviewed_at_utc"])
            and schedule_evidence["kickoff_evidence_status"] == "exact"
            and schedule_evidence["kickoff_at_utc"] == kickoff["kickoff_at_utc"]
            and schedule_evidence["limit_hours"] == 24
            and isinstance(schedule_evidence["age_hours"], (int, float))
            and not isinstance(schedule_evidence["age_hours"], bool)
            and 0 <= schedule_evidence["age_hours"] <= schedule_evidence["limit_hours"]
        )
        if not valid_selection:
            raise OpenFootyV3ContractError(
                "selection_ready contradicts fixture identity, lifecycle, kickoff, provenance or freshness evidence."
            )

    for side in ("home", "away"):
        profile = detached["team_profiles"].get(side)
        if profile is None:
            continue
        matches = profile["recent_matches"]
        count = profile["history_match_count"]
        complete = profile["history_complete"]
        if (
            profile["profile_version"] != "openfooty-canonical-team-history-profile-v1"
            or count != len(matches)
            or complete is not (count == 10)
        ):
            raise OpenFootyV3ContractError(
                f"{side} team history count/completeness metadata is inconsistent."
            )
        fixture_ids = [item["source_fixture_id"] for item in matches]
        if len(set(fixture_ids)) != len(fixture_ids):
            raise OpenFootyV3ContractError(
                f"{side} team history contains duplicate fixture identities."
            )
        kickoffs = [
            datetime.fromisoformat(item["kickoff_at_utc"].replace("Z", "+00:00"))
            for item in matches
        ]
        if any(left >= right for left, right in zip(kickoffs, kickoffs[1:])):
            raise OpenFootyV3ContractError(
                f"{side} team history must be strictly oldest-to-newest."
            )
        _validate_v3_profile(side, profile)

    home_away = detached.get("home_away_evidence")
    if home_away is not None:
        from openfooty_home_away_evidence import validate_openfooty_home_away_evidence

        try:
            validate_openfooty_home_away_evidence(home_away)
        except ValueError as error:
            raise OpenFootyV3ContractError(f"home_away_evidence is invalid: {error}") from error
        if not isinstance(fixture, Mapping):
            raise OpenFootyV3ContractError("home_away_evidence requires a fixture envelope.")
        identity = fixture["canonical_identity"]
        target = home_away["target_fixture"]
        if (
            target["canonical_fixture_id"] != identity["fixture_id"]
            or target["canonical_home_team_id"] != identity["home_team_id"]
            or target["canonical_away_team_id"] != identity["away_team_id"]
            or target["competition_id"] != fixture["competition_id"]
            or target["season_id"] != fixture["season_id"]
            or target["kickoff_at_utc"] != fixture["kickoff"]["kickoff_at_utc"]
        ):
            raise OpenFootyV3ContractError("home_away_evidence does not match v3 fixture identity.")

    if detached["response_status"] != "DATA_AVAILABLE":
        if fixture is not None or selection_ready or action_ready:
            raise OpenFootyV3ContractError("non-available response cannot expose a ready fixture.")
    return detached
