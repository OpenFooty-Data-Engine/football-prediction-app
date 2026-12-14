"""Fit and apply a frozen ordered-logistic score-to-probability mapping.

One mapping file per forecast stage (T-7 ``h7``, T-2 ``h2``, final ``h0``).
The model is an ordered logistic on the home-minus-away component difference:

    P(away) = s(c1 - beta*d)
    P(draw) = s(c2 - beta*d) - s(c1 - beta*d)
    P(home) = 1 - s(c2 - beta*d)

with ``s`` the logistic function and ``d`` the difference divided by 100. The
module reuses the freeze, hash and validation discipline of
``probability_mapping.py``: a mapping carries a SHA-256 over its body, refuses
to overwrite an existing file, and is accepted only when the leakage guard and
the pass marks hold.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

MAPPING_SCHEMA_VERSION = "probability-mapping-ordered-v1"
CLASSES = ("home", "draw", "away")
STAGES = ("h7", "h2", "h0")
STAGE_TO_HORIZON = {"early": "h7", "updated": "h2", "final": "h0"}
STAGE_LEAD_HOURS = {"h7": 168, "h2": 48, "h0": 1}
DEFAULT_MINIMUM_TRAINING_ROWS = 380
DEFAULT_TRAIN_FRACTION = 0.8
DEFAULT_LEARNING_RATE = 0.5
DEFAULT_EPOCHS = 3000
DEFAULT_L2 = 1e-4
DIFFERENCE_SCALE = 100.0
PROBABILITY_FLOOR = 1e-9
BOOTSTRAP_SAMPLES = 200
BOOTSTRAP_SEED = 0
Z_95 = 1.959963984540054
CALIBRATION_BAND_TOLERANCE = 0.10
LEAGUE_WORSE_TOLERANCE = 0.02
MINIMUM_LEAGUE_ROWS = 50


class OrderedMappingError(ValueError):
    """Raised when an ordered mapping cannot be fitted, validated or applied."""


class InsufficientTrainingData(OrderedMappingError):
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


def _sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exp_value = math.exp(value)
    return exp_value / (1.0 + exp_value)


def _probabilities(beta: float, c1: float, c2: float, z: float) -> dict[str, float]:
    s1 = _sigmoid(c1 - beta * z)
    s2 = _sigmoid(c2 - beta * z)
    return {"away": s1, "draw": max(0.0, s2 - s1), "home": max(0.0, 1.0 - s2)}


def _normalise_outcome(value: Any, index: int) -> str:
    outcome = str(value or "").strip().casefold()
    if outcome not in CLASSES:
        raise OrderedMappingError(
            f"row {index} has outcome {value!r}; expected one of {CLASSES}"
        )
    return outcome


def _normalise_difference(value: Any, index: int) -> float:
    if isinstance(value, bool):
        raise OrderedMappingError(f"row {index} has a boolean difference")
    try:
        difference = float(value)
    except (TypeError, ValueError):
        raise OrderedMappingError(f"row {index} has a non-numeric difference") from None
    if not math.isfinite(difference):
        raise OrderedMappingError(f"row {index} has a non-finite difference")
    return difference


def _normalise_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    normalised: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise OrderedMappingError(f"row {index} is not an object")
        kickoff = _parse_datetime(row.get("kickoff_at"))
        predicted = _parse_datetime(row.get("predicted_at"))
        if kickoff is None or predicted is None:
            raise OrderedMappingError(
                f"row {index} needs timezone-aware kickoff_at and predicted_at"
            )
        normalised.append({
            "index": index,
            "difference": _normalise_difference(row.get("difference"), index),
            "outcome": _normalise_outcome(row.get("outcome"), index),
            "kickoff_at": kickoff,
            "predicted_at": predicted,
            "competition_id": row.get("competition_id"),
            "bookmaker": row.get("bookmaker_probabilities"),
        })
    return normalised


def validate_temporal_integrity(rows: Iterable[Mapping[str, Any]]) -> None:
    """Reject any row whose evidence time is not strictly before its kickoff.

    This is the leakage guard: a forecast may only use information available at
    ``predicted_at``, which must precede ``kickoff_at``. A row that swaps a later
    observation into an earlier fixture fails here, so no mapping is accepted
    from hindsight-scored data.
    """
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise OrderedMappingError(f"row {index} is not an object")
        kickoff = _parse_datetime(row.get("kickoff_at"))
        predicted = _parse_datetime(row.get("predicted_at"))
        if kickoff is None or predicted is None:
            raise OrderedMappingError(
                f"row {index} needs timezone-aware kickoff_at and predicted_at"
            )
        if predicted >= kickoff:
            raise OrderedMappingError(
                f"row {index} predicts at or after kickoff ({predicted.isoformat()} >= {kickoff.isoformat()})"
            )


def _brier(probabilities: Mapping[str, float], outcome: str) -> float:
    return sum(
        (float(probabilities.get(name, 0.0)) - (1.0 if name == outcome else 0.0)) ** 2
        for name in CLASSES
    )


def _log_loss(probabilities: Mapping[str, float], outcome: str) -> float:
    return -math.log(max(PROBABILITY_FLOOR, float(probabilities.get(outcome, 0.0))))


def _fit_parameters(train: list[dict[str, Any]]) -> tuple[float, float, float]:
    a = 0.0
    gap = math.log(0.5)
    beta = 0.1
    learning_rate = DEFAULT_LEARNING_RATE
    current = _negative_log_likelihood(train, a, a + math.exp(gap), beta)
    for _ in range(DEFAULT_EPOCHS):
        grad_a = grad_gap = grad_beta = 0.0
        for row in train:
            z = row["difference"] / DIFFERENCE_SCALE
            outcome = row["outcome"]
            c1 = a
            c2 = a + math.exp(gap)
            s1 = _sigmoid(c1 - beta * z)
            s2 = _sigmoid(c2 - beta * z)
            probabilities = _probabilities(beta, c1, c2, z)
            probability = max(PROBABILITY_FLOOR, probabilities[outcome])
            d1 = {"away": s1 * (1 - s1), "draw": -s1 * (1 - s1), "home": 0.0}[outcome]
            d2 = {"away": 0.0, "draw": s2 * (1 - s2), "home": -s2 * (1 - s2)}[outcome]
            db = {
                "away": -z * s1 * (1 - s1),
                "draw": z * (s1 * (1 - s1) - s2 * (1 - s2)),
                "home": z * s2 * (1 - s2),
            }[outcome]
            inverse = 1.0 / probability
            grad_a -= inverse * (d1 + d2)
            grad_gap -= inverse * (d2 * math.exp(gap))
            grad_beta -= inverse * db
        count = len(train)
        grad_a /= count
        grad_gap /= count
        grad_beta = grad_beta / count + 2 * DEFAULT_L2 * beta
        candidate_a = a - learning_rate * grad_a
        candidate_gap = gap - learning_rate * grad_gap
        candidate_beta = beta - learning_rate * grad_beta
        candidate = _negative_log_likelihood(
            train, candidate_a, candidate_a + math.exp(candidate_gap), candidate_beta
        )
        if candidate <= current:
            a, gap, beta, current = candidate_a, candidate_gap, candidate_beta, candidate
        else:
            learning_rate *= 0.5
            if learning_rate < 1e-8:
                break
    return a, a + math.exp(gap), beta


def _negative_log_likelihood(
    rows: list[dict[str, Any]], c1: float, c2: float, beta: float
) -> float:
    total = 0.0
    for row in rows:
        probabilities = _probabilities(beta, c1, c2, row["difference"] / DIFFERENCE_SCALE)
        total -= math.log(max(PROBABILITY_FLOOR, probabilities[row["outcome"]]))
    total += DEFAULT_L2 * beta * beta
    return total


def _base_rates(rows: list[dict[str, Any]]) -> dict[str, float]:
    counts = {name: 0 for name in CLASSES}
    for row in rows:
        counts[row["outcome"]] += 1
    total = len(rows) or 1
    return {name: counts[name] / total for name in CLASSES}


def _metrics(
    rows: list[dict[str, Any]], c1: float, c2: float, beta: float
) -> dict[str, float]:
    if not rows:
        return {"brier": 0.0, "log_loss": 0.0, "rows": 0}
    brier = 0.0
    log_loss = 0.0
    for row in rows:
        probabilities = _probabilities(beta, c1, c2, row["difference"] / DIFFERENCE_SCALE)
        brier += _brier(probabilities, row["outcome"])
        log_loss += _log_loss(probabilities, row["outcome"])
    return {
        "brier": round(brier / len(rows), 6),
        "log_loss": round(log_loss / len(rows), 6),
        "rows": len(rows),
    }


def _base_metrics(rows: list[dict[str, Any]], base: Mapping[str, float]) -> dict[str, float]:
    if not rows:
        return {"brier": 0.0, "log_loss": 0.0, "rows": 0}
    brier = 0.0
    log_loss = 0.0
    for row in rows:
        brier += _brier(base, row["outcome"])
        log_loss += _log_loss(base, row["outcome"])
    return {
        "brier": round(brier / len(rows), 6),
        "log_loss": round(log_loss / len(rows), 6),
        "rows": len(rows),
    }


def _bootstrap_interval(values: list[float], samples: int = BOOTSTRAP_SAMPLES) -> dict[str, float]:
    if not values:
        return {"mean": 0.0, "lower": 0.0, "upper": 0.0}
    rng = random.Random(BOOTSTRAP_SEED)
    means = []
    for _ in range(samples):
        draw = [values[rng.randrange(len(values))] for _ in range(len(values))]
        means.append(sum(draw) / len(draw))
    means.sort()
    return {
        "mean": round(sum(values) / len(values), 6),
        "lower": round(means[int(0.025 * (len(means) - 1))], 6),
        "upper": round(means[int(0.975 * (len(means) - 1))], 6),
    }


def _calibration_bands(rows: list[dict[str, Any]], c1: float, c2: float, beta: float) -> dict[str, Any]:
    bands = [[0.0, 0.0, 0] for _ in range(5)]
    for row in rows:
        home = _probabilities(beta, c1, c2, row["difference"] / DIFFERENCE_SCALE)["home"]
        index = min(4, int(home * 5))
        bands[index][0] += home
        bands[index][1] += 1.0 if row["outcome"] == "home" else 0.0
        bands[index][2] += 1
    detail = []
    out_of_band = []
    for index, (predicted_sum, observed_sum, count) in enumerate(bands):
        if count == 0:
            continue
        predicted = predicted_sum / count
        observed = observed_sum / count
        deviation = round(observed - predicted, 6)
        if abs(deviation) > CALIBRATION_BAND_TOLERANCE:
            out_of_band.append(deviation)
        detail.append({
            "band": index,
            "rows": count,
            "predicted_home": round(predicted, 6),
            "observed_home": round(observed, 6),
            "deviation": deviation,
        })
    # A pattern is a systematic shift (three or more bands the same way) or one
    # severe band, not a single noisy band.
    same_way = max(
        len([value for value in out_of_band if value > 0]),
        len([value for value in out_of_band if value < 0]),
    )
    pattern = same_way >= 3 or any(abs(value) > 2 * CALIBRATION_BAND_TOLERANCE for value in out_of_band)
    return {"pattern_detected": pattern, "bands": detail}


def _league_worse(rows: list[dict[str, Any]], c1: float, c2: float, beta: float) -> dict[str, Any]:
    by_league: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        league = row.get("competition_id")
        if league:
            by_league.setdefault(str(league), []).append(row)
    worse = []
    for league, league_rows in sorted(by_league.items()):
        if len(league_rows) < MINIMUM_LEAGUE_ROWS:
            continue
        base = _base_rates(league_rows)
        fitted = _metrics(league_rows, c1, c2, beta)["brier"]
        baseline = _base_metrics(league_rows, base)["brier"]
        if fitted - baseline > LEAGUE_WORSE_TOLERANCE:
            worse.append({
                "competition_id": league,
                "rows": len(league_rows),
                "fitted_brier": fitted,
                "base_brier": baseline,
            })
    return {"markedly_worse": worse}


def _bookmaker_gap(rows: list[dict[str, Any]], c1: float, c2: float, beta: float) -> dict[str, float] | None:
    pairs = [row for row in rows if isinstance(row.get("bookmaker"), Mapping)]
    if not pairs:
        return None
    fitted_brier = 0.0
    bookmaker_brier = 0.0
    for row in pairs:
        probabilities = _probabilities(beta, c1, c2, row["difference"] / DIFFERENCE_SCALE)
        fitted_brier += _brier(probabilities, row["outcome"])
        bookmaker_brier += _brier(row["bookmaker"], row["outcome"])
    count = len(pairs)
    return {
        "rows": count,
        "fitted_brier": round(fitted_brier / count, 6),
        "bookmaker_brier": round(bookmaker_brier / count, 6),
        "gap": round((fitted_brier - bookmaker_brier) / count, 6),
    }


def _acceptance(
    *,
    beta: float,
    fitted: Mapping[str, float],
    base: Mapping[str, float],
    interval: Mapping[str, float],
    calibration: Mapping[str, Any],
    leagues: Mapping[str, Any],
) -> dict[str, Any]:
    checks = {
        "beta_positive": beta > 0,
        "brier_beats_base": fitted["brier"] < base["brier"],
        "log_loss_lower": fitted["log_loss"] < base["log_loss"],
        "brier_interval_below_zero": interval["upper"] < 0,
        "no_calibration_band_pattern": not calibration["pattern_detected"],
        "no_league_markedly_worse": not leagues["markedly_worse"],
    }
    return {"passed": all(checks.values()), "checks": checks}


def default_mapping_configuration() -> dict[str, Any]:
    """Return the exact configuration recorded in a frozen stage mapping."""
    return {
        "minimum_training_rows": DEFAULT_MINIMUM_TRAINING_ROWS,
        "train_fraction": DEFAULT_TRAIN_FRACTION,
        "learning_rate": DEFAULT_LEARNING_RATE,
        "epochs": DEFAULT_EPOCHS,
        "l2": DEFAULT_L2,
        "bootstrap_samples": BOOTSTRAP_SAMPLES,
        "calibration_band_tolerance": CALIBRATION_BAND_TOLERANCE,
        "league_worse_tolerance": LEAGUE_WORSE_TOLERANCE,
        "minimum_league_rows": MINIMUM_LEAGUE_ROWS,
    }


def fit_ordered_mapping(
    rows: Iterable[Mapping[str, Any]],
    *,
    stage: str,
    train_fraction: float = DEFAULT_TRAIN_FRACTION,
    minimum_training_rows: int = DEFAULT_MINIMUM_TRAINING_ROWS,
) -> dict[str, Any]:
    """Fit one frozen ordered mapping for a stage from chronological rows."""
    if stage not in STAGES:
        raise OrderedMappingError(f"stage must be one of {STAGES}")
    if not 0.5 <= train_fraction < 1.0:
        raise OrderedMappingError("train_fraction must be in [0.5, 1.0)")
    materialised = list(rows)
    validate_temporal_integrity(materialised)
    normalised = _normalise_rows(materialised)
    normalised.sort(key=lambda row: (row["kickoff_at"], row["index"]))
    if len(normalised) < minimum_training_rows:
        raise InsufficientTrainingData(
            f"{len(normalised)} rows are below the {minimum_training_rows}-row gate"
        )
    split = int(len(normalised) * train_fraction)
    train = normalised[:split]
    validation = normalised[split:]
    if not train or not validation:
        raise InsufficientTrainingData("chronological split left an empty period")
    c1, c2, beta = _fit_parameters(train)
    fitted_metrics = _metrics(validation, c1, c2, beta)
    base_rates = _base_rates(train)
    base_metrics = _base_metrics(validation, base_rates)
    differences = []
    for row in validation:
        probabilities = _probabilities(beta, c1, c2, row["difference"] / DIFFERENCE_SCALE)
        differences.append(
            _brier(probabilities, row["outcome"]) - _brier(base_rates, row["outcome"])
        )
    interval = _bootstrap_interval(differences)
    calibration = _calibration_bands(validation, c1, c2, beta)
    leagues = _league_worse(validation, c1, c2, beta)
    bookmaker = _bookmaker_gap(validation, c1, c2, beta)
    acceptance = _acceptance(
        beta=beta,
        fitted=fitted_metrics,
        base=base_metrics,
        interval=interval,
        calibration=calibration,
        leagues=leagues,
    )
    mapping: dict[str, Any] = {
        "mapping_schema_version": MAPPING_SCHEMA_VERSION,
        "stage": stage,
        "stage_lead_hours": STAGE_LEAD_HOURS[stage],
        "fitted_at_utc": _utc_now(),
        "model": "ordered_logistic",
        "classes": list(CLASSES),
        "coefficients": {
            "beta": round(beta, 9),
            "c1": round(c1, 9),
            "c2": round(c2, 9),
        },
        "difference_scale": DIFFERENCE_SCALE,
        "configuration": {
            **default_mapping_configuration(),
            "minimum_training_rows": minimum_training_rows,
            "train_fraction": train_fraction,
        },
        "training": {
            "rows": len(normalised),
            "train_rows": len(train),
            "validation_rows": len(validation),
            "train_period": {
                "start": train[0]["kickoff_at"].isoformat(),
                "end": train[-1]["kickoff_at"].isoformat(),
            },
            "validation_period": {
                "start": validation[0]["kickoff_at"].isoformat(),
                "end": validation[-1]["kickoff_at"].isoformat(),
            },
            "base_rates": {name: round(base_rates[name], 6) for name in CLASSES},
            "metrics": {"fitted": fitted_metrics, "base": base_metrics},
            "brier_difference_interval": interval,
            "calibration": calibration,
            "leagues": leagues,
            "bookmaker_gap": bookmaker,
        },
        "acceptance": acceptance,
    }
    mapping["mapping_sha256"] = _sha256(_mapping_body(mapping))
    mapping["mapping_version"] = f"ordered-{stage}-{mapping['mapping_sha256'][:12]}"
    return mapping


def validate_ordered_mapping(mapping: Mapping[str, Any]) -> bool:
    if not isinstance(mapping, Mapping):
        raise OrderedMappingError("mapping must be an object")
    if mapping.get("mapping_schema_version") != MAPPING_SCHEMA_VERSION:
        raise OrderedMappingError("mapping schema version is not recognised")
    if mapping.get("stage") not in STAGES:
        raise OrderedMappingError(f"mapping stage must be one of {STAGES}")
    coefficients = mapping.get("coefficients")
    if not isinstance(coefficients, Mapping):
        raise OrderedMappingError("mapping coefficients are missing")
    beta = float(coefficients.get("beta", 0.0))
    c1 = float(coefficients.get("c1", 0.0))
    c2 = float(coefficients.get("c2", 0.0))
    if not math.isfinite(beta) or not math.isfinite(c1) or not math.isfinite(c2):
        raise OrderedMappingError("mapping coefficients must be finite")
    if not beta > 0:
        raise OrderedMappingError("mapping beta must be positive")
    if not c1 < c2:
        raise OrderedMappingError("mapping thresholds must satisfy c1 < c2")
    if mapping.get("mapping_sha256") != _sha256(_mapping_body(mapping)):
        raise OrderedMappingError("mapping_sha256 does not match the mapping body")
    for z in (-1.0, 0.0, 1.0):
        total = sum(_probabilities(beta, c1, c2, z).values())
        if abs(total - 1.0) > 1e-9:
            raise OrderedMappingError("mapping probabilities do not sum to one")
    if not mapping.get("acceptance", {}).get("passed"):
        raise OrderedMappingError("mapping did not pass its acceptance checks")
    return True


class OrderedProbabilityMapper:
    """Callable mapping wrapper that exposes its version and stage."""

    def __init__(self, mapping: Mapping[str, Any]):
        validate_ordered_mapping(mapping)
        coefficients = mapping["coefficients"]
        self.beta = float(coefficients["beta"])
        self.c1 = float(coefficients["c1"])
        self.c2 = float(coefficients["c2"])
        self.stage = mapping["stage"]
        self.mapping_version = mapping["mapping_version"]

    def __call__(self, payload: Mapping[str, Any]) -> dict[str, float]:
        difference = payload.get("component_difference") or {}
        value = difference.get("difference") if isinstance(difference, Mapping) else difference
        if value is None:
            raise OrderedMappingError("the payload has no component difference")
        z = float(value) / DIFFERENCE_SCALE
        probabilities = _probabilities(self.beta, self.c1, self.c2, z)
        total = sum(probabilities.values())
        return {name: round(probabilities[name] / total, 9) for name in CLASSES}


def build_ordered_mapper(mapping: Mapping[str, Any]) -> OrderedProbabilityMapper:
    return OrderedProbabilityMapper(mapping)


def save_ordered_mapping(mapping: Mapping[str, Any], path: str | Path) -> Path:
    validate_ordered_mapping(mapping)
    destination = Path(path)
    if destination.exists():
        raise OrderedMappingError(f"refusing to overwrite the frozen mapping at {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(mapping, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return destination


def load_ordered_mapping(path: str | Path) -> dict[str, Any]:
    mapping = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_ordered_mapping(mapping)
    return mapping


def stage_mapping_path(stage: str, directory: str | Path) -> Path:
    if stage not in STAGES:
        raise OrderedMappingError(f"stage must be one of {STAGES}")
    return Path(directory) / f"mapping_{stage}.json"


def mapping_matches_configuration(
    mapping: Mapping[str, Any], configuration: Mapping[str, Any]
) -> bool:
    return dict(mapping.get("configuration") or {}) == dict(configuration or {})


def stage_mapping_fitted(
    stage: str,
    directory: str | Path,
    configuration: Mapping[str, Any],
) -> bool:
    """True only when the running stage's frozen file hash and config both match."""
    path = stage_mapping_path(stage, directory)
    if not path.exists():
        return False
    try:
        mapping = load_ordered_mapping(path)
    except (OrderedMappingError, OSError, ValueError):
        return False
    return mapping.get("stage") == stage and mapping_matches_configuration(mapping, configuration)
