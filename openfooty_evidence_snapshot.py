"""Deterministic, read-only feature evidence snapshot for OpenFooty fixtures.

The snapshot adapts validated v1/v2 evidence to the existing model-profile and
feature-snapshot shapes. It never supplies component scores or enables prediction.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from engine import build_prediction_component_readiness, build_prediction_feature_snapshot
from openfooty_feature_adapter import (
    MODEL_SCORE_FIELDS,
    adapt_openfooty_response_to_model_profiles,
)
from openfooty_official_standings_comparison import validate_official_standings_comparison
from openfooty_standings_evidence import validate_openfooty_standings_evidence
from openfooty_strength_of_schedule import adapt_openfooty_strength_of_schedule_feature
from openfooty_table_ranking import validate_openfooty_table_ranking
from openfooty_cross_source_fixture_identity import (
    assess_approved_cross_source_sos_binding,
)
from openfooty_feature_bundle import (
    OpenFootyFeatureBundleError,
    feature_contract_payloads,
    validate_openfooty_feature_bundle,
)


class OpenFootyEvidenceSnapshotError(ValueError):
    """An OpenFooty evidence snapshot cannot be built safely."""


OPTIONAL_CONTRACTS = {
    "strength_of_schedule",
    "standings_reconstruction",
    "official_standings_comparison",
    "table_ranking",
}


def _utc(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OpenFootyEvidenceSnapshotError("captured_at_utc must be an ISO-8601 UTC timestamp.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise OpenFootyEvidenceSnapshotError("captured_at_utc is invalid.") from None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise OpenFootyEvidenceSnapshotError("captured_at_utc must use UTC.")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _optional_contracts(
    artifacts: Mapping[str, Any] | None,
    fixture: Mapping[str, Any] | None,
    *,
    cross_source_identity_registry: Mapping[str, Any] | None = None,
    selected_fixture_source_record: Mapping[str, Any] | None = None,
    assessment_time_utc: str,
) -> tuple[dict[str, Any], list[str]]:
    supplied = artifacts or {}
    if not isinstance(supplied, Mapping):
        raise OpenFootyEvidenceSnapshotError("feature_contracts must be an object.")
    unknown = set(supplied) - OPTIONAL_CONTRACTS
    if unknown:
        raise OpenFootyEvidenceSnapshotError(
            "Unsupported optional feature contracts: " + ", ".join(sorted(unknown))
        )
    output: dict[str, Any] = {}
    blockers: list[str] = []
    validators = {
        "standings_reconstruction": validate_openfooty_standings_evidence,
        "official_standings_comparison": validate_official_standings_comparison,
        "table_ranking": validate_openfooty_table_ranking,
    }
    for name in sorted(OPTIONAL_CONTRACTS):
        payload = supplied.get(name)
        if payload is None:
            output[name] = {"status": "NOT_SUPPLIED", "payload": None, "validation": None}
            blockers.append(f"{name}_contract_not_supplied")
            continue
        try:
            cross_source_binding = None
            if name == "strength_of_schedule":
                if not isinstance(fixture, Mapping):
                    raise OpenFootyEvidenceSnapshotError(
                        "Strength-of-schedule evidence requires a validated fixture."
                    )
                if cross_source_identity_registry is not None:
                    if not isinstance(selected_fixture_source_record, Mapping):
                        raise OpenFootyEvidenceSnapshotError(
                            "Cross-source SoS validation requires the original selected fixture record."
                        )
                    cross_source_binding = assess_approved_cross_source_sos_binding(
                        registry=cross_source_identity_registry,
                        sos_feature=payload,
                        selected_fixture=selected_fixture_source_record,
                        assessment_time_utc=assessment_time_utc,
                    )
                    target = payload.get("target_fixture", {})
                    home = payload.get("home_team", {})
                    away = payload.get("away_team", {})
                    validation = adapt_openfooty_strength_of_schedule_feature(
                        payload,
                        expected_fixture_id=str(target.get("fixture_id") or ""),
                        expected_competition_id=str(target.get("competition_id") or ""),
                        expected_season_id=str(target.get("season_id") or ""),
                        expected_kickoff_utc=str(target.get("kickoff_utc") or ""),
                        expected_home_team_id=str(home.get("team_id") or ""),
                        expected_away_team_id=str(away.get("team_id") or ""),
                    )
                    validation["cross_source_identity"] = cross_source_binding
                else:
                    validation = adapt_openfooty_strength_of_schedule_feature(
                        payload,
                        expected_fixture_id=str(fixture.get("fixture_id") or ""),
                        expected_competition_id=str(fixture.get("competition_id") or ""),
                        expected_season_id=str(fixture.get("season_id") or ""),
                        expected_kickoff_utc=str(fixture.get("starting_at") or ""),
                        expected_home_team_id=str(fixture.get("home_team_id") or ""),
                        expected_away_team_id=str(fixture.get("away_team_id") or ""),
                    )
            else:
                validation = validators[name](payload)
            output[name] = {
                "status": "VALIDATED_CONTEXT_ONLY",
                "payload": dict(payload),
                "validation": validation,
            }
            if cross_source_binding is not None:
                output[name]["cross_source_identity"] = cross_source_binding
                output[name]["feature_eligible"] = False
                freshness_status = cross_source_binding["freshness"]["status"]
                if freshness_status != "fresh":
                    blockers.append(
                        f"strength_of_schedule_source_freshness_{freshness_status}"
                    )
        except (TypeError, ValueError, KeyError) as error:
            output[name] = {
                "status": "INVALID",
                "payload": dict(payload) if isinstance(payload, Mapping) else payload,
                "validation": None,
                "error": f"{type(error).__name__}: {error}",
            }
            blockers.append(f"{name}_contract_invalid")
    return output, blockers


def build_openfooty_evidence_snapshot(
    payload: Mapping[str, Any],
    *,
    expected_request_id: str,
    selected_fixture_id: str,
    captured_at_utc: str,
    feature_contracts: Mapping[str, Any] | None = None,
    feature_bundle: Mapping[str, Any] | None = None,
    cross_source_identity_registry: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a deterministic evidence snapshot without producing a prediction."""
    if not isinstance(payload, Mapping):
        raise OpenFootyEvidenceSnapshotError("OpenFooty response must be an object.")
    if not isinstance(selected_fixture_id, str) or not selected_fixture_id.strip():
        raise OpenFootyEvidenceSnapshotError("selected_fixture_id is required.")
    captured = _utc(captured_at_utc)
    adapted = adapt_openfooty_response_to_model_profiles(
        payload, expected_request_id=expected_request_id
    )
    fixture = adapted.get("fixture_context")
    response_available = adapted.get("response_status") == "DATA_AVAILABLE"
    if response_available:
        if not isinstance(fixture, Mapping):
            raise OpenFootyEvidenceSnapshotError("Available response has no fixture context.")
        if fixture.get("fixture_id") != selected_fixture_id:
            raise OpenFootyEvidenceSnapshotError(
                "OpenFooty response fixture does not match the selected fixture."
            )
        profiles = adapted.get("profiles")
        if not isinstance(profiles, Mapping) or not all(
            isinstance(profiles.get(side), Mapping) for side in ("home", "away")
        ):
            raise OpenFootyEvidenceSnapshotError(
                "Available response must contain both validated team profiles."
            )
        home = dict(profiles["home"])
        away = dict(profiles["away"])
        readiness = build_prediction_component_readiness(home, away)
        feature_snapshot = build_prediction_feature_snapshot(
            home,
            away,
            {},
            captured_at=captured,
            fixture_context=dict(fixture),
        )
    else:
        profiles = {"home": None, "away": None}
        readiness = {
            "status": "blocked",
            "eligible": False,
            "blockers": [f"engine_response:{adapted.get('response_status')}"],
            "weights_redistributed": False,
            "missing_data_imputed": False,
        }
        feature_snapshot = None

    expected_bundle_identity = None
    if response_available and isinstance(fixture, Mapping):
        expected_bundle_identity = {
            "fixture_id": fixture.get("fixture_id"),
            "competition_id": fixture.get("competition_id"),
            "season_id": fixture.get("season_id"),
            "home_team_id": fixture.get("home_team_id"),
            "away_team_id": fixture.get("away_team_id"),
            "kickoff_at_utc": fixture.get("starting_at"),
            "source_id": (fixture.get("source_identity") or {}).get("source_id"),
            "source_fixture_id": (fixture.get("source_identity") or {}).get("source_fixture_id"),
        }
    validated_feature_bundle = None
    bundle_blockers: list[str] = []
    if feature_bundle is None:
        bundle_blockers.append("feature_bundle_not_supplied")
    else:
        try:
            validated_feature_bundle = validate_openfooty_feature_bundle(
                feature_bundle,
                expected_request_id=expected_request_id,
                expected_fixture_identity=expected_bundle_identity,
            )
        except OpenFootyFeatureBundleError:
            bundle_blockers.append("feature_bundle_invalid_or_mismatched")
    if validated_feature_bundle is not None:
        bundled_cross_source_registry = validated_feature_bundle.get(
            "cross_source_fixture_identity_registry"
        )
        if cross_source_identity_registry is None:
            cross_source_identity_registry = bundled_cross_source_registry
        elif (
            bundled_cross_source_registry is not None
            and dict(cross_source_identity_registry) != dict(bundled_cross_source_registry)
        ):
            raise OpenFootyEvidenceSnapshotError(
                "External cross-source identity registry does not match the validated bundle registry."
            )
    if validated_feature_bundle is not None:
        bundled_contracts = feature_contract_payloads(validated_feature_bundle)
        if feature_contracts is not None and dict(feature_contracts) != bundled_contracts:
            raise OpenFootyEvidenceSnapshotError(
                "External feature contracts do not match the validated bundle payloads."
            )
        feature_contracts = bundled_contracts
    optional_contracts, optional_blockers = _optional_contracts(
        feature_contracts,
        fixture if response_available else None,
        cross_source_identity_registry=cross_source_identity_registry,
        selected_fixture_source_record=(payload.get("fixture") if response_available else None),
        assessment_time_utc=captured,
    )
    if validated_feature_bundle is not None:
        for name, entry in validated_feature_bundle["contracts"].items():
            bundle_status = entry["status"]
            optional_contracts[name]["bundle_status"] = bundle_status
            optional_contracts[name]["bundle_binding_status"] = entry["binding_status"]
            optional_contracts[name]["bundle_validation_errors"] = entry["validation_errors"]
            optional_contracts[name]["feature_eligible"] = (
                entry["feature_eligible"] is True
                and optional_contracts[name]["status"] == "VALIDATED_CONTEXT_ONLY"
                and optional_contracts[name].get("feature_eligible", True) is not False
            )
            if bundle_status != "VALIDATED":
                optional_contracts[name]["status"] = bundle_status
                optional_blockers.append(
                    f"{name}_bundle_{bundle_status.lower()}"
                )
            elif entry["feature_eligible"] is not True:
                optional_blockers.append(
                    f"{name}_bundle_not_feature_eligible"
                )
    score_fields = {
        side: {field: None for field in MODEL_SCORE_FIELDS}
        for side in ("home", "away")
    }
    statistics_coverage: dict[str, Any] = {}
    availability_evidence: dict[str, Any] = {}
    for side in ("home", "away"):
        profile = profiles.get(side)
        matches = profile.get("matches", []) if isinstance(profile, Mapping) else []
        statistics_coverage[side] = {
            "history_match_count": len(matches),
            "non_empty_statistics_count": sum(
                isinstance(match.get("statistics"), Mapping) and bool(match.get("statistics"))
                for match in matches if isinstance(match, Mapping)
            ),
            "empty_statistics_count": sum(
                isinstance(match.get("statistics"), Mapping) and not match.get("statistics")
                for match in matches if isinstance(match, Mapping)
            ),
            "missing_or_invalid_statistics_count": sum(
                not isinstance(match.get("statistics"), Mapping)
                for match in matches if isinstance(match, Mapping)
            ),
            "statistics_values_preserved": True,
        }
        availability = (
            profile.get("availability_evidence")
            if isinstance(profile, Mapping) else None
        )
        if not isinstance(availability, Mapping):
            availability_evidence[side] = {"status": "NOT_SUPPLIED", "player_count": None}
        else:
            players = availability.get("players")
            availability_evidence[side] = {
                "status": availability.get("status"),
                "player_count": len(players) if isinstance(players, list) else None,
                "source_provenance_count": len(availability.get("source_provenance", []))
                if isinstance(availability.get("source_provenance"), list) else 0,
            }
    source_evidence = {
        "diagnostics": adapted.get("diagnostics"),
        "fixture_readiness": adapted.get("fixture_readiness"),
        "model_readiness": adapted.get("model_readiness"),
        "home_away_evidence": adapted.get("home_away_evidence"),
        "embedded_history_statistics": {
            "status": "SCHEMA_VALIDATED_WITH_RESPONSE" if response_available else "NOT_AVAILABLE",
            "coverage": statistics_coverage,
        },
        "embedded_player_availability": availability_evidence,
        "optional_contracts": optional_contracts,
        "feature_bundle": (
            dict(validated_feature_bundle)
            if validated_feature_bundle is not None
            else {"status": "INVALID_OR_MISSING"}
        ),
    }
    snapshot = {
        "schema_version": "openfooty-model-evidence-snapshot-v1",
        "adapter_version": adapted["adapter_version"],
        "contract_version": adapted["contract_version"],
        "request_id": adapted["request_id"],
        "captured_at_utc": captured,
        "selected_fixture_id": selected_fixture_id,
        "response_status": adapted["response_status"],
        "status": "EVIDENCE_SNAPSHOT_CREATED" if response_available else "BLOCKED_RESPONSE",
        "fixture_context": dict(fixture) if isinstance(fixture, Mapping) else None,
        "model_profiles": profiles,
        "prediction_feature_snapshot": feature_snapshot,
        "component_readiness": readiness,
        "component_scores": score_fields,
        "source_evidence": source_evidence,
        "blockers": sorted(set(optional_blockers + bundle_blockers)),
        "prediction_action_ready": False,
        "prediction_execution_enabled": False,
        "prediction_executed": False,
        "ledger_write_performed": False,
        "missing_data_imputed": False,
        "weights_redistributed": False,
    }
    canonical = json.dumps(
        snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    snapshot["snapshot_sha256"] = hashlib.sha256(canonical).hexdigest()
    return snapshot
