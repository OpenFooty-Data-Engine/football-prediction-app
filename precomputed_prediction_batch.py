"""Fail-closed selection and batch orchestration for precomputed predictions.

This module is intentionally independent of collection and database I/O. A
caller supplies stored canonical fixture rows and a prediction callback that
must use the app's existing model/readiness implementation. Outputs are cache
records, never prediction-ledger or training records.
"""
from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping

TOP_EIGHT_COMPETITIONS = (
    "Premier League",
    "La Liga",
    "Serie A",
    "Bundesliga",
    "Ligue 1",
    "Championship",
    "Eredivisie",
    "MLS",
)
PRECOMPUTED_CACHE_SCHEMA = "openfooty-precomputed-prediction-v1"
DEFAULT_WINDOW_DAYS = 7
MAX_FIXTURE_AGE = timedelta(hours=24)


class PrecomputedPredictionError(ValueError):
    """A batch request violates the precomputation contract."""


def _utc(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def validate_competition_scope(competition_ids: Mapping[str, str]) -> dict[str, str]:
    """Require an exact, one-to-one mapping for the user-approved eight leagues."""
    if not isinstance(competition_ids, Mapping):
        raise PrecomputedPredictionError("competition_ids must be a name-to-canonical-ID mapping")
    if set(competition_ids) != set(TOP_EIGHT_COMPETITIONS):
        missing = sorted(set(TOP_EIGHT_COMPETITIONS) - set(competition_ids))
        extra = sorted(set(competition_ids) - set(TOP_EIGHT_COMPETITIONS))
        raise PrecomputedPredictionError(
            f"competition scope must contain exactly the approved eight; missing={missing}, extra={extra}"
        )
    values = [str(value).strip() for value in competition_ids.values()]
    if any(not value for value in values) or len(values) != len(set(values)):
        raise PrecomputedPredictionError("canonical competition IDs must be non-empty and unique")
    return {name: str(competition_ids[name]).strip() for name in TOP_EIGHT_COMPETITIONS}


def select_precompute_fixtures(
    fixtures: list[Mapping[str, Any]],
    *,
    competition_ids: Mapping[str, str],
    now: datetime | None = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Select exact canonical scheduled fixtures within the next seven days."""
    if isinstance(window_days, bool) or not isinstance(window_days, int) or window_days != 7:
        raise PrecomputedPredictionError("precomputation window is fixed at exactly seven days")
    scope = validate_competition_scope(competition_ids)
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise PrecomputedPredictionError("now must be timezone-aware")
    current = current.astimezone(timezone.utc)
    deadline = current + timedelta(days=7)
    id_to_name = {canonical_id: name for name, canonical_id in scope.items()}
    selected: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    seen: set[str] = set()

    for index, source in enumerate(fixtures):
        row = dict(source)
        fixture_id = str(row.get("fixture_id") or "").strip()
        if not fixture_id:
            excluded.append({"fixture_id": "", "reason": "canonical_fixture_id_missing"})
            continue
        if fixture_id in seen:
            excluded.append({"fixture_id": fixture_id, "reason": "duplicate_fixture_id"})
            continue
        seen.add(fixture_id)
        competition_id = str(row.get("league_id") or row.get("competition_id") or "").strip()
        if competition_id not in id_to_name:
            continue
        reason = None
        if row.get("identity_review_status") != "approved":
            reason = "fixture_identity_not_approved"
        elif row.get("schedule_confirmation_status") != "confirmed":
            reason = "schedule_not_confirmed"
        elif str(row.get("lifecycle_status") or "").casefold() != "scheduled":
            reason = "fixture_lifecycle_not_scheduled"
        elif not row.get("home_team_id") or not row.get("away_team_id") or row.get("home_team_id") == row.get("away_team_id"):
            reason = "canonical_participants_missing_or_invalid"
        kickoff = _utc(row.get("starting_at") or row.get("kickoff_at"))
        if reason is None and kickoff is None:
            reason = "kickoff_missing_or_timezone_invalid"
        elif reason is None and not (current < kickoff <= deadline):
            reason = "kickoff_outside_seven_day_window"
        fetched_at = _utc(row.get("source_fetched_at") or row.get("collected_at"))
        if reason is None and fetched_at is None:
            reason = "source_freshness_timestamp_missing"
        elif reason is None and (fetched_at > current or current - fetched_at > MAX_FIXTURE_AGE):
            reason = "source_schedule_stale_or_future_dated"
        if reason:
            excluded.append({"fixture_id": fixture_id, "reason": reason})
            continue
        row["competition_name"] = id_to_name[competition_id]
        row["kickoff_utc"] = kickoff.isoformat()
        selected.append(row)
    selected.sort(key=lambda row: (row["kickoff_utc"], row["fixture_id"]))
    return selected, excluded


def _valid_three_way(probabilities: Mapping[str, Any]) -> dict[str, float]:
    keys = ("home_win", "draw", "away_win")
    if not isinstance(probabilities, Mapping):
        raise PrecomputedPredictionError("prediction must contain three-way probabilities")
    if any(isinstance(probabilities.get(key), bool) for key in keys):
        raise PrecomputedPredictionError("three-way probabilities must be numeric, not Boolean")
    try:
        values = {key: float(probabilities[key]) for key in keys}
    except (KeyError, TypeError, ValueError) as error:
        raise PrecomputedPredictionError("prediction must contain three-way probabilities") from error
    if any(not math.isfinite(value) for value in values.values()):
        raise PrecomputedPredictionError("three-way probabilities must be finite numbers")
    if any(value < 0 or value > 1 for value in values.values()):
        raise PrecomputedPredictionError("three-way probabilities must be between zero and one")
    if abs(sum(values.values()) - 1.0) > 0.006:
        raise PrecomputedPredictionError("three-way probabilities must sum to 1.0")
    return values


def build_precomputed_prediction_batch(
    fixtures: list[Mapping[str, Any]],
    *,
    competition_ids: Mapping[str, str],
    predict_fixture: Callable[[Mapping[str, Any]], Mapping[str, Any]],
    model_version: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run the supplied local-model callback only for selected fixtures."""
    model = str(model_version or "").strip()
    if not model:
        raise PrecomputedPredictionError("model_version is required")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise PrecomputedPredictionError("now must be timezone-aware")
    current = current.astimezone(timezone.utc)
    selected, excluded = select_precompute_fixtures(
        fixtures, competition_ids=competition_ids, now=current
    )
    records: list[dict[str, Any]] = []
    prediction_failures: list[dict[str, str]] = []
    for fixture in selected:
        fixture_id = str(fixture["fixture_id"])
        try:
            result = predict_fixture(fixture)
            if not isinstance(result, Mapping):
                raise PrecomputedPredictionError("prediction callback returned a non-object")
            readiness = result.get("readiness")
            if not isinstance(readiness, Mapping):
                raise PrecomputedPredictionError("prediction readiness evidence is missing")
            if readiness.get("prediction_allowed") is not True:
                raise PrecomputedPredictionError("prediction readiness gate did not allow prediction")
            fixture_readiness = readiness.get("fixture")
            if not isinstance(fixture_readiness, Mapping) or fixture_readiness.get("verified") is not True:
                raise PrecomputedPredictionError("exact fixture readiness is not verified")
            probabilities = _valid_three_way(result.get("probabilities") or {})
            feature_snapshot = result.get("feature_snapshot")
            if not isinstance(feature_snapshot, Mapping) or not feature_snapshot:
                raise PrecomputedPredictionError("auditable feature snapshot is missing")
            record_key = hashlib.sha256(
                f"{fixture_id}|{model}".encode("utf-8")
            ).hexdigest()
            records.append({
                "cache_schema": PRECOMPUTED_CACHE_SCHEMA,
                "cache_key": record_key,
                "fixture_id": fixture_id,
                "competition_id": str(fixture.get("league_id") or fixture.get("competition_id")),
                "competition": fixture["competition_name"],
                "season_id": str(fixture.get("season_id") or ""),
                "home_team_id": str(fixture.get("home_team_id")),
                "away_team_id": str(fixture.get("away_team_id")),
                "home_team": str(fixture.get("home_team") or ""),
                "away_team": str(fixture.get("away_team") or ""),
                "kickoff_at": fixture["kickoff_utc"],
                "predicted_at": current.isoformat(),
                "model_version": model,
                "probabilities": probabilities,
                "readiness": dict(readiness),
                "feature_snapshot": dict(feature_snapshot),
                "cache_only": True,
                "prediction_ledger_write": False,
                "training_eligible": False,
            })
        except Exception as error:
            prediction_failures.append({
                "fixture_id": fixture_id,
                "reason": f"{type(error).__name__}:{str(error)[:240]}",
            })
    return {
        "contract_version": PRECOMPUTED_CACHE_SCHEMA,
        "generated_at_utc": current.isoformat(),
        "window_start_utc": current.isoformat(),
        "window_end_utc": (current + timedelta(days=7)).isoformat(),
        "competition_scope": validate_competition_scope(competition_ids),
        "model_version": model,
        "selected_fixture_count": len(selected),
        "prediction_count": len(records),
        "excluded_fixture_count": len(excluded),
        "prediction_failure_count": len(prediction_failures),
        "records": records,
        "excluded": excluded,
        "prediction_failures": prediction_failures,
        "side_effects": {
            "provider_requests": 0,
            "fixture_writes": 0,
            "prediction_ledger_writes": 0,
            "training_updates": 0,
            "model_weight_changes": 0,
        },
    }
