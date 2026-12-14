"""Versioned prediction evidence policy shared with the data engine.

The policy is data, not code. Thresholds, stage windows, weights and the
availability rule live in ``config/prediction_policy.v1.json`` and are
validated against ``contracts/prediction-policy.v1.schema.json`` before use.
Nothing here calculates a prediction or invents missing evidence.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator

REPO_ROOT = Path(__file__).resolve().parent
POLICY_PATH = REPO_ROOT / "config" / "prediction_policy.v1.json"
POLICY_PIN_PATH = REPO_ROOT / "config" / "prediction_policy.v1.pin.json"
SCHEMA_PATH = REPO_ROOT / "contracts" / "prediction-policy.v1.schema.json"

STAGES = ("early", "updated", "final")
READINESS_STATES = ("FULL", "LIMITED", "BLOCKED", "SCORES_ONLY")


class PredictionPolicyError(ValueError):
    """Raised when the policy is missing, malformed or internally inconsistent."""


def _read_json(path: Path) -> Any:
    if not path.is_file():
        raise PredictionPolicyError(f"Prediction policy file is missing: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise PredictionPolicyError(
            f"Prediction policy file cannot be read: {path}: {error}"
        ) from error


def validate_policy(policy: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a policy object against the versioned schema and invariants."""
    if not isinstance(policy, Mapping):
        raise PredictionPolicyError("Prediction policy must be a JSON object.")
    schema = _read_json(SCHEMA_PATH)
    errors = sorted(Draft202012Validator(schema).iter_errors(dict(policy)), key=str)
    if errors:
        raise PredictionPolicyError(
            "Prediction policy schema validation failed: "
            + "; ".join(error.message for error in errors)
        )
    for name in ("recent_matches", "venue_matches", "rated_opponents"):
        threshold = policy["thresholds"][name]
        if threshold["full"] < threshold["minimum"]:
            raise PredictionPolicyError(
                f"Prediction policy threshold {name!r} has full < minimum."
            )
    if sum(policy["weights_percent"].values()) != 100:
        raise PredictionPolicyError("Prediction policy weights must sum to 100.")
    if sum(policy["tactical_subweights_percent"].values()) != policy["weights_percent"]["tactical_analysis"]:
        raise PredictionPolicyError(
            "Prediction policy tactical subweights must sum to the tactical_analysis weight."
        )
    if set(policy["stages"]) != set(STAGES):
        raise PredictionPolicyError("Prediction policy must define early, updated and final stages.")
    if tuple(policy["readiness_states"]) != READINESS_STATES:
        raise PredictionPolicyError(
            "Prediction policy readiness states must be FULL, LIMITED, BLOCKED, SCORES_ONLY."
        )
    return dict(policy)


@lru_cache(maxsize=4)
def _load(path: str) -> dict[str, Any]:
    return validate_policy(_read_json(Path(path)))


def load_policy(path: str | Path | None = None) -> dict[str, Any]:
    """Load and validate the policy. Results are cached per path."""
    return _load(str(Path(path) if path is not None else POLICY_PATH))


def policy_sha256(path: str | Path | None = None) -> str:
    """Return the SHA-256 of the exact policy bytes that were reviewed."""
    target = Path(path) if path is not None else POLICY_PATH
    if not target.is_file():
        raise PredictionPolicyError(f"Prediction policy file is missing: {target}")
    return hashlib.sha256(target.read_bytes()).hexdigest()


def verify_policy_pin(
    path: str | Path | None = None, pin_path: str | Path | None = None
) -> dict[str, str]:
    """Fail when the local policy bytes do not match the reviewed pin."""
    policy = load_policy(path)
    pin = _read_json(Path(pin_path) if pin_path is not None else POLICY_PIN_PATH)
    if not isinstance(pin, Mapping):
        raise PredictionPolicyError("Prediction policy pin must be a JSON object.")
    if pin.get("policy_version") != policy["policy_version"]:
        raise PredictionPolicyError(
            "Prediction policy pin version does not match the policy version."
        )
    actual = policy_sha256(path)
    if pin.get("sha256") != actual:
        raise PredictionPolicyError(
            "Prediction policy hash does not match the reviewed pin."
        )
    return {"policy_version": str(policy["policy_version"]), "sha256": actual}


def threshold(name: str, policy: Mapping[str, Any] | None = None) -> dict[str, int]:
    """Return the ``{"minimum", "full"}`` threshold for a named input."""
    current = policy or load_policy()
    try:
        return dict(current["thresholds"][name])
    except KeyError as error:
        raise PredictionPolicyError(f"Unknown prediction threshold: {name!r}") from error


def weights_percent(policy: Mapping[str, Any] | None = None) -> dict[str, int]:
    current = policy or load_policy()
    return dict(current["weights_percent"])


def tactical_subweights_percent(policy: Mapping[str, Any] | None = None) -> dict[str, int]:
    current = policy or load_policy()
    return dict(current["tactical_subweights_percent"])


def stage_window(stage: str, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    current = policy or load_policy()
    if stage not in STAGES:
        raise PredictionPolicyError(f"Unknown prediction stage: {stage!r}")
    return dict(current["stages"][stage])


def availability_unknown_allowed(stage: str, policy: Mapping[str, Any] | None = None) -> bool:
    current = policy or load_policy()
    return stage in current["availability"]["unknown_allowed_for_stages"]


def form_window(policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    current = policy or load_policy()
    return dict(current["form_window"])
