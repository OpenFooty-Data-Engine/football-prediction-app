"""Strict validation for OpenFooty fixture selection catalogue v2."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator, FormatChecker

SCHEMA_PATH = Path(__file__).resolve().parent / "contracts" / "fixture-selection-catalogue.v2.schema.json"
CONTRACT_VERSION = "openfooty-fixture-selection-catalogue-v2"


class OpenFootyV2CatalogueError(ValueError):
    """A v2 fixture selection catalogue fails schema or semantic validation."""


def _validate_unique_fixture_identities(fixtures: list[Mapping[str, Any]]) -> None:
    """Reject duplicate canonical and source identities without name-based matching."""
    canonical_fixture_ids: set[str] = set()
    canonical_identity_keys: set[tuple[str, str, str, str, str]] = set()
    source_identity_keys: set[tuple[str, str]] = set()

    for index, row in enumerate(fixtures):
        context = f"fixtures[{index}]"
        identity = row["canonical_identity"]
        fixture_id = identity["fixture_id"]
        if fixture_id:
            if fixture_id in canonical_fixture_ids:
                raise OpenFootyV2CatalogueError(
                    f"{context} duplicates a canonical fixture ID already present in the catalogue."
                )
            canonical_fixture_ids.add(fixture_id)

        home_id = identity["home_team_id"]
        away_id = identity["away_team_id"]
        kickoff_at_utc = row["kickoff"]["kickoff_at_utc"]
        if fixture_id and home_id and away_id and kickoff_at_utc:
            key = (
                row["competition_id"], row["season_id"],
                home_id, away_id, kickoff_at_utc,
            )
            if key in canonical_identity_keys:
                raise OpenFootyV2CatalogueError(
                    f"{context} duplicates a canonical competition/season/team/kickoff identity."
                )
            canonical_identity_keys.add(key)

        source = row["source_identity"]
        source_key = (source["source_id"], source["source_fixture_id"])
        if source_key in source_identity_keys:
            raise OpenFootyV2CatalogueError(
                f"{context} duplicates a provider-scoped source fixture identity."
            )
        source_identity_keys.add(source_key)


def validate_openfooty_fixture_selection_catalogue_v2(
    payload: Mapping[str, Any], *, expected_request_id: str
) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise OpenFootyV2CatalogueError("Catalogue response must be a JSON object.")
    if not isinstance(expected_request_id, str) or not expected_request_id:
        raise OpenFootyV2CatalogueError("Expected catalogue request ID is required.")
    try:
        detached = json.loads(json.dumps(dict(payload), ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as error:
        raise OpenFootyV2CatalogueError("Catalogue response must contain JSON-safe values.") from error
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(detached),
        key=lambda error: (list(map(str, error.absolute_path)), error.message),
    )
    if errors:
        error = errors[0]
        path = ".".join(str(part) for part in error.absolute_path) or "<root>"
        raise OpenFootyV2CatalogueError(
            f"Schema validation failed at {path}: {error.message}"
        )
    if detached["contract_version"] != CONTRACT_VERSION:
        raise OpenFootyV2CatalogueError("Unsupported fixture selection catalogue version.")
    if detached["request_id"] != expected_request_id:
        raise OpenFootyV2CatalogueError(
            "Catalogue request_id does not match the originating request."
        )

    fixtures = detached["fixtures"]
    _validate_unique_fixture_identities(fixtures)
    diagnostics = detached["diagnostics"]
    ready_rows = [row for row in fixtures if row["selection_ready"] is True]
    if diagnostics["returned_count"] != len(fixtures):
        raise OpenFootyV2CatalogueError("returned_count does not match the fixture array length.")
    if diagnostics["selection_ready_count"] != len(ready_rows):
        raise OpenFootyV2CatalogueError("selection_ready_count does not match the fixture readiness flags.")
    if diagnostics["blocked_count"] != len(fixtures) - len(ready_rows):
        raise OpenFootyV2CatalogueError("blocked_count does not match the blocked fixture count.")
    if diagnostics["matched_count"] < diagnostics["returned_count"]:
        raise OpenFootyV2CatalogueError("matched_count cannot be less than returned_count.")

    status = detached["response_status"]
    if status == "CATALOGUE_AVAILABLE" and not ready_rows:
        raise OpenFootyV2CatalogueError("CATALOGUE_AVAILABLE requires at least one selection-ready fixture.")
    if status == "NO_SELECTION_READY_FIXTURES" and (not fixtures or ready_rows):
        raise OpenFootyV2CatalogueError("NO_SELECTION_READY_FIXTURES requires candidates and zero ready rows.")
    if status == "NO_FIXTURES_FOUND" and fixtures:
        raise OpenFootyV2CatalogueError("NO_FIXTURES_FOUND cannot contain fixture rows.")
    if status == "ERROR" and (fixtures or not detached.get("error")):
        raise OpenFootyV2CatalogueError("ERROR must contain no fixtures and include a structured error.")

    for index, row in enumerate(fixtures):
        context = f"fixtures[{index}]"
        blockers = row["blockers"]
        if row["selection_ready"] is True:
            identity = row["canonical_identity"]
            lifecycle = row["lifecycle"]
            kickoff = row["kickoff"]
            provenance = row["provenance"]
            freshness = row["freshness"]
            schedule_evidence = row["schedule_evidence"]
            valid = (
                identity["status"] == "evidence_reviewed"
                and bool(identity["fixture_id"])
                and bool(identity["home_team_id"])
                and bool(identity["away_team_id"])
                and identity["home_team_id"] != identity["away_team_id"]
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
                and not blockers
            )
            if not valid:
                raise OpenFootyV2CatalogueError(
                    f"{context} selection_ready contradicts its identity, schedule, kickoff, provenance, freshness or blockers."
                )
        elif not blockers:
            raise OpenFootyV2CatalogueError(
                f"{context} is not selection-ready but has no blocker explanation."
            )
    return detached
