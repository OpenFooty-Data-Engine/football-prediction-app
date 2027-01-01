"""App-to-engine feed adapter for the frozen V1 evaluation contract.

Maps immutable prediction-stage records (app ``model_version`` ``"V1"``) onto the
engine evaluator's input rows, binding the frozen identifiers
(``openfooty-weighted-model-scoring-v1`` / ``openfooty-original-model-weights-v1``)
and setting the evaluator readiness flags strictly from the record's actual
evidence. Probabilities are copied verbatim from the stored stage — they are
never recomputed here — so the frozen V1 weights and probability mapping are
preserved by construction.

Rows that are reduced-basis, missing provenance, forecast at/after kickoff,
SCORES_ONLY/malformed-probability, or not the app ``"V1"`` model are rejected
with precise reasons; a run must never mix model versions.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from prediction_evidence_consumer import MODEL_VERSION as APP_MODEL_VERSION
from prediction_result_association import (
    MALFORMED_PROBABILITIES,
    SCORES_ONLY_STAGE,
    ResultAssociation,
)

ENGINE_MODEL_VERSION = "openfooty-weighted-model-scoring-v1"
ENGINE_WEIGHT_CONFIG_ID = "openfooty-original-model-weights-v1"
FEED_SCHEMA_VERSION = "app-model-1x2-feed-v1"
COMPLETED_STATUS = "full time"

UNSET_MODEL_VERSION = "UNSET_MODEL_VERSION"
REDUCED_BASIS_STAGE = "REDUCED_BASIS_STAGE"
MISSING_PROVENANCE = "MISSING_PROVENANCE"
FORECAST_AT_OR_AFTER_KICKOFF = "FORECAST_AT_OR_AFTER_KICKOFF"
NOT_WITHIN_WINDOW = "NOT_WITHIN_WINDOW"
MISSING_FIXTURE_IDENTITY = "MISSING_FIXTURE_IDENTITY"
FEATURE_AFTER_FORECAST = "FEATURE_AFTER_FORECAST"
FORECAST_AFTER_AS_OF = "FORECAST_AFTER_AS_OF"
RESULT_OBSERVED_AFTER_AS_OF = "RESULT_OBSERVED_AFTER_AS_OF"
MISSING_RESULT = "MISSING_RESULT"
MIXED_MODEL_VERSION = "MIXED_MODEL_VERSION"

OUTCOMES = ("home", "draw", "away")
SHA256_RE = re.compile(r"[0-9a-f]{64}")


class FeedAdapterError(ValueError):
    """A stage could not be adapted; carries every failing reason."""

    def __init__(self, reasons: Iterable[str]):
        self.reasons = list(reasons)
        super().__init__("; ".join(self.reasons))


def _utc(value: object) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw).astimezone(UTC)
    except (ValueError, TypeError):
        return None


def _utc_iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def _full_basis_reasons(stage: Mapping[str, Any]) -> list[str]:
    """Reasons a stage is not a full-basis V1 forecast, or [] when it is."""
    if str(stage.get("model_version") or "").strip() != APP_MODEL_VERSION:
        return [UNSET_MODEL_VERSION]
    difference = stage.get("component_difference") or {}
    reasons: list[str] = []
    if difference.get("missing_components"):
        reasons.append(REDUCED_BASIS_STAGE)
    try:
        if abs(float(difference.get("weight_total_used") or 0.0) - 1.0) >= 1e-9:
            reasons.append(REDUCED_BASIS_STAGE)
    except (TypeError, ValueError):
        reasons.append(REDUCED_BASIS_STAGE)
    if stage.get("weights_redistributed") or stage.get("missing_data_imputed"):
        reasons.append(REDUCED_BASIS_STAGE)
    return reasons


def _provenance_reasons(stage: Mapping[str, Any]) -> list[str]:
    digest = str(stage.get("feature_record_sha256") or "").lower()
    generated_at = str(stage.get("feature_record_generated_at_utc") or "").strip()
    if not SHA256_RE.fullmatch(digest) or not generated_at:
        return [MISSING_PROVENANCE]
    created = _utc(stage.get("predicted_at_utc"))
    generated = _utc(generated_at)
    if created is not None and generated is not None and generated > created:
        return [FEATURE_AFTER_FORECAST]
    return []


def _result_reasons(
    association: ResultAssociation,
    kickoff: datetime | None,
    as_of: datetime,
) -> list[str]:
    observed = _utc(association.result_observed_at_utc)
    reasons: list[str] = []
    if observed is None:
        reasons.append(MISSING_RESULT)
    else:
        if kickoff is not None and observed < kickoff:
            reasons.append(MISSING_RESULT)
        if observed > as_of:
            reasons.append(RESULT_OBSERVED_AFTER_AS_OF)
    if not SHA256_RE.fullmatch(str(association.result_record_hash or "").lower()):
        reasons.append(MISSING_RESULT)
    return reasons


def exclusion_reasons(
    stage: Mapping[str, Any],
    association: ResultAssociation,
    *,
    evaluation_start_utc: str,
    evaluation_end_utc: str,
    as_of_utc: str,
) -> list[str]:
    """Every adaptation reason for a stage/association pair (non-raising)."""
    reasons: list[str] = []
    fixture_id = str(stage.get("fixture_id") or "").strip()
    competition_id = str(stage.get("competition_id") or "").strip()
    season_id = str(stage.get("season_id") or "").strip()
    home_team_id = str(stage.get("home_team_id") or "").strip()
    away_team_id = str(stage.get("away_team_id") or "").strip()
    if not all((fixture_id, competition_id, season_id, home_team_id, away_team_id)):
        reasons.append(MISSING_FIXTURE_IDENTITY)

    basis = _full_basis_reasons(stage)
    if basis:
        reasons.extend(basis)
    provinces = _provenance_reasons(stage)
    if provinces:
        reasons.extend(provinces)

    kickoff = _utc(stage.get("kickoff_at_utc"))
    created = _utc(stage.get("predicted_at_utc"))
    start, end, as_of = _utc(evaluation_start_utc), _utc(evaluation_end_utc), _utc(as_of_utc)
    if kickoff is None or created is None or start is None or end is None or as_of is None:
        reasons.append(NOT_WITHIN_WINDOW)
    else:
        if not (start <= kickoff < end):
            reasons.append(NOT_WITHIN_WINDOW)
        if created >= kickoff:
            reasons.append(FORECAST_AT_OR_AFTER_KICKOFF)
        if created > as_of:
            reasons.append(FORECAST_AFTER_AS_OF)

    reasons.extend(_result_reasons(association, kickoff, as_of) if as_of is not None else [])

    probabilities = stage.get("probabilities")
    if not (
        isinstance(probabilities, dict)
        and set(probabilities) == set(OUTCOMES)
        and all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in probabilities.values())
    ) or abs(sum(float(probabilities[outcome]) for outcome in OUTCOMES) - 1.0) > 1e-6:
        reasons.append(MALFORMED_PROBABILITIES)

    status = str(stage.get("status") or "").upper().strip()
    if status in {"SCORES_ONLY", "BLOCKED"}:
        reasons.append(SCORES_ONLY_STAGE)

    return reasons


def adapt_stage_to_evaluation_row(
    stage: Mapping[str, Any],
    association: ResultAssociation,
    *,
    evaluation_start_utc: str,
    evaluation_end_utc: str,
    as_of_utc: str,
) -> dict[str, Any]:
    """Adapt one stage+association into an engine evaluator prediction row.

    Raises ``FeedAdapterError`` (with ``reasons``) when the pair cannot be
    admitted; the evaluator-readiness flags are set only when every requirement
    the engine actually checks is satisfied.
    """
    reasons = exclusion_reasons(
        stage,
        association,
        evaluation_start_utc=evaluation_start_utc,
        evaluation_end_utc=evaluation_end_utc,
        as_of_utc=as_of_utc,
    )
    if reasons:
        raise FeedAdapterError(reasons)

    kickoff = _utc_iso(_utc(stage.get("kickoff_at_utc")))
    created = _utc_iso(_utc(stage.get("predicted_at_utc")))
    feature_created = _utc_iso(_utc(stage.get("feature_record_generated_at_utc")))
    probabilities = dict(stage["probabilities"])
    actual = {
        "status": COMPLETED_STATUS,
        "home_goals": association.home_goals,
        "away_goals": association.away_goals,
        "result_observed_at_utc": association.result_observed_at_utc,
        "source_id": association.result_source_id,
        "source_url": association.result_source_url,
        "record_hash": association.result_record_hash,
    }
    return {
        "prediction_id": f"{association.fixture_id}:{association.stage}",
        "fixture_id": association.fixture_id,
        "competition_id": str(stage.get("competition_id") or "").strip(),
        "season_id": str(stage.get("season_id") or "").strip(),
        "home_team_id": str(stage.get("home_team_id") or "").strip(),
        "away_team_id": str(stage.get("away_team_id") or "").strip(),
        "kickoff_utc": kickoff,
        "prediction_created_at_utc": created,
        "feature_record_generated_at_utc": feature_created,
        "feature_record_sha256": str(stage.get("feature_record_sha256") or "").lower(),
        "feature_record_prediction_ready": True,
        "model_version": ENGINE_MODEL_VERSION,
        "weight_config_id": ENGINE_WEIGHT_CONFIG_ID,
        "probabilities": probabilities,
        "prediction_ready": True,
        "actual_result": actual,
        "feeding_mapping_version": str(stage.get("mapping_version") or "").strip(),
        "feed_schema_version": FEED_SCHEMA_VERSION,
        "stage_record_sha256": str(stage.get("record_sha256") or "").strip(),
        "availability_basis": _availability_basis(stage),
        "component_difference": deepcopy(stage.get("component_difference") or {}),
    }


def _availability_basis(stage: Mapping[str, Any]) -> str:
    flags = (stage.get("component_difference") or {}).get("availability_flags") or []
    if any("UNKNOWN" in str(flag) for flag in flags):
        return "unknown_both"
    if flags:
        return "evidence_as_reported"
    return "evidence_as_reported"


def _coerce_result_association(item: Any) -> ResultAssociation:
    """Accept either a ResultAssociation or a persisted association row dict."""
    if isinstance(item, ResultAssociation):
        return item
    if isinstance(item, Mapping):
        return ResultAssociation(**dict(item))
    raise TypeError("association must be a ResultAssociation or stored row dict")


def latest_version_associations(
    associations: Iterable[ResultAssociation],
) -> list[ResultAssociation]:
    """Keep only the latest result version per (fixture, stage)."""
    latest: dict[tuple[str, str], ResultAssociation] = {}
    for association in (_coerce_result_association(item) for item in associations):
        key = (association.fixture_id, association.stage)
        current = latest.get(key)
        if current is None or association.result_version > current.result_version:
            latest[key] = association
    return list(latest.values())


def build_feed_input(
    associations: Iterable[ResultAssociation],
    stages_by_key: Mapping[tuple[str, str], Mapping[str, Any]],
    *,
    evaluation_start_utc: str,
    evaluation_end_utc: str,
    as_of_utc: str,
) -> dict[str, Any]:
    """Build the engine evaluator's predictions JSON from stored associations.

    Returns ``{"predictions": [...], "exclusions": {fixture: [reasons]}}``.
    Only the latest result version per (fixture, stage) is emitted; a stage with
    no association is absent because no settled result exists (NO_RESULT).
    """
    predictions: list[dict[str, Any]] = []
    exclusions: dict[str, list[str]] = {}
    for association in latest_version_associations(associations):
        stage = stages_by_key.get((association.fixture_id, association.stage))
        if stage is None:
            exclusions.setdefault(association.fixture_id, []).append(MISSING_RESULT)
            continue
        reasons = exclusion_reasons(
            stage,
            association,
            evaluation_start_utc=evaluation_start_utc,
            evaluation_end_utc=evaluation_end_utc,
            as_of_utc=as_of_utc,
        )
        if reasons:
            existing = exclusions.setdefault(association.fixture_id, [])
            for reason in reasons:
                if reason not in existing:
                    existing.append(reason)
            continue
        predictions.append(
            adapt_stage_to_evaluation_row(
                stage,
                association,
                evaluation_start_utc=evaluation_start_utc,
                evaluation_end_utc=evaluation_end_utc,
                as_of_utc=as_of_utc,
            )
        )
    return {"predictions": predictions, "exclusions": exclusions}


def map_baseline_result(
    result: Mapping[str, Any],
    *,
    evaluation_start_utc: str,
) -> dict[str, Any]:
    """Map a settled result (strictly before evaluation start) for the engine.

    Mirrors the engine's baseline-result validation: kickoff and observation must
    both be strictly before ``evaluation_start_utc`` and the result must carry
    provenance with a SHA-256 record digest.
    """
    start = _utc(evaluation_start_utc)
    kickoff = _utc(result.get("kickoff_utc"))
    observed = _utc(result.get("result_observed_at_utc"))
    if start is None or kickoff is None or observed is None:
        raise FeedAdapterError([NOT_WITHIN_WINDOW])
    if kickoff >= start or observed >= start:
        raise FeedAdapterError([NOT_WITHIN_WINDOW])
    fixture_id = str(result.get("fixture_id") or "").strip()
    if not fixture_id:
        raise FeedAdapterError([MISSING_FIXTURE_IDENTITY])
    digest = str(result.get("record_hash") or "").lower()
    if not SHA256_RE.fullmatch(digest):
        raise FeedAdapterError([MISSING_RESULT])
    return {
        "fixture_id": fixture_id,
        "kickoff_utc": _utc_iso(kickoff),
        "status": COMPLETED_STATUS,
        "home_goals": int(result["home_goals"]),
        "away_goals": int(result["away_goals"]),
        "result_observed_at_utc": _utc_iso(observed),
        "source_id": str(result.get("source_id") or "").strip(),
        "source_url": str(result.get("source_url") or "").strip(),
        "record_hash": digest,
    }