"""Validation for Engine model-component evidence v1 artifacts."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator, FormatChecker


class OpenFootyModelComponentEvidenceError(ValueError):
    """Raised when a model-component evidence artifact is invalid or mismatched."""


IDENTITY_FIELDS = {
    "canonical_fixture_id": "fixture_id",
    "canonical_home_team_id": "home_team_id",
    "canonical_away_team_id": "away_team_id",
    "competition_id": "competition_id",
    "season_id": "season_id",
    "kickoff_at_utc": "kickoff_at_utc",
}

EXPECTED_WEIGHTS = {
    "recent_form": 20,
    "goals_scored": 10,
    "goals_conceded": 10,
    "home_away": 10,
    "strength_of_schedule": 15,
    "player_availability": 5,
    "playing_style": 6,
    "defensive_structure": 7,
    "attacking_approach": 7,
    "tactical_compatibility": 10,
}


def validate_openfooty_model_component_evidence(
    payload: Mapping[str, Any],
    *,
    expected_fixture_identity: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise OpenFootyModelComponentEvidenceError(
            "Model component evidence must be a JSON object."
        )
    if not isinstance(expected_fixture_identity, Mapping):
        raise OpenFootyModelComponentEvidenceError(
            "Expected v2 fixture identity is required."
        )
    schema_path = (
        Path(__file__).resolve().parent
        / "contracts"
        / "model-component-evidence.v1.schema.json"
    )
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        Draft202012Validator(
            schema, format_checker=FormatChecker()
        ).validate(dict(payload))
    except Exception as error:
        raise OpenFootyModelComponentEvidenceError(
            "Model component evidence schema validation failed: "
            f"{type(error).__name__}: {error}"
        ) from error

    target = payload.get("target_fixture")
    if not isinstance(target, Mapping):
        raise OpenFootyModelComponentEvidenceError(
            "Model component evidence target_fixture must be an object."
        )
    mismatches = []
    for contract_field, response_field in IDENTITY_FIELDS.items():
        expected = expected_fixture_identity.get(response_field)
        actual = target.get(contract_field)
        if not isinstance(expected, str) or not expected.strip() or actual != expected:
            mismatches.append(contract_field)
    if mismatches:
        raise OpenFootyModelComponentEvidenceError(
            "Model component evidence fixture identity mismatch: "
            + ", ".join(mismatches)
        )

    components = payload.get("components")
    if not isinstance(components, Mapping) or set(components) != set(EXPECTED_WEIGHTS):
        raise OpenFootyModelComponentEvidenceError(
            "Model component evidence must contain exactly the ten fixed model components."
        )
    for name, weight in EXPECTED_WEIGHTS.items():
        component = components.get(name)
        if not isinstance(component, Mapping) or component.get("weight_percent") != weight:
            raise OpenFootyModelComponentEvidenceError(
                f"Model component evidence weight mismatch for {name}."
            )
    return dict(payload)
