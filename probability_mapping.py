"""Fit and apply a frozen score-to-probability mapping.

A composite component difference is not a probability. This module fits a
small multinomial-logistic calibration from historical
``(difference, outcome)`` rows, validates the sample gate, and freezes the
result to a versioned JSON document. It never invents rows, imputes missing
outcomes, or promotes an unfitted baseline to a V1/V2 prediction.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

MAPPING_SCHEMA_VERSION = "probability-mapping-v1"
CLASSES = ("home", "draw", "away")
DEFAULT_MINIMUM_TRAINING_ROWS = 380
DEFAULT_TRAIN_FRACTION = 0.8
DEFAULT_LEARNING_RATE = 0.5
DEFAULT_EPOCHS = 4000
DEFAULT_L2 = 1e-4
Z_CLIP = 1.2
MAPPING_SCHEMA_VERSION_V2 = "probability-mapping-v2"
V2_TERMS = (
    "recent_form",
    "goals_scored",
    "goals_conceded",
    "home_away",
    "strength_of_schedule",
    "tactical",
    "player_availability",
)
TERM_SCALE = 100.0
PROBABILITY_FLOOR = 1e-9


class ProbabilityMappingError(ValueError):
    """Raised when a mapping cannot be fitted, validated or applied."""


class InsufficientTrainingData(ProbabilityMappingError):
    """Raised when the historical sample is below the mapping gate."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _mapping_body(mapping: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in mapping.items()
        if key not in ("mapping_sha256", "mapping_version")
    }


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _normalise_difference(value: Any, index: int) -> float:
    if isinstance(value, bool):
        raise ProbabilityMappingError(f"row {index} has a boolean difference")
    try:
        difference = float(value)
    except (TypeError, ValueError):
        raise ProbabilityMappingError(f"row {index} has a non-numeric difference") from None
    if not math.isfinite(difference):
        raise ProbabilityMappingError(f"row {index} has a non-finite difference")
    return difference


def _normalise_outcome(value: Any, index: int) -> str:
    outcome = str(value or "").strip().casefold()
    if outcome not in CLASSES:
        raise ProbabilityMappingError(
            f"row {index} has outcome {value!r}; expected one of {CLASSES}"
        )
    return outcome


def _z(difference: float) -> float:
    return max(-Z_CLIP, min(Z_CLIP, difference / 100.0))


def _logits(coefficients: Mapping[str, Mapping[str, float]], z: float) -> dict[str, float]:
    return {
        outcome: (
            float(coefficients[outcome]["bias"])
            + float(coefficients[outcome]["z"]) * z
            + float(coefficients[outcome]["z_squared"]) * z * z
        )
        for outcome in CLASSES
    }


def _softmax(logits: Mapping[str, float]) -> dict[str, float]:
    highest = max(logits.values())
    exps = {outcome: math.exp(logits[outcome] - highest) for outcome in CLASSES}
    total = sum(exps.values())
    return {outcome: exps[outcome] / total for outcome in CLASSES}


def _predict_z(coefficients: Mapping[str, Mapping[str, float]], z: float) -> dict[str, float]:
    probabilities = _softmax(_logits(coefficients, z))
    total = sum(probabilities.values())
    return {
        outcome: min(1.0, max(PROBABILITY_FLOOR, value / total))
        for outcome, value in probabilities.items()
    }


def _fit_coefficients(
    train_rows: list[tuple[float, str]],
    *,
    learning_rate: float,
    epochs: int,
    l2: float,
) -> dict[str, dict[str, float]]:
    coefficients = {
        outcome: {"bias": 0.0, "z": 0.0, "z_squared": 0.0}
        for outcome in CLASSES
    }
    count = len(train_rows)
    for _ in range(epochs):
        gradients = {
            outcome: {"bias": 0.0, "z": 0.0, "z_squared": 0.0}
            for outcome in CLASSES
        }
        for z, actual in train_rows:
            probabilities = _softmax(_logits(coefficients, z))
            for outcome in CLASSES:
                error = probabilities[outcome] - (1.0 if outcome == actual else 0.0)
                gradients[outcome]["bias"] += error
                gradients[outcome]["z"] += error * z
                gradients[outcome]["z_squared"] += error * z * z
        for outcome in CLASSES:
            for term in ("bias", "z", "z_squared"):
                penalty = 2.0 * l2 * coefficients[outcome][term]
                coefficients[outcome][term] -= learning_rate * (
                    gradients[outcome][term] / count + penalty
                )
    return coefficients


