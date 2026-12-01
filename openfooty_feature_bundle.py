"""Validation for the companion OpenFooty prediction feature bundle."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from openfooty_cross_source_fixture_identity import (
    OpenFootyCrossSourceFixtureIdentityError,
    validate_cross_source_fixture_identity_registry,
)


class OpenFootyFeatureBundleError(ValueError):
    """Raised when a companion feature bundle is invalid or mismatched."""


IDENTITY_FIELDS = (
    "fixture_id", "competition_id", "season_id",
    "home_team_id", "away_team_id", "kickoff_at_utc",
    "source_id", "source_fixture_id",
)


def _canonical_hash(payload: Mapping[str, Any]) -> str:
    unsigned = {key: value for key, value in payload.items() if key != "bundle_sha256"}
    canonical = json.dumps(
        unsigned, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _payload_hash(payload: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def validate_openfooty_feature_bundle(
    payload: Mapping[str, Any],
    *,
    expected_request_id: str,
    expected_fixture_identity: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise OpenFootyFeatureBundleError("Feature bundle must be a JSON object.")
    schema_path = (
        Path(__file__).resolve().parent
        / "contracts"
        / "prediction-feature-bundle.v1.schema.json"
    )
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        Draft202012Validator(
            schema, format_checker=FormatChecker()
        ).validate(dict(payload))
    except Exception as error:
        raise OpenFootyFeatureBundleError(
            f"Feature bundle schema validation failed: {type(error).__name__}: {error}"
        ) from error

    if payload.get("request_correlation_id") != expected_request_id:
        raise OpenFootyFeatureBundleError("Feature bundle request ID does not match the v2 response.")
    if payload.get("bundle_sha256") != _canonical_hash(payload):
        raise OpenFootyFeatureBundleError("Feature bundle SHA-256 does not match its contents.")

    contracts = payload.get("contracts")
    if not isinstance(contracts, Mapping):
        raise OpenFootyFeatureBundleError("Feature bundle contracts must be an object.")
    for name, entry in contracts.items():
        if not isinstance(entry, Mapping):
            raise OpenFootyFeatureBundleError(f"Feature bundle entry {name} must be an object.")
        status = entry.get("status")
        feature_eligible = entry.get("feature_eligible") is True
        contract_payload = entry.get("payload")
        contract_binding = entry.get("binding")
        payload_digest = entry.get("payload_sha256")
        binding_status = entry.get("binding_status")
        if contract_payload is None:
            if payload_digest is not None:
                raise OpenFootyFeatureBundleError(
                    f"Feature bundle entry {name} has a hash without a payload."
                )
        elif not isinstance(contract_payload, Mapping) or payload_digest != _payload_hash(contract_payload):
            raise OpenFootyFeatureBundleError(
                f"Feature bundle entry {name} payload SHA-256 does not match its contents."
            )
        if status == "NOT_SUPPLIED":
            if (
                contract_payload is not None or contract_binding is not None
                or payload_digest is not None or entry.get("contract_version") is not None
                or feature_eligible or binding_status != "NOT_CHECKED"
            ):
                raise OpenFootyFeatureBundleError(
                    f"Feature bundle entry {name} has inconsistent NOT_SUPPLIED metadata."
                )
        elif status == "VALIDATED":
            if (
                not isinstance(contract_payload, Mapping)
                or not isinstance(contract_binding, Mapping)
                or not payload_digest or binding_status != "MATCHED"
            ):
                raise OpenFootyFeatureBundleError(
                    f"Feature bundle entry {name} claims VALIDATED without a bound payload."
                )
        elif feature_eligible:
            raise OpenFootyFeatureBundleError(
                f"Feature bundle entry {name} cannot be feature eligible with status {status}."
            )

    cross_source_registry = payload.get("cross_source_fixture_identity_registry")
    if cross_source_registry is not None:
        try:
            validate_cross_source_fixture_identity_registry(cross_source_registry)
        except OpenFootyCrossSourceFixtureIdentityError as error:
            raise OpenFootyFeatureBundleError(
                f"Feature bundle cross-source identity registry is invalid: {error}"
            ) from error

    identity = payload.get("fixture_identity")
    if expected_fixture_identity is None:
        if payload.get("bundle_status") != "BLOCKED_RESPONSE" or identity is not None:
            raise OpenFootyFeatureBundleError(
                "Blocked v2 response requires a blocked bundle without fixture identity."
            )
    else:
        if payload.get("bundle_status") != "BUNDLE_AVAILABLE" or not isinstance(identity, Mapping):
            raise OpenFootyFeatureBundleError("Available v2 response requires a fixture-bound bundle.")
        mismatches = [
            field for field in IDENTITY_FIELDS
            if identity.get(field) != expected_fixture_identity.get(field)
        ]
        if mismatches:
            raise OpenFootyFeatureBundleError(
                "Feature bundle fixture identity mismatch: " + ", ".join(mismatches)
            )
    return dict(payload)


def feature_contract_payloads(bundle: Mapping[str, Any]) -> dict[str, Any]:
    """Return payloads for app-side revalidation, retaining invalid entries as blockers."""
    contracts = bundle.get("contracts")
    if not isinstance(contracts, Mapping):
        raise OpenFootyFeatureBundleError("Feature bundle contracts must be an object.")
    output: dict[str, Any] = {}
    for name, entry in contracts.items():
        if not isinstance(entry, Mapping):
            output[name] = None
            continue
        output[name] = entry.get("payload")
    return output
