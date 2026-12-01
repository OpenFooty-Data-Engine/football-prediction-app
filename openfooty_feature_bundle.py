"""Validation for the companion OpenFooty prediction feature bundle."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


class OpenFootyFeatureBundleError(ValueError):
    """Raised when a companion feature bundle is invalid or mismatched."""


IDENTITY_FIELDS = (
    "fixture_id", "competition_id", "season_id",
    "home_team_id", "away_team_id", "kickoff_at_utc",
)


def _canonical_hash(payload: Mapping[str, Any]) -> str:
    unsigned = {key: value for key, value in payload.items() if key != "bundle_sha256"}
    canonical = json.dumps(
        unsigned, sort_keys=True, separators=(",", ":"),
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
