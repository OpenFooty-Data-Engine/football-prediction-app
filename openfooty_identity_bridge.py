"""Evidence-reviewed mapping from OpenFooty team UUIDs to app team IDs.

This module never derives mappings from names or source-native IDs. It reads a
versioned, reviewed mapping registry and fails closed when entries are absent.
"""
from __future__ import annotations

from typing import Any, Mapping
from uuid import UUID

from openfooty_v2_contract import (
    OpenFootyV2ContractError,
    validate_openfooty_v2_response,
)
from utc_time import StrictUtcError, strict_utc

BRIDGE_VERSION = "openfooty-app-team-identity-bridge-v1"
PROJECT_OWNER_REVIEWER_ID = "github:jacksonader003-ship-it"
APP_TEAM_NAMESPACE = "football_teams.team_id"
ENGINE_TEAM_NAMESPACE = "openfooty-canonical-uuid-v1"


class OpenFootyIdentityBridgeError(ValueError):
    """The app identity bridge registry is invalid or internally inconsistent."""


def _required_text(value: Any, context: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OpenFootyIdentityBridgeError(f"{context}.{field} must be a non-empty string")
    return value.strip()


def _utc(value: Any, context: str, field: str) -> str:
    text = _required_text(value, context, field)
    try:
        strict_utc(text, field=f"{context}.{field}")
    except StrictUtcError as error:
        if error.reason == StrictUtcError.NOT_EXPLICIT:
            raise OpenFootyIdentityBridgeError(
                f"{context}.{field} must be UTC and end in Z"
            ) from error
        raise OpenFootyIdentityBridgeError(
            f"{context}.{field} must be ISO-8601 UTC"
        ) from error
    return text


def _uuid(value: Any, context: str, field: str) -> str:
    text = _required_text(value, context, field)
    try:
        canonical = str(UUID(text))
    except (ValueError, AttributeError) as error:
        raise OpenFootyIdentityBridgeError(f"{context}.{field} must be a canonical UUID") from error
    if canonical != text:
        raise OpenFootyIdentityBridgeError(f"{context}.{field} must use lowercase canonical UUID form")
    return text


def validate_openfooty_identity_bridge(registry: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the mapping registry without approving or changing any mapping."""
    if not isinstance(registry, Mapping):
        raise OpenFootyIdentityBridgeError("bridge registry must be an object")
    if registry.get("registry_version") != BRIDGE_VERSION:
        raise OpenFootyIdentityBridgeError("unsupported app identity bridge registry version")
    _utc(registry.get("generated_at_utc"), "registry", "generated_at_utc")
    _required_text(registry.get("engine_team_identity_registry_version"), "registry", "engine_team_identity_registry_version")
    if registry.get("app_team_identity_namespace") != APP_TEAM_NAMESPACE:
        raise OpenFootyIdentityBridgeError("app_team_identity_namespace must identify football_teams.team_id")
    mappings = registry.get("mappings")
    if not isinstance(mappings, list):
        raise OpenFootyIdentityBridgeError("mappings must be an array")

    canonical_keys: set[tuple[str, str, str]] = set()
    app_keys: set[tuple[str, str, str]] = set()
    for index, row in enumerate(mappings):
        context = f"mappings[{index}]"
        if not isinstance(row, Mapping):
            raise OpenFootyIdentityBridgeError(f"{context} must be an object")
        canonical_id = _uuid(row.get("engine_canonical_team_id"), context, "engine_canonical_team_id")
        app_id = _required_text(row.get("app_team_id"), context, "app_team_id")
        competition_id = _required_text(row.get("competition_id"), context, "competition_id")
        season_id = _required_text(row.get("season_id"), context, "season_id")
        status = _required_text(row.get("mapping_status"), context, "mapping_status")
        if status not in {"candidate", "approved", "disputed", "retired"}:
            raise OpenFootyIdentityBridgeError(f"{context}.mapping_status is unsupported")
        refs = row.get("evidence_refs")
        if not isinstance(refs, list) or not refs or any(not isinstance(ref, str) or not ref.strip() for ref in refs):
            raise OpenFootyIdentityBridgeError(f"{context}.evidence_refs requires non-empty evidence")
        if len(refs) != len(set(refs)):
            raise OpenFootyIdentityBridgeError(f"{context}.evidence_refs must not contain duplicates")
        _utc(row.get("created_at_utc"), context, "created_at_utc")
        _required_text(row.get("created_by"), context, "created_by")
        reviewer_ids = row.get("reviewer_ids")
        reviewed_at = row.get("reviewed_at_utc")
        if status == "candidate":
            if reviewer_ids is not None or reviewed_at is not None:
                raise OpenFootyIdentityBridgeError(
                    f"{context} candidate mappings cannot carry approval review metadata"
                )
        else:
            if (
                not isinstance(reviewer_ids, list)
                or len(reviewer_ids) != 1
                or reviewer_ids[0] != PROJECT_OWNER_REVIEWER_ID
            ):
                raise OpenFootyIdentityBridgeError(
                    f"{context} approved/disputed/retired mappings require the authenticated project owner"
                )
            _utc(reviewed_at, context, "reviewed_at_utc")
        canonical_key = (canonical_id, competition_id, season_id)
        app_key = (app_id, competition_id, season_id)
        if canonical_key in canonical_keys:
            raise OpenFootyIdentityBridgeError("duplicate engine canonical team mapping in competition/season scope")
        if app_key in app_keys:
            raise OpenFootyIdentityBridgeError("duplicate app team target in competition/season scope")
        canonical_keys.add(canonical_key)
        app_keys.add(app_key)

    return {
        "valid": True,
        "registry_version": BRIDGE_VERSION,
        "mapping_count": len(mappings),
        "approved_mapping_count": sum(row.get("mapping_status") == "approved" for row in mappings),
        "writes_performed": 0,
    }


def assess_openfooty_app_identity_bridge(
    payload: Mapping[str, Any],
    *,
    expected_request_id: str,
    registry: Mapping[str, Any],
) -> dict[str, Any]:
    """Resolve both fixture sides only through exact approved scoped mappings."""
    response = validate_openfooty_v2_response(
        payload, expected_request_id=expected_request_id
    )
    validate_openfooty_identity_bridge(registry)
    fixture = response.get("fixture")
    selection = response.get("fixture_readiness", {})
    blockers: list[str] = []
    conflicts: list[str] = []
    canonical_ids: dict[str, str | None] = {"home": None, "away": None}
    app_ids: dict[str, str | None] = {"home": None, "away": None}
    fixture_id = None
    competition_id = None
    season_id = None

    if response["identity_namespace"]["canonical_id_namespace"] != ENGINE_TEAM_NAMESPACE:
        conflicts.append("engine_canonical_id_namespace_mismatch")
    if response["identity_namespace"]["team_identity_registry_version"] != registry.get(
        "engine_team_identity_registry_version"
    ):
        conflicts.append("engine_team_identity_registry_version_mismatch")
    if not isinstance(fixture, Mapping):
        blockers.append("openfooty_fixture_missing")
    else:
        identity = fixture.get("canonical_identity", {})
        fixture_id = identity.get("fixture_id")
        competition_id = fixture.get("competition_id")
        season_id = fixture.get("season_id")
        canonical_ids = {
            "home": identity.get("home_team_id"),
            "away": identity.get("away_team_id"),
        }
        if identity.get("status") != "evidence_reviewed" or not fixture_id:
            blockers.append("openfooty_fixture_identity_not_reviewed")
        if not all(canonical_ids.values()):
            blockers.append("openfooty_canonical_team_identity_missing")
        if canonical_ids["home"] == canonical_ids["away"]:
            conflicts.append("openfooty_home_away_canonical_team_ids_not_distinct")
        if selection.get("selection_ready") is not True:
            blockers.append("openfooty_fixture_selection_not_ready")

    if not blockers and not conflicts:
        for side in ("home", "away"):
            matches = [
                row for row in registry["mappings"]
                if row.get("engine_canonical_team_id") == canonical_ids[side]
                and row.get("competition_id") == competition_id
                and row.get("season_id") == season_id
                and row.get("mapping_status") == "approved"
            ]
            if len(matches) != 1:
                blockers.append(
                    f"{side}_app_team_mapping_missing"
                    if not matches else f"{side}_app_team_mapping_ambiguous"
                )
            else:
                app_ids[side] = matches[0]["app_team_id"]
        if not blockers and app_ids["home"] == app_ids["away"]:
            conflicts.append("home_and_away_resolve_to_same_app_team")

    resolved = not blockers and not conflicts
    return {
        "bridge_version": BRIDGE_VERSION,
        "status": "resolved" if resolved else ("conflicted" if conflicts else "blocked"),
        "fixture_id": fixture_id,
        "competition_id": competition_id,
        "season_id": season_id,
        "engine_canonical_team_ids": canonical_ids,
        "app_team_ids": app_ids if resolved else {"home": None, "away": None},
        "blockers": sorted(set(blockers)),
        "conflicts": sorted(set(conflicts)),
        "mapping_registry_version": registry["registry_version"],
        "engine_team_identity_registry_version": registry["engine_team_identity_registry_version"],
        "app_team_identity_namespace": APP_TEAM_NAMESPACE,
        "writes_performed": 0,
    }
