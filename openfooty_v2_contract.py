"""Strict, read-only validation for the pinned OpenFooty prediction response v2."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Mapping
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


class OpenFootyV2ContractError(ValueError):
    """An OpenFooty v2 response fails schema or semantic validation."""


_SCHEMA_PATH = Path(__file__).resolve().parent / "contracts" / "prediction-data-response.v2.schema.json"


def validate_openfooty_v2_response(
    payload: Mapping[str, Any], *, expected_request_id: str
) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise OpenFootyV2ContractError("Response must be a JSON object.")
    if not isinstance(expected_request_id, str) or not expected_request_id:
        raise OpenFootyV2ContractError("Expected request correlation ID is required.")
    detached = json.loads(json.dumps(dict(payload), ensure_ascii=False, allow_nan=False))
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(detached),
        key=lambda error: (list(map(str, error.absolute_path)), error.message),
    )
    if errors:
        error = errors[0]
        path = ".".join(str(part) for part in error.absolute_path) or "<root>"
        raise OpenFootyV2ContractError(f"Schema validation failed at {path}: {error.message}")
    if detached["request_correlation_id"] != expected_request_id:
        raise OpenFootyV2ContractError(
            "Response request_correlation_id does not match the originating request."
        )

    fixture = detached["fixture"]
    selection = detached["fixture_readiness"]
    model = detached["model_readiness"]
    selection_ready = selection["selection_ready"] is True
    action_ready = detached["prediction_action_ready"] is True
    if action_ready and not selection_ready:
        raise OpenFootyV2ContractError(
            "prediction action cannot be ready when fixture selection is blocked."
        )
    if action_ready and (
        model["status"] != "approved" or not model["approved_evidence_ref"]
    ):
        raise OpenFootyV2ContractError(
            "prediction action requires approved model evidence and an evidence reference."
        )
    if selection_ready:
        if not isinstance(fixture, Mapping):
            raise OpenFootyV2ContractError(
                "selection-ready response requires a fixture object."
            )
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
            raise OpenFootyV2ContractError(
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
            raise OpenFootyV2ContractError(
                f"{side} team history count/completeness metadata is inconsistent."
            )
        fixture_ids = [item["source_fixture_id"] for item in matches]
        if len(set(fixture_ids)) != len(fixture_ids):
            raise OpenFootyV2ContractError(
                f"{side} team history contains duplicate fixture identities."
            )
        kickoffs = [
            datetime.fromisoformat(item["kickoff_at_utc"].replace("Z", "+00:00"))
            for item in matches
        ]
        if any(left >= right for left, right in zip(kickoffs, kickoffs[1:])):
            raise OpenFootyV2ContractError(
                f"{side} team history must be strictly oldest-to-newest."
            )
    home_away = detached.get("home_away_evidence")
    if home_away is not None:
        from openfooty_home_away_evidence import validate_openfooty_home_away_evidence

        try:
            validate_openfooty_home_away_evidence(home_away)
        except ValueError as error:
            raise OpenFootyV2ContractError(
                f"home_away_evidence is invalid: {error}"
            ) from error
        if not isinstance(fixture, Mapping):
            raise OpenFootyV2ContractError("home_away_evidence requires a fixture envelope.")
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
            raise OpenFootyV2ContractError("home_away_evidence does not match v2 fixture identity.")
    if detached["response_status"] != "DATA_AVAILABLE":
        if fixture is not None or selection_ready or action_ready:
            raise OpenFootyV2ContractError(
                "non-available response cannot expose a ready fixture."
            )
    return detached