def _metrics(
    rows: list[tuple[float, str]],
    coefficients: Mapping[str, Mapping[str, float]],
) -> dict[str, Any]:
    briers: list[float] = []
    log_losses: list[float] = []
    correct: list[bool] = []
    calibration_errors: list[float] = []
    for z, actual in rows:
        probabilities = _predict_z(coefficients, z)
        target = {outcome: 1.0 if outcome == actual else 0.0 for outcome in CLASSES}
        briers.append(
            sum((probabilities[outcome] - target[outcome]) ** 2 for outcome in CLASSES)
        )
        log_losses.append(-math.log(max(probabilities[actual], 1e-15)))
        picked = max(CLASSES, key=lambda outcome: probabilities[outcome])
        correct.append(picked == actual)
        calibration_errors.append(
            abs(probabilities[picked] - (1.0 if picked == actual else 0.0))
        )
    count = len(briers)
    return {
        "matches": count,
        "accuracy_pct": round(sum(correct) / count * 100.0, 2) if count else None,
        "multiclass_brier": round(sum(briers) / count, 6) if count else None,
        "log_loss": round(sum(log_losses) / count, 6) if count else None,
        "top_outcome_calibration_error": (
            round(sum(calibration_errors) / count, 6) if count else None
        ),
    }


def _outcome_counts(rows: list[tuple[float, str]]) -> dict[str, int]:
    return {outcome: sum(1 for _, actual in rows if actual == outcome) for outcome in CLASSES}


def _period(rows: list[dict[str, Any]]) -> dict[str, str] | None:
    stamps = [_parse_datetime(row.get("kickoff_at")) for row in rows]
    if not stamps or any(stamp is None for stamp in stamps):
        return None
    ordered = sorted(stamps)
    return {
        "start": ordered[0].isoformat().replace("+00:00", "Z"),
        "end": ordered[-1].isoformat().replace("+00:00", "Z"),
    }


