"""Read-only validation for the pinned OpenFooty prediction-data response contract.

This module validates a response artifact only. It performs no network access,
provider collection, database writes, fixture mutation, or model calculation.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
import re
from typing import Any, Mapping

CONTRACT_VERSION = "openfooty-prediction-data-v1"
RESPONSE_STATUSES = {
    "DATA_AVAILABLE", "FIXTURE_NOT_FOUND", "FIXTURE_AMBIGUOUS",
    "DATA_INCOMPLETE", "ERROR",
}
PROVENANCE_STATUSES = {"verified", "accepted", "quarantined", "invalid", "conflict"}
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,79}$")
SHA256_PATTERN = re.compile(r"^[a-fA-F0-9]{64}$")
GIT_SHA_PATTERN = re.compile(r"^[a-fA-F0-9]{40}$")
ARTIFACT_DIGEST_PATTERN = re.compile(r"^sha256:[a-fA-F0-9]{64}$")
SNAPSHOT_FIELDS = {
    "status", "collection_workflow", "collection_run_id", "collection_head_sha",
    "collection_created_at_utc", "collection_updated_at_utc", "artifact_id",
    "artifact_name", "artifact_digest", "age_hours", "selection_policy", "reason",
}
SNAPSHOT_SELECTION_POLICY = (
    "latest_successful_main_collection_with_unexpired_expected_artifact_within_36h"
)


class OpenFootyContractError(ValueError):
    """Response does not conform to the supported OpenFooty contract."""


def _utc_timestamp(value: Any, field: str, *, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    if not isinstance(value, str) or not value.endswith("Z"):
        raise OpenFootyContractError(f"{field} must be an ISO-8601 UTC timestamp ending in Z.")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        raise OpenFootyContractError(f"{field} is not a valid ISO-8601 timestamp.") from None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise OpenFootyContractError(f"{field} must use UTC.")


def _number(value: Any, field: str, *, minimum: float | None = None,
            maximum: float | None = None, nullable: bool = True) -> None:
    if value is None and nullable:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise OpenFootyContractError(f"{field} must be numeric" + (" or null." if nullable else "."))
    number = float(value)
    if not math.isfinite(number):
        raise OpenFootyContractError(f"{field} must be finite.")
    if minimum is not None and number < minimum:
        raise OpenFootyContractError(f"{field} is below its minimum {minimum}.")
    if maximum is not None and number > maximum:
        raise OpenFootyContractError(f"{field} is above its maximum {maximum}.")


def _provenance(rows: Any, field: str) -> None:
    if not isinstance(rows, list):
        raise OpenFootyContractError(f"{field} must be an array.")
    for index, item in enumerate(rows):
        path = f"{field}[{index}]"
        if not isinstance(item, Mapping):
            raise OpenFootyContractError(f"{path} must be an object.")
        if not isinstance(item.get("source_id"), str) or not item["source_id"].strip():
            raise OpenFootyContractError(f"{path}.source_id is required.")
        _utc_timestamp(item.get("retrieved_at_utc"), f"{path}.retrieved_at_utc")
        _utc_timestamp(item.get("source_updated_at_utc"), f"{path}.source_updated_at_utc", nullable=True)
        if item.get("validation_status") not in PROVENANCE_STATUSES:
            raise OpenFootyContractError(f"{path}.validation_status is unsupported.")
        digest = item.get("payload_sha256")
        if digest is not None and (not isinstance(digest, str) or not SHA256_PATTERN.fullmatch(digest)):
            raise OpenFootyContractError(f"{path}.payload_sha256 must be a SHA-256 hex digest or null.")


def _source_snapshot(value: Any, field: str) -> str:
    """Validate the exact canonical collection run and artifact selected by the engine."""
    if not isinstance(value, Mapping) or set(value) != SNAPSHOT_FIELDS:
        raise OpenFootyContractError(f"{field} has an invalid field set.")
    if value.get("status") not in {"validated", "unavailable", "invalid"}:
        raise OpenFootyContractError(f"{field}.status is unsupported.")
    if value.get("collection_workflow") != "collect-football-data.yml":
        raise OpenFootyContractError(f"{field}.collection_workflow is unsupported.")
    if value.get("selection_policy") != SNAPSHOT_SELECTION_POLICY:
        raise OpenFootyContractError(f"{field}.selection_policy is unsupported.")
    for key in ("collection_run_id", "collection_head_sha", "artifact_id",
                "artifact_name", "artifact_digest", "reason"):
        item = value.get(key)
        if item is not None and (not isinstance(item, str) or not item.strip()):
            raise OpenFootyContractError(f"{field}.{key} must be a non-empty string or null.")
    head_sha = value.get("collection_head_sha")
    if head_sha is not None and not GIT_SHA_PATTERN.fullmatch(head_sha):
        raise OpenFootyContractError(f"{field}.collection_head_sha must be a 40-character Git SHA.")
    digest = value.get("artifact_digest")
    if digest is not None and not ARTIFACT_DIGEST_PATTERN.fullmatch(digest):
        raise OpenFootyContractError(f"{field}.artifact_digest must be a SHA-256 artifact digest or null.")
    _utc_timestamp(
        value.get("collection_created_at_utc"),
        f"{field}.collection_created_at_utc",
        nullable=True,
    )
    _utc_timestamp(
        value.get("collection_updated_at_utc"),
        f"{field}.collection_updated_at_utc",
        nullable=True,
    )
    _number(value.get("age_hours"), f"{field}.age_hours", minimum=0)
    if value["status"] == "validated":
        required = (
            "collection_run_id", "collection_head_sha", "collection_created_at_utc",
            "collection_updated_at_utc", "artifact_id", "artifact_name", "age_hours",
        )
        if any(value.get(key) is None for key in required):
            raise OpenFootyContractError(
                f"{field} validated status requires complete run and artifact identity."
            )
        if value.get("reason") is not None:
            raise OpenFootyContractError(
                f"{field}.reason must be null when snapshot status is validated."
            )
    elif not value.get("reason"):
        raise OpenFootyContractError(
            f"{field}.reason is required when snapshot status is not validated."
        )
    return str(value["status"])


def _team_profile(profile: Any, side: str, expected_team_id: str) -> None:
    field = f"team_profiles.{side}"
    if not isinstance(profile, Mapping):
        raise OpenFootyContractError(f"{field} must be an object for DATA_AVAILABLE.")
    for key in ("team_id", "team_name", "recent_matches", "availability", "source_provenance"):
        if key not in profile:
            raise OpenFootyContractError(f"{field}.{key} is required.")
    if str(profile["team_id"]) != str(expected_team_id):
        raise OpenFootyContractError(f"{field}.team_id does not match the selected fixture.")
    if not isinstance(profile["team_name"], str) or not profile["team_name"].strip():
        raise OpenFootyContractError(f"{field}.team_name must be non-empty.")
    if not isinstance(profile["recent_matches"], list):
        raise OpenFootyContractError(f"{field}.recent_matches must be an array.")
    _provenance(profile["source_provenance"], f"{field}.source_provenance")
    availability = profile["availability"]
    if not isinstance(availability, Mapping):
        raise OpenFootyContractError(f"{field}.availability must be an object.")
    if availability.get("status") not in {"verified", "partial", "unknown", "conflict", "invalid"}:
        raise OpenFootyContractError(f"{field}.availability.status is unsupported.")
    if not isinstance(availability.get("players"), list):
        raise OpenFootyContractError(f"{field}.availability.players must be an array.")
    _provenance(availability.get("source_provenance"), f"{field}.availability.source_provenance")
    for index, match in enumerate(profile["recent_matches"]):
        path = f"{field}.recent_matches[{index}]"
        if not isinstance(match, Mapping):
            raise OpenFootyContractError(f"{path} must be an object.")
        for key in ("fixture_id", "kickoff_at_utc", "venue", "opponent_id",
                    "opponent_name", "goals_for", "goals_against",
                    "opponent_strength", "statistics", "source_provenance"):
            if key not in match:
                raise OpenFootyContractError(f"{path}.{key} is required.")
        if not isinstance(match["fixture_id"], str) or not match["fixture_id"].strip():
            raise OpenFootyContractError(f"{path}.fixture_id must be non-empty.")
        for key in ("opponent_id", "opponent_name"):
            if match[key] is not None and not isinstance(match[key], str):
                raise OpenFootyContractError(f"{path}.{key} must be a string or null.")
        _utc_timestamp(match["kickoff_at_utc"], f"{path}.kickoff_at_utc")
        if match["venue"] not in {"home", "away", "neutral", "unknown"}:
            raise OpenFootyContractError(f"{path}.venue is unsupported.")
        _number(match["goals_for"], f"{path}.goals_for", minimum=0)
        _number(match["goals_against"], f"{path}.goals_against", minimum=0)
        _number(match["opponent_strength"], f"{path}.opponent_strength", minimum=0, maximum=100)
        if not isinstance(match["statistics"], Mapping):
            raise OpenFootyContractError(f"{path}.statistics must be an object.")
        for metric, value in match["statistics"].items():
            _number(value, f"{path}.statistics.{metric}", minimum=0)
        _provenance(match["source_provenance"], f"{path}.source_provenance")


def validate_openfooty_response(
    payload: Mapping[str, Any],
    *,
    expected_request_id: str,
) -> dict[str, Any]:
    """Validate a contract response and return a detached JSON-safe copy."""
    if not isinstance(payload, Mapping):
        raise OpenFootyContractError("Response must be a JSON object.")
    allowed = {
        "contract_version", "request_id", "generated_at_utc", "response_status",
        "fixture", "team_profiles", "diagnostics", "error",
    }
    required = {
        "contract_version", "request_id", "generated_at_utc", "response_status",
        "fixture", "team_profiles", "diagnostics",
    }
    missing = sorted(required - set(payload))
    extra = sorted(set(payload) - allowed)
    if missing:
        raise OpenFootyContractError("Response is missing required fields: " + ", ".join(missing))
    if extra:
        raise OpenFootyContractError("Response contains unsupported fields: " + ", ".join(extra))
    if payload.get("contract_version") != CONTRACT_VERSION:
        raise OpenFootyContractError("Unsupported OpenFooty contract version.")
    request_id = payload.get("request_id")
    if not isinstance(request_id, str) or not REQUEST_ID_PATTERN.fullmatch(request_id):
        raise OpenFootyContractError("request_id is invalid.")
    if request_id != expected_request_id:
        raise OpenFootyContractError("Response request_id does not match the originating request.")
    _utc_timestamp(payload.get("generated_at_utc"), "generated_at_utc")
    status = payload.get("response_status")
    if status not in RESPONSE_STATUSES:
        raise OpenFootyContractError("response_status is unsupported.")

    fixture = payload.get("fixture")
    profiles = payload.get("team_profiles")
    if not isinstance(profiles, Mapping) or set(profiles) != {"home", "away"}:
        raise OpenFootyContractError("team_profiles must contain exactly home and away.")
    if status == "DATA_AVAILABLE" and not isinstance(fixture, Mapping):
        raise OpenFootyContractError("DATA_AVAILABLE requires one identified fixture.")
    if fixture is not None:
        if not isinstance(fixture, Mapping):
            raise OpenFootyContractError("fixture must be an object or null.")
        fixture_fields = (
            "fixture_id", "competition_id", "season_id", "home_team_id",
            "away_team_id", "home_team", "away_team", "kickoff_at_utc",
            "status", "source_provenance",
        )
        for key in fixture_fields:
            if key not in fixture:
                raise OpenFootyContractError(f"fixture.{key} is required.")
        for key in ("fixture_id", "competition_id", "season_id", "home_team_id",
                    "away_team_id", "home_team", "away_team"):
            if not isinstance(fixture[key], str) or not fixture[key].strip():
                raise OpenFootyContractError(f"fixture.{key} must be non-empty.")
        if fixture["home_team_id"] == fixture["away_team_id"]:
            raise OpenFootyContractError("Fixture home and away team IDs must differ.")
        _utc_timestamp(fixture["kickoff_at_utc"], "fixture.kickoff_at_utc")
        if fixture["status"] not in {"scheduled", "postponed", "cancelled", "live", "completed", "unknown"}:
            raise OpenFootyContractError("fixture.status is unsupported.")
        _provenance(fixture["source_provenance"], "fixture.source_provenance")
        if status == "DATA_AVAILABLE":
            _team_profile(profiles.get("home"), "home", fixture["home_team_id"])
            _team_profile(profiles.get("away"), "away", fixture["away_team_id"])
    elif status == "DATA_AVAILABLE":
        raise OpenFootyContractError("DATA_AVAILABLE cannot have a null fixture.")

    diagnostics = payload.get("diagnostics")
    if not isinstance(diagnostics, Mapping):
        raise OpenFootyContractError("diagnostics must be an object.")
    for key in ("missing_fields", "invalid_observations", "conflicts", "warnings"):
        if not isinstance(diagnostics.get(key), list):
            raise OpenFootyContractError(f"diagnostics.{key} must be an array.")
    for key in ("missing_fields", "warnings"):
        if any(not isinstance(item, str) for item in diagnostics[key]):
            raise OpenFootyContractError(f"diagnostics.{key} entries must be strings.")
    for key in ("invalid_observations", "conflicts"):
        for index, item in enumerate(diagnostics[key]):
            if not isinstance(item, Mapping) or not isinstance(item.get("field"), str) or not isinstance(item.get("reason"), str):
                raise OpenFootyContractError(f"diagnostics.{key}[{index}] requires field and reason strings.")
    snapshot_status = _source_snapshot(
        diagnostics.get("source_snapshot"), "diagnostics.source_snapshot"
    )
    if snapshot_status != "validated" and status != "ERROR":
        raise OpenFootyContractError(
            "A non-validated source snapshot must produce an ERROR response."
        )

    if "error" in payload and payload["error"] is not None:
        error = payload["error"]
        if not isinstance(error, Mapping) or not isinstance(error.get("code"), str) or not isinstance(error.get("message"), str):
            raise OpenFootyContractError("error must contain string code and message.")
    try:
        import json
        return json.loads(json.dumps(dict(payload), ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError):
        raise OpenFootyContractError("Response must contain only finite JSON values.") from None


def validate_openfooty_catalogue(
    payload: Mapping[str, Any],
    *,
    expected_request_id: str,
) -> dict[str, Any]:
    """Validate the read-only current-season fixture catalogue response."""
    import json
    from datetime import date

    if not isinstance(payload, Mapping):
        raise OpenFootyContractError("Catalogue response must be a JSON object.")
    allowed = {
        "contract_version", "request_id", "generated_at_utc",
        "source_calendar_window", "response_status", "fixtures",
        "diagnostics", "error",
    }
    required = allowed - {"error"}
    if set(payload) - allowed:
        raise OpenFootyContractError("Catalogue response contains unsupported fields.")
    missing = required - set(payload)
    if missing:
        raise OpenFootyContractError(
            "Catalogue response is missing required fields: " + ", ".join(sorted(missing))
        )
    if payload.get("contract_version") != "openfooty-fixture-catalogue-v1":
        raise OpenFootyContractError("Unsupported OpenFooty catalogue contract version.")
    request_id = payload.get("request_id")
    if not isinstance(request_id, str) or not REQUEST_ID_PATTERN.fullmatch(request_id):
        raise OpenFootyContractError("Catalogue request_id is invalid.")
    if request_id != expected_request_id:
        raise OpenFootyContractError("Catalogue request_id does not match the originating request.")
    _utc_timestamp(payload.get("generated_at_utc"), "generated_at_utc")
    status = payload.get("response_status")
    if status not in {"CATALOGUE_AVAILABLE", "NO_FIXTURES_FOUND", "ERROR"}:
        raise OpenFootyContractError("Catalogue response_status is unsupported.")

    window = payload.get("source_calendar_window")
    if not isinstance(window, Mapping) or set(window) != {"start_date", "end_date", "window_days"}:
        raise OpenFootyContractError("source_calendar_window is malformed.")
    try:
        start = date.fromisoformat(window["start_date"])
        end = date.fromisoformat(window["end_date"])
    except (TypeError, ValueError, KeyError):
        raise OpenFootyContractError("Catalogue source-calendar dates must be ISO dates.") from None
    days = window.get("window_days")
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 14 or end < start:
        raise OpenFootyContractError("Catalogue source-calendar window is invalid.")

    fixtures = payload.get("fixtures")
    if not isinstance(fixtures, list):
        raise OpenFootyContractError("Catalogue fixtures must be an array.")
    fixture_fields = {
        "fixture_id", "competition_id", "season_id", "home_team_id", "away_team_id",
        "home_team", "away_team", "source_calendar_date", "source_clock_time",
        "source_timezone", "kickoff_at_utc", "source_status_value", "lifecycle_status",
        "prediction_ready", "missing_fields", "source_provenance",
    }
    for index, fixture in enumerate(fixtures):
        path = f"fixtures[{index}]"
        if not isinstance(fixture, Mapping) or set(fixture) != fixture_fields:
            raise OpenFootyContractError(f"{path} has an invalid field set.")
        for key in (
            "fixture_id", "competition_id", "season_id", "home_team_id",
            "away_team_id", "home_team", "away_team",
        ):
            if not isinstance(fixture.get(key), str) or not fixture[key].strip():
                raise OpenFootyContractError(f"{path}.{key} must be non-empty.")
        try:
            fixture_date = date.fromisoformat(fixture["source_calendar_date"])
        except (TypeError, ValueError):
            raise OpenFootyContractError(f"{path}.source_calendar_date must be an ISO date.") from None
        if not start <= fixture_date <= end:
            raise OpenFootyContractError(f"{path} lies outside the declared source-calendar window.")
        for key in ("source_clock_time", "source_timezone", "source_status_value"):
            if fixture[key] is not None and not isinstance(fixture[key], str):
                raise OpenFootyContractError(f"{path}.{key} must be a string or null.")
        if fixture["kickoff_at_utc"] is not None:
            _utc_timestamp(fixture["kickoff_at_utc"], f"{path}.kickoff_at_utc")
        if fixture["lifecycle_status"] != "unknown" or fixture["prediction_ready"] is not False:
            raise OpenFootyContractError(
                f"{path} must remain lifecycle unknown and prediction_ready false."
            )
        if not isinstance(fixture["missing_fields"], list) or any(
            not isinstance(value, str) for value in fixture["missing_fields"]
        ):
            raise OpenFootyContractError(f"{path}.missing_fields must be a string array.")
        _provenance(fixture["source_provenance"], f"{path}.source_provenance")

    diagnostics = payload.get("diagnostics")
    if not isinstance(diagnostics, Mapping):
        raise OpenFootyContractError("Catalogue diagnostics must be an object.")
    if (
        isinstance(diagnostics.get("matched_count"), bool)
        or not isinstance(diagnostics.get("matched_count"), int)
        or isinstance(diagnostics.get("returned_count"), bool)
        or not isinstance(diagnostics.get("returned_count"), int)
        or not isinstance(diagnostics.get("truncated"), bool)
        or not isinstance(diagnostics.get("warnings"), list)
        or any(not isinstance(item, str) for item in diagnostics["warnings"])
    ):
        raise OpenFootyContractError("Catalogue diagnostics fields are invalid.")
    if diagnostics["returned_count"] != len(fixtures) or diagnostics["matched_count"] < len(fixtures):
        raise OpenFootyContractError("Catalogue diagnostics counts do not match returned fixtures.")
    snapshot_status = _source_snapshot(
        diagnostics.get("source_snapshot"), "diagnostics.source_snapshot"
    )
    if snapshot_status != "validated" and status != "ERROR":
        raise OpenFootyContractError(
            "A non-validated source snapshot must produce an ERROR catalogue response."
        )
    if status == "NO_FIXTURES_FOUND" and fixtures:
        raise OpenFootyContractError("NO_FIXTURES_FOUND cannot contain fixture rows.")
    if status == "CATALOGUE_AVAILABLE" and not fixtures:
        raise OpenFootyContractError("CATALOGUE_AVAILABLE requires at least one fixture.")
    if status == "ERROR":
        error = payload.get("error")
        if not isinstance(error, Mapping) or not isinstance(error.get("code"), str) or not isinstance(error.get("message"), str):
            raise OpenFootyContractError("ERROR catalogue response requires an error code and message.")
    try:
        return json.loads(json.dumps(dict(payload), ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError):
        raise OpenFootyContractError("Catalogue response must contain only finite JSON values.") from None