def _normalise_term(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProbabilityMappingError("component term must be numeric or null")
    number = float(value)
    if not math.isfinite(number):
        raise ProbabilityMappingError("component term must be finite")
    return number / TERM_SCALE


def _v2_features(
    terms: Mapping[str, Any] | None,
    feature_terms: tuple[str, ...] = V2_TERMS,
) -> dict[str, float]:
    values = terms if isinstance(terms, Mapping) else {}
    return {term: _normalise_term(values.get(term)) for term in feature_terms}


def _v2_terms_from_evidence(
    evidence: Any,
    feature_terms: tuple[str, ...] = V2_TERMS,
) -> Mapping[str, Any]:
    if not isinstance(evidence, Mapping):
        raise ProbabilityMappingError("v2 mapping requires component terms")
    candidates: list[Any] = []
    block = evidence.get("component_difference")
    if isinstance(block, Mapping):
        candidates.extend((block.get("features"), block.get("terms")))
    candidates.extend((evidence.get("features"), evidence.get("terms")))
    for candidate in candidates:
        if isinstance(candidate, Mapping) and all(term in candidate for term in feature_terms):
            return candidate
    for candidate in candidates:
        if isinstance(candidate, Mapping):
            return candidate
    raise ProbabilityMappingError("v2 mapping requires component terms")


def _logits_v2(
    coefficients: Mapping[str, Mapping[str, float]],
    features: Mapping[str, float],
    feature_terms: tuple[str, ...] = V2_TERMS,
) -> dict[str, float]:
    return {
        outcome: float(coefficients[outcome]["bias"])
        + sum(float(coefficients[outcome][term]) * features[term] for term in feature_terms)
        for outcome in CLASSES
    }


def _predict_from_logits(logits: Mapping[str, float]) -> dict[str, float]:
    probabilities = _softmax(logits)
    total = sum(probabilities.values())
    return {
        outcome: min(1.0, max(PROBABILITY_FLOOR, value / total))
        for outcome, value in probabilities.items()
    }


def _predict_v2(
    coefficients: Mapping[str, Mapping[str, float]],
    features: Mapping[str, float],
    feature_terms: tuple[str, ...] = V2_TERMS,
) -> dict[str, float]:
    return _predict_from_logits(_logits_v2(coefficients, features, feature_terms))


def _fit_coefficients_v2(
    train_rows: list[tuple[dict[str, float], str]],
    *,
    learning_rate: float,
    epochs: int,
    l2: float,
    feature_terms: tuple[str, ...] = V2_TERMS,
) -> dict[str, dict[str, float]]:
    coefficients = {
        outcome: {"bias": 0.0, **{term: 0.0 for term in feature_terms}}
        for outcome in CLASSES
    }
    count = len(train_rows)
    for _ in range(epochs):
        gradients = {
            outcome: {"bias": 0.0, **{term: 0.0 for term in feature_terms}}
            for outcome in CLASSES
        }
        for features, actual in train_rows:
            probabilities = _softmax(_logits_v2(coefficients, features, feature_terms))
            for outcome in CLASSES:
                error = probabilities[outcome] - (1.0 if outcome == actual else 0.0)
                gradients[outcome]["bias"] += error
                for term in feature_terms:
                    gradients[outcome][term] += error * features[term]
        for outcome in CLASSES:
            for term in ("bias", *feature_terms):
                penalty = 2.0 * l2 * coefficients[outcome][term]
                coefficients[outcome][term] -= learning_rate * (
                    gradients[outcome][term] / count + penalty
                )
    return coefficients


def _metrics_v2(
    rows: list[tuple[dict[str, float], str]],
    coefficients: Mapping[str, Mapping[str, float]],
    feature_terms: tuple[str, ...] = V2_TERMS,
) -> dict[str, Any]:
    briers: list[float] = []
    log_losses: list[float] = []
    correct: list[bool] = []
    calibration_errors: list[float] = []
    for features, actual in rows:
        probabilities = _predict_v2(coefficients, features, feature_terms)
        target = {outcome: 1.0 if outcome == actual else 0.0 for outcome in CLASSES}
        briers.append(
            sum((probabilities[outcome] - target[outcome]) ** 2 for outcome in CLASSES)
        )
        log_losses.append(-math.log(max(probabilities[actual], 1e-15)))
        picked = max(CLASSES, key=lambda outcome: probabilities[outcome])
        correct.append(picked == actual)
        calibration_errors.append(
            abs(probabilities[picked] - (1.0 if picked == actual else 0.0))
        )
    count = len(briers)
    return {
        "matches": count,
        "accuracy_pct": round(sum(correct) / count * 100.0, 2) if count else None,
        "multiclass_brier": round(sum(briers) / count, 6) if count else None,
        "log_loss": round(sum(log_losses) / count, 6) if count else None,
        "top_outcome_calibration_error": (
            round(sum(calibration_errors) / count, 6) if count else None
        ),
    }


def _outcome_counts_v2(rows: list[tuple[dict[str, float], str]]) -> dict[str, int]:
    return {outcome: sum(1 for _, actual in rows if actual == outcome) for outcome in CLASSES}


def _validate_v2(mapping: Mapping[str, Any]) -> bool:
    if list(mapping.get("classes") or []) != list(CLASSES):
        raise ProbabilityMappingError(f"mapping classes must be {list(CLASSES)}")
    feature_spec = mapping.get("feature_spec")
    if not isinstance(feature_spec, Mapping):
        raise ProbabilityMappingError("mapping feature_spec is missing")
    feature_terms = tuple(feature_spec.get("terms") or ())
    if not feature_terms:
        raise ProbabilityMappingError("mapping feature terms are missing")
    coefficients = mapping.get("coefficients")
    if not isinstance(coefficients, Mapping):
        raise ProbabilityMappingError("mapping coefficients are missing")
    for outcome in CLASSES:
        values = coefficients.get(outcome)
        if not isinstance(values, Mapping):
            raise ProbabilityMappingError(f"mapping coefficients are missing {outcome}")
        for term in ("bias", *feature_terms):
            value = values.get(term)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ProbabilityMappingError(
                    f"mapping coefficient {outcome}.{term} must be numeric"
                )
            if not math.isfinite(float(value)):
                raise ProbabilityMappingError(
                    f"mapping coefficient {outcome}.{term} must be finite"
                )
    stored_hash = mapping.get("mapping_sha256")
    if not isinstance(stored_hash, str) or len(stored_hash) != 64:
        raise ProbabilityMappingError("mapping_sha256 is missing or invalid")
    digest = _sha256(_mapping_body(mapping))
    if digest != stored_hash:
        raise ProbabilityMappingError("mapping_sha256 does not match the mapping content")
    expected_version = f"pm:v2:{digest[:12]}"
    if mapping.get("mapping_version") != expected_version:
        raise ProbabilityMappingError(
            f"mapping_version must be {expected_version!r} for this content"
        )
    return True


def _build_v2_mapper(mapping: Mapping[str, Any]):
    feature_terms = tuple(mapping["feature_spec"]["terms"])
    coefficients = {
        outcome: {
            term: float(mapping["coefficients"][outcome][term])
            for term in ("bias", *feature_terms)
        }
        for outcome in CLASSES
    }

    def mapper(evidence: Any) -> dict[str, float]:
        terms = _v2_terms_from_evidence(evidence, feature_terms)
        return _predict_v2(coefficients, _v2_features(terms, feature_terms), feature_terms)

    mapper.mapping_version = mapping["mapping_version"]
    return mapper


def fit_probability_mapping_v2(
    rows: Iterable[Mapping[str, Any]],
    *,
    feature_terms: tuple[str, ...] | None = None,
    train_fraction: float = DEFAULT_TRAIN_FRACTION,
    minimum_training_rows: int = DEFAULT_MINIMUM_TRAINING_ROWS,
    learning_rate: float = DEFAULT_LEARNING_RATE,
    epochs: int = DEFAULT_EPOCHS,
    l2: float = DEFAULT_L2,
    created_at_utc: str | None = None,
) -> dict[str, Any]:
    """Fit a component-level calibration mapping from weighted term differences."""
    terms = tuple(feature_terms or V2_TERMS)
    if not terms:
        raise ProbabilityMappingError("feature_terms must not be empty")
    if not 0.0 < train_fraction < 1.0:
        raise ProbabilityMappingError("train_fraction must be between 0 and 1")
    if minimum_training_rows < 1:
        raise ProbabilityMappingError("minimum_training_rows must be positive")
    if epochs < 1:
        raise ProbabilityMappingError("epochs must be positive")
    if learning_rate <= 0.0 or l2 < 0.0:
        raise ProbabilityMappingError("learning_rate must be positive and l2 non-negative")

    normalised: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ProbabilityMappingError(f"row {index} is not an object")
        features_block = row.get("features")
        if not (isinstance(features_block, Mapping) and all(term in features_block for term in terms)):
            features_block = row.get("terms")
        normalised.append({
            "features": _v2_features(features_block, terms),
            "outcome": _normalise_outcome(row.get("outcome"), index),
            "kickoff_at": row.get("kickoff_at"),
        })

    if len(normalised) < 2:
        raise ProbabilityMappingError("at least two historical rows are required")
    if len(normalised) < minimum_training_rows:
        raise InsufficientTrainingData(
            f"{len(normalised)} historical rows are below the mapping gate of "
            f"{minimum_training_rows}"
        )

    has_all_kickoffs = all(_parse_datetime(row["kickoff_at"]) is not None for row in normalised)
    if has_all_kickoffs:
        normalised.sort(key=lambda row: _parse_datetime(row["kickoff_at"]))
    chronological_input = "kickoff_at" if has_all_kickoffs else "caller_order"

    train_count = round(len(normalised) * train_fraction)
    train_count = max(1, min(len(normalised) - 1, train_count))
    train_rows = normalised[:train_count]
    validation_rows = normalised[train_count:]

    train_pairs = [(row["features"], row["outcome"]) for row in train_rows]
    validation_pairs = [(row["features"], row["outcome"]) for row in validation_rows]
    coefficients = _fit_coefficients_v2(
        train_pairs, learning_rate=learning_rate, epochs=epochs, l2=l2, feature_terms=terms
    )
    rounded_coefficients = {
        outcome: {
            term: round(float(coefficients[outcome][term]), 10)
            for term in ("bias", *terms)
        }
        for outcome in CLASSES
    }

    mapping: dict[str, Any] = {
        "mapping_schema_version": MAPPING_SCHEMA_VERSION_V2,
        "created_at_utc": created_at_utc or _utc_now(),
        "classes": list(CLASSES),
        "feature_spec": {
            "name": "component_terms" if terms == V2_TERMS else "component_and_tactical_terms",
            "terms": list(terms),
            "normalisation": "term / 100, missing terms are 0",
        },
        "coefficients": rounded_coefficients,
        "training": {
            "rows": len(normalised),
            "train_rows": len(train_rows),
            "validation_rows": len(validation_rows),
            "minimum_training_rows": minimum_training_rows,
            "sample_gate_passed": True,
            "chronological_input": chronological_input,
            "train_outcome_counts": _outcome_counts_v2(train_pairs),
            "validation_outcome_counts": _outcome_counts_v2(validation_pairs),
            "train_period": _period(train_rows),
            "validation_period": _period(validation_rows),
            "hyperparameters": {
                "train_fraction": train_fraction,
                "learning_rate": learning_rate,
                "epochs": epochs,
                "l2": l2,
            },
            "metrics": {
                "train": _metrics_v2(train_pairs, rounded_coefficients, terms),
                "validation": _metrics_v2(validation_pairs, rounded_coefficients, terms),
            },
        },
    }
    body = _mapping_body(mapping)
    digest = _sha256(body)
    mapping["mapping_sha256"] = digest
    mapping["mapping_version"] = f"pm:v2:{digest[:12]}"
    validate_probability_mapping(mapping)
    return mapping


def fit_probability_mapping(
    rows: Iterable[Mapping[str, Any]],
    *,
    train_fraction: float = DEFAULT_TRAIN_FRACTION,
    minimum_training_rows: int = DEFAULT_MINIMUM_TRAINING_ROWS,
    learning_rate: float = DEFAULT_LEARNING_RATE,
    epochs: int = DEFAULT_EPOCHS,
    l2: float = DEFAULT_L2,
    created_at_utc: str | None = None,
) -> dict[str, Any]:
    """Fit a frozen mapping from component difference to home/draw/away.

    Rows must contain ``difference`` and ``outcome``. When every row supplies
    ``kickoff_at`` the rows are sorted chronologically before the split; when
    they do not, the supplied order is treated as chronological and recorded as
    unverified. The validation partition is always the later period.
    """
    if not 0.0 < train_fraction < 1.0:
        raise ProbabilityMappingError("train_fraction must be between 0 and 1")
    if minimum_training_rows < 1:
        raise ProbabilityMappingError("minimum_training_rows must be positive")
    if epochs < 1:
        raise ProbabilityMappingError("epochs must be positive")
    if learning_rate <= 0.0 or l2 < 0.0:
        raise ProbabilityMappingError("learning_rate must be positive and l2 non-negative")

    normalised: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ProbabilityMappingError(f"row {index} is not an object")
        normalised.append({
            "difference": _normalise_difference(row.get("difference"), index),
            "outcome": _normalise_outcome(row.get("outcome"), index),
            "kickoff_at": row.get("kickoff_at"),
        })

    if len(normalised) < 2:
        raise ProbabilityMappingError("at least two historical rows are required")
    if len(normalised) < minimum_training_rows:
        raise InsufficientTrainingData(
            f"{len(normalised)} historical rows are below the mapping gate of "
            f"{minimum_training_rows}"
        )

    has_all_kickoffs = all(_parse_datetime(row["kickoff_at"]) is not None for row in normalised)
    if has_all_kickoffs:
        normalised.sort(key=lambda row: _parse_datetime(row["kickoff_at"]))
    chronological_input = "kickoff_at" if has_all_kickoffs else "caller_order"

    train_count = round(len(normalised) * train_fraction)
    train_count = max(1, min(len(normalised) - 1, train_count))
    train_rows = normalised[:train_count]
    validation_rows = normalised[train_count:]

    train_pairs = [(_z(row["difference"]), row["outcome"]) for row in train_rows]
    validation_pairs = [(_z(row["difference"]), row["outcome"]) for row in validation_rows]
    coefficients = _fit_coefficients(
        train_pairs, learning_rate=learning_rate, epochs=epochs, l2=l2
    )
    rounded_coefficients = {
        outcome: {
            term: round(float(coefficients[outcome][term]), 10)
            for term in ("bias", "z", "z_squared")
        }
        for outcome in CLASSES
    }

    mapping: dict[str, Any] = {
        "mapping_schema_version": MAPPING_SCHEMA_VERSION,
        "created_at_utc": created_at_utc or _utc_now(),
        "classes": list(CLASSES),
        "feature_spec": {
            "name": "component_difference",
            "normalisation": f"difference / 100 clipped to [-{Z_CLIP}, {Z_CLIP}]",
            "terms": ["bias", "z", "z_squared"],
        },
        "coefficients": rounded_coefficients,
        "training": {
            "rows": len(normalised),
            "train_rows": len(train_rows),
            "validation_rows": len(validation_rows),
            "minimum_training_rows": minimum_training_rows,
            "sample_gate_passed": True,
            "chronological_input": chronological_input,
            "train_outcome_counts": _outcome_counts(train_pairs),
            "validation_outcome_counts": _outcome_counts(validation_pairs),
            "train_period": _period(train_rows),
            "validation_period": _period(validation_rows),
            "hyperparameters": {
                "train_fraction": train_fraction,
                "learning_rate": learning_rate,
                "epochs": epochs,
                "l2": l2,
            },
            "metrics": {
                "train": _metrics(train_pairs, rounded_coefficients),
                "validation": _metrics(validation_pairs, rounded_coefficients),
            },
        },
    }
    body = _mapping_body(mapping)
    digest = _sha256(body)
    mapping["mapping_sha256"] = digest
    mapping["mapping_version"] = f"pm:v1:{digest[:12]}"
    validate_probability_mapping(mapping)
    return mapping


def validate_probability_mapping(mapping: Mapping[str, Any]) -> bool:
    """Validate a frozen mapping document and its content hash."""
    if not isinstance(mapping, Mapping):
        raise ProbabilityMappingError("mapping must be an object")
    schema = mapping.get("mapping_schema_version")
    if schema == MAPPING_SCHEMA_VERSION_V2:
        return _validate_v2(mapping)
    if schema != MAPPING_SCHEMA_VERSION:
        raise ProbabilityMappingError(
            f"unsupported mapping_schema_version: {mapping.get('mapping_schema_version')!r}"
        )
    if list(mapping.get("classes") or []) != list(CLASSES):
        raise ProbabilityMappingError(f"mapping classes must be {list(CLASSES)}")
    coefficients = mapping.get("coefficients")
    if not isinstance(coefficients, Mapping):
        raise ProbabilityMappingError("mapping coefficients are missing")
    for outcome in CLASSES:
        values = coefficients.get(outcome)
        if not isinstance(values, Mapping):
            raise ProbabilityMappingError(f"mapping coefficients are missing {outcome}")
        for term in ("bias", "z", "z_squared"):
            value = values.get(term)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ProbabilityMappingError(
                    f"mapping coefficient {outcome}.{term} must be numeric"
                )
            if not math.isfinite(float(value)):
                raise ProbabilityMappingError(
                    f"mapping coefficient {outcome}.{term} must be finite"
                )
    stored_hash = mapping.get("mapping_sha256")
    if not isinstance(stored_hash, str) or len(stored_hash) != 64:
        raise ProbabilityMappingError("mapping_sha256 is missing or invalid")
    digest = _sha256(_mapping_body(mapping))
    if digest != stored_hash:
        raise ProbabilityMappingError("mapping_sha256 does not match the mapping content")
    expected_version = f"pm:v1:{digest[:12]}"
    if mapping.get("mapping_version") != expected_version:
        raise ProbabilityMappingError(
            f"mapping_version must be {expected_version!r} for this content"
        )
    return True


def build_probability_mapper(mapping: Mapping[str, Any]):
    """Return a callable that maps a forecast record or difference to 1X2."""
    validate_probability_mapping(mapping)
    if mapping.get("mapping_schema_version") == MAPPING_SCHEMA_VERSION_V2:
        return _build_v2_mapper(mapping)
    coefficients = {
        outcome: {
            term: float(mapping["coefficients"][outcome][term])
            for term in ("bias", "z", "z_squared")
        }
        for outcome in CLASSES
    }

    def mapper(evidence: Any) -> dict[str, float]:
        if isinstance(evidence, Mapping):
            difference_block = evidence.get("component_difference")
            if isinstance(difference_block, Mapping):
                difference = difference_block.get("difference")
            else:
                difference = evidence.get("difference")
        else:
            difference = evidence
        difference = _normalise_difference(difference, 0)
        return _predict_z(coefficients, _z(difference))

    mapper.mapping_version = mapping["mapping_version"]
    return mapper


def save_probability_mapping(mapping: Mapping[str, Any], path: str | Path) -> Path:
    validate_probability_mapping(mapping)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(_canonical_json(mapping) + "\n", encoding="utf-8")
    temporary.replace(target)
    return target


def load_probability_mapping(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    try:
        mapping = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ProbabilityMappingError(f"cannot read mapping {source}: {error}") from error
    validate_probability_mapping(mapping)
    return mapping


def read_mapping_rows(path: str | Path) -> list[dict[str, Any]]:
    source = Path(path)
    text = source.read_text(encoding="utf-8")
    if source.suffix == ".jsonl":
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    else:
        payload = json.loads(text)
        rows = payload.get("rows") if isinstance(payload, Mapping) else payload
    if not isinstance(rows, list):
        raise ProbabilityMappingError("mapping input must be a list or contain a rows list")
    return rows


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    fit = subparsers.add_parser("fit", help="fit a frozen mapping from historical rows")
    fit.add_argument("--input", required=True, help="JSON array or JSONL rows")
    fit.add_argument("--output", required=True, help="frozen mapping JSON path")
    fit.add_argument("--minimum-training-rows", type=int, default=DEFAULT_MINIMUM_TRAINING_ROWS)
    fit.add_argument("--train-fraction", type=float, default=DEFAULT_TRAIN_FRACTION)
    fit.add_argument("--learning-rate", type=float, default=DEFAULT_LEARNING_RATE)
    fit.add_argument("--epochs", type=int, default=DEFAULT_EPOCHS)
    fit.add_argument("--l2", type=float, default=DEFAULT_L2)

    predict = subparsers.add_parser("predict", help="apply a frozen mapping")
    predict.add_argument("--mapping", required=True)
    predict.add_argument("--difference", type=float, required=True)

    validate = subparsers.add_parser("validate", help="validate a frozen mapping")
    validate.add_argument("--mapping", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "fit":
        mapping = fit_probability_mapping(
            read_mapping_rows(args.input),
            train_fraction=args.train_fraction,
            minimum_training_rows=args.minimum_training_rows,
            learning_rate=args.learning_rate,
            epochs=args.epochs,
            l2=args.l2,
        )
        save_probability_mapping(mapping, args.output)
        print(json.dumps({
            "mapping_version": mapping["mapping_version"],
            "output": str(args.output),
            "metrics": mapping["training"]["metrics"],
        }, indent=2))
        return 0
    if args.command == "predict":
        mapper = build_probability_mapper(load_probability_mapping(args.mapping))
        print(json.dumps(mapper(args.difference), indent=2))
        return 0
    mapping = load_probability_mapping(args.mapping)
    print(json.dumps({
        "valid": True,
        "mapping_version": mapping["mapping_version"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
