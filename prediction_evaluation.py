"""Prediction ledger and leakage-safe model/Opta evaluation.

This module scores saved pre-match forecasts against verified final results.
It does not train the model, tune weights, or feed benchmark probabilities
back into the prediction engine.
"""
from __future__ import annotations

import json
import os
import uuid
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from math import isfinite, log
from typing import Any

OUTCOMES = ("home", "draw", "away")
PROBABILITY_FIELDS = ("home_win", "draw", "away_win")
BINARY_MARKET_FIELDS = ("over_1_5", "over_2_5", "btts_yes")

ALLOWED_IDENTITY_KEYS = [
    "canonical_fixture_id", "source_id", "source_fixture_id", 
    "canonical_home_team_id", "canonical_away_team_id", 
    "competition_id", "season_id", "kickoff_at_utc"
]

def _valid_binary_probability(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        probability = float(value)
    except (TypeError, ValueError):
        return None
    if not isfinite(probability) or not 0.0 <= probability <= 100.0:
        return None
    return probability / 100.0


def _score_binary_market(
    records: Iterable[Mapping[str, Any]],
    field: str,
    target,
) -> dict[str, Any]:
    briers, log_losses, correct, confidences = [], [], [], []
    for row in records:
        score = _verified_actual_score(row)
        probability = _valid_binary_probability(row.get(field))
        if score is None or probability is None:
            continue
        actual = 1.0 if target(*score) else 0.0
        predicted = 1.0 if probability >= 0.5 else 0.0
        briers.append((probability - actual) ** 2)
        selected_probability = probability if actual == 1.0 else 1.0 - probability
        log_losses.append(-log(max(selected_probability, 1e-15)))
        correct.append(predicted == actual)
        confidences.append(max(probability, 1.0 - probability))
    count = len(briers)
    return {
        "matches": count,
        "accuracy_pct": round(sum(correct) / count * 100.0, 2) if count else None,
        "brier": round(sum(briers) / count, 5) if count else None,
        "log_loss": round(sum(log_losses) / count, 5) if count else None,
        "mean_binary_confidence_pct": round(sum(confidences) / count * 100.0, 2) if count else None,
    }


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def _valid_probabilities(values: Mapping[str, Any]) -> dict[str, float] | None:
    if not isinstance(values, Mapping):
        return None
    if any(isinstance(values.get(key), bool) for key in PROBABILITY_FIELDS):
        return None
    try:
        result = {key: float(values[key]) for key in PROBABILITY_FIELDS}
    except (KeyError, TypeError, ValueError):
        return None
    if any(not isfinite(value) or value < 0 or value > 100 for value in result.values()):
        return None
    if abs(sum(result.values()) - 100.0) > 0.6:
        return None
    return {key: value / 100.0 for key, value in result.items()}


def outcome_from_score(home_goals: Any, away_goals: Any) -> str | None:
    if isinstance(home_goals, bool) or isinstance(away_goals, bool):
        return None
    try:
        home_float, away_float = float(home_goals), float(away_goals)
        if not isfinite(home_float) or not isfinite(away_float):
            return None
        if not home_float.is_integer() or not away_float.is_integer():
            return None
        home, away = int(home_float), int(away_float)
    except (TypeError, ValueError):
        return None
    if home < 0 or away < 0:
        return None
    return "home" if home > away else "away" if home < away else "draw"


def build_availability_snapshot(
    *,
    home_profile: Mapping[str, Any],
    away_profile: Mapping[str, Any],
    fixture_id: str | int | None,
    season_id: int | str,
    home_team_id: int | str,
    away_team_id: int | str,
    captured_at: str | None = None,
) -> dict[str, Any] | None:
    """Capture the exact Sportmonks availability evidence used for a fixture.

    A team is complete only when its roster, team-season identity, fixture
    identity, sidelined feed and scored player assessment all pass validation.
    Partial evidence is retained for audit but cannot count as a complete
    pre-kickoff snapshot.
    """
    if fixture_id in (None, ""):
        return None
    captured = captured_at or datetime.now(UTC).isoformat()
    teams: dict[str, dict[str, Any]] = {}
    players: list[dict[str, Any]] = []
    complete_teams = 0

    for side, profile, expected_team_id in (
        ("home", home_profile, home_team_id),
        ("away", away_profile, away_team_id),
    ):
        profile = profile if isinstance(profile, Mapping) else {}
        evidence = profile.get("availability")
        assessment = profile.get("player_availability_assessment") if isinstance(profile, Mapping) else None
        evidence = evidence if isinstance(evidence, Mapping) else {}
        assessment = assessment if isinstance(assessment, Mapping) else {}
        squad_players = evidence.get("squad_players")
        valid_identity = (
            str(evidence.get("fixture_id") or "") == str(fixture_id)
            and str(evidence.get("team_id") or "") == str(expected_team_id)
            and str(evidence.get("season_id") or "") == str(season_id)
        )
        try:
            availability_score = float(assessment.get("score"))
        except (TypeError, ValueError):
            availability_score = None
        valid_roster = (
            evidence.get("roster_complete") is True
            and evidence.get("sidelined_feed_available") is True
            and isinstance(squad_players, list)
            and bool(squad_players)
            and assessment.get("status") == "scored"
            and availability_score is not None
            and isfinite(availability_score)
            and 0 <= availability_score <= 100
        )
        seen_player_ids: set[str] = set()
        normalized_players: list[dict[str, Any]] = []
        if isinstance(squad_players, list):
            for player in squad_players:
                if not isinstance(player, Mapping):
                    valid_roster = False
                    break
                player_id = str(player.get("player_id") or "").strip()
                status = str(player.get("status") or "").casefold()
                try:
                    importance = float(player.get("importance"))
                except (TypeError, ValueError):
                    valid_roster = False
                    break
                if (
                    not player_id or player_id in seen_player_ids
                    or status not in {"available", "unavailable"}
                    or not isfinite(importance) or not 0 <= importance <= 100
                ):
                    valid_roster = False
                    break
                seen_player_ids.add(player_id)
                normalized_players.append({
                    "player_id": player_id,
                    "player_name": player.get("player_name"),
                    "status": status,
                    "importance": round(importance, 2),
                    "minutes_played": player.get("minutes_played"),
                    "minutes_evidence_method": player.get("minutes_evidence_method"),
                })
        complete = bool(valid_identity and valid_roster)
        if complete:
            complete_teams += 1
            for player in normalized_players:
                players.append({
                    **player,
                    "side": side,
                    "team_id": str(expected_team_id),
                    "team_name": str(profile.get("name") or profile.get("team_name") or side),
                })
        teams[side] = {
            "team_id": str(expected_team_id),
            "team_name": str(profile.get("name") or profile.get("team_name") or side),
            "fixture_id": str(evidence.get("fixture_id") or ""),
            "season_id": str(evidence.get("season_id") or ""),
            "roster_complete": complete,
            "sidelined_feed_available": evidence.get("sidelined_feed_available") is True,
            "availability_score": assessment.get("score") if complete else None,
            "players": normalized_players if complete else [],
            "reported_sidelined_count": evidence.get("reported_sidelined_count"),
            "reason": (
                evidence.get("reason") if valid_identity and not valid_roster
                else "Fixture, team or season identity did not match the selected prediction."
                if not valid_identity else None
            ),
        }

    status = "complete" if complete_teams == 2 else "partial" if complete_teams == 1 else "unknown"
    return {
        "source": "sportmonks",
        "captured_at": captured,
        "fixture_id": str(fixture_id),
        "season_id": str(season_id),
        "status": status,
        "complete_teams": complete_teams,
        "teams": teams,
        "players": players,
    }


def build_prediction_record(
    *,
    competition: str,
    country: str | None,
    season: int | str,
    home_team: str,
    away_team: str,
    probabilities: Mapping[str, Any],
    predicted_at: str | None = None,
    kickoff_at: str | None = None,
    fixture_id: str | int | None = None,
    fixture_provider: str | None = None,
    league_id: str | int | None = None,
    season_id: str | int | None = None,
    home_team_id: str | int | None = None,
    away_team_id: str | int | None = None,
    opta_probabilities: Mapping[str, Any] | None = None,
    opta_source_url: str | None = None,
    opta_captured_at: str | None = None,
    player_snapshot: Mapping[str, Any] | None = None,
    availability_snapshot: Mapping[str, Any] | None = None,
    feature_snapshot: Mapping[str, Any] | None = None,
    readiness_decision: Mapping[str, Any] | None = None,
    component_readiness: Mapping[str, Any] | None = None,
    fixture_identity: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a portable, auditable prediction row."""
    model = _valid_probabilities(probabilities)
    if model is None:
        raise ValueError("Model probabilities must be valid and sum to 100%.")
    created = predicted_at or datetime.now(UTC).isoformat()
    kickoff = _parse_datetime(kickoff_at)
    created_dt = _parse_datetime(created)
    opta = _valid_probabilities(opta_probabilities or {}) if opta_probabilities else None
    snapshot = dict(player_snapshot or {})
    snapshot_at = _parse_datetime(snapshot.get("fetched_at"))
    availability = dict(availability_snapshot or {})
    features = dict(feature_snapshot or {})
    feature_snapshot_json = json.dumps(features, ensure_ascii=False, separators=(",", ":"), allow_nan=False) if features else ""
    readiness = dict(readiness_decision) if isinstance(readiness_decision, Mapping) else {}
    readiness_components = dict(component_readiness) if isinstance(component_readiness, Mapping) else {}
    readiness_decision_json = (
        json.dumps(readiness, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if readiness else ""
    )
    component_readiness_json = (
        json.dumps(readiness_components, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if readiness_components else ""
    )
    availability_at = _parse_datetime(availability.get("captured_at"))
    availability_teams = availability.get("teams")
    availability_teams = availability_teams if isinstance(availability_teams, Mapping) else {}
    availability_complete = (
        availability.get("status") == "complete"
        and availability.get("complete_teams") == 2
        and all(
            isinstance(availability_teams.get(side), Mapping)
            and availability_teams[side].get("roster_complete") is True
            for side in ("home", "away")
        )
    )

    # --- Fixture Identity Validation and Status Determination ---
    identity_status = "not_supplied"
    normalized_identity = {}
    
    if fixture_identity and isinstance(fixture_identity, Mapping):
        # 1. Filter to allowed keys and ensure all are present
        filtered_identity = {k: fixture_identity[k] for k in ALLOWED_IDENTITY_KEYS if k in fixture_identity}
        
        # Sanitize: only keep allowed keys with non-empty stripped string values
        sanitized_identity = {}
        for k, v in filtered_identity.items():
            if isinstance(v, str) and v.strip():
                sanitized_identity[k] = v.strip()
            elif v is not None and not isinstance(v, str): # Allow non-string types if they are not empty/None, but requirement implies string for identity keys
                 sanitized_identity[k] = v
        
        normalized_identity = sanitized_identity

        # Check if all 8 keys are present after sanitization/filtering
        if len(normalized_identity) != len(ALLOWED_IDENTITY_KEYS):
            identity_status = "partial" # Missing required keys or sanitized to empty
        else:
            # 2. Check cross-field requirements
            source_id_present = bool(normalized_identity.get("source_id"))
            source_fixture_id_present = bool(normalized_identity.get("source_fixture_id"))
            home_id_present = bool(normalized_identity.get("canonical_home_team_id"))
            away_id_present = bool(normalized_identity.get("canonical_away_team_id"))

            source_ids_ok = (source_id_present and source_fixture_id_present) or (not source_id_present and not source_fixture_id_present)
            canonical_ids_ok = (home_id_present and away_id_present) or (not home_id_present and not away_id_present)

            if not source_ids_ok or not canonical_ids_ok:
                identity_status = "partial"
            else:
                # 3. Check kickoff time consistency
                kickoff_utc_str = normalized_identity.get("kickoff_at_utc")
                existing_kickoff = _parse_datetime(kickoff_at)
                
                if kickoff_utc_str and existing_kickoff:
                    identity_kickoff = _parse_datetime(kickoff_utc_str)
                    if identity_kickoff and existing_kickoff and identity_kickoff != existing_kickoff:
                        identity_status = "partial" # Inconsistent time
                    else:
                        identity_status = "complete"
                elif kickoff_utc_str and not existing_kickoff:
                    identity_status = "partial" # Missing existing kickoff_at
                elif not kickoff_utc_str and existing_kickoff:
                    identity_status = "partial" # Missing identity kickoff_at_utc
                else:
                    # Both missing or both present and consistent (if both None, it's not 'complete' by requirement, but we treat it as complete if no conflict)
                    identity_status = "complete"
                
                # Final check: if status is 'complete', ensure all 8 keys are present and non-empty after sanitization
                if identity_status == "complete" and len(normalized_identity) != len(ALLOWED_IDENTITY_KEYS):
                    identity_status = "partial"

    # Final status refinement based on requirements
    if identity_status == "not_supplied":
        identity_status = "not_supplied"
    elif identity_status == "partial":
        # If partial, we keep it partial, even if some checks passed
        pass
    elif identity_status == "complete":
        # If complete, we use it as is
        pass

    # Ensure all required keys are present in the final envelope if status is not 'not_supplied'
    if identity_status != "not_supplied":
        final_identity = {}
        for key in ALLOWED_IDENTITY_KEYS:
            # Use sanitized value if present, otherwise empty string as per requirement for JSON envelope
            final_identity[key] = normalized_identity.get(key, "")
        normalized_identity = final_identity

    # Serialize versioned envelope
    identity_envelope_data = {
        "schema_version": 1,
        "identity": normalized_identity
    }
    fixture_identity_json = json.dumps(identity_envelope_data, ensure_ascii=False, separators=(",", ":"))

    # --- End Identity Validation ---

    return {
        "record_id": uuid.uuid4().hex,
        "predicted_at": created,
        "kickoff_at": kickoff_at or "",
        "prediction_before_kickoff": bool(kickoff and created_dt and created_dt < kickoff),
        "competition": competition,
        "country": country or "",
        "season": str(season),
        "home_team": home_team,
        "away_team": away_team,
        "fixture_id": str(fixture_id or ""),
        "fixture_provider": fixture_provider or "",
        "league_id": str(league_id or ""),
        "season_id": str(season_id or ""),
        "home_team_id": str(home_team_id or ""),
        "away_team_id": str(away_team_id or ""),
        "model_version": "weighted-football-model-v1",
        "model_recency_policy": "latest_5_60pct_previous_5_40pct",
        "prediction_action_enabled": readiness.get("prediction_action_enabled") is True,
        "prediction_readiness_decision_json": readiness_decision_json,
        "prediction_component_readiness_json": component_readiness_json,
        "feature_snapshot_schema_version": str(features.get("schema_version") or "") if features else "",
        "feature_snapshot_at": str(features.get("captured_at") or created) if features else "",
        "feature_snapshot_before_kickoff": bool(
            features and kickoff and created_dt and created_dt < kickoff
            and _parse_datetime(features.get("captured_at") or created) is not None
            and _parse_datetime(features.get("captured_at") or created) <= created_dt
            and _parse_datetime(features.get("captured_at") or created) < kickoff
        ),
        "feature_snapshot_json": feature_snapshot_json,
        "model_home_win": round(model["home_win"] * 100, 4),
        "model_draw": round(model["draw"] * 100, 4),
        "model_away_win": round(model["away_win"] * 100, 4),
        "model_over_1_5": (
            round(_valid_binary_probability(probabilities.get("over_1_5")) * 100, 4)
            if _valid_binary_probability(probabilities.get("over_1_5")) is not None else ""
        ),
        "model_over_2_5": (
            round(_valid_binary_probability(probabilities.get("over_2_5")) * 100, 4)
            if _valid_binary_probability(probabilities.get("over_2_5")) is not None else ""
        ),
        "model_btts_yes": (
            round(_valid_binary_probability(probabilities.get("btts_yes")) * 100, 4)
            if _valid_binary_probability(probabilities.get("btts_yes")) is not None else ""
        ),
        "opta_home_win": round(opta["home_win"] * 100, 4) if opta else "",
        "opta_draw": round(opta["draw"] * 100, 4) if opta else "",
        "opta_away_win": round(opta["away_win"] * 100, 4) if opta else "",
        "opta_source_url": opta_source_url or "",
        "opta_captured_at": opta_captured_at or "",
        "player_snapshot_at": snapshot.get("fetched_at") or "",
        "player_snapshot_before_kickoff": bool(
            kickoff and snapshot_at and snapshot_at < kickoff
            and bool(snapshot.get("players"))
        ),
        "team_snapshot_before_kickoff": bool(
            kickoff and snapshot_at and snapshot_at < kickoff
            and any(team.get("season_statistics") for team in
                    (snapshot.get("teams") or {}).values())
        ),
        "player_snapshot_availability": snapshot.get("availability", "unknown"),
        "player_records_count": len(snapshot.get("players") or []),
        "player_unknown_count": len(snapshot.get("unknown_players") or []),
        "player_snapshot_players_json": json.dumps(snapshot.get("players") or [], ensure_ascii=False, separators=(",", ":")),
        "player_snapshot_teams_json": json.dumps(snapshot.get("teams") or {}, ensure_ascii=False, separators=(",", ":")),
        "availability_snapshot_at": availability.get("captured_at") or "",
        "availability_snapshot_before_kickoff": bool(
            kickoff and availability_at and availability_at < kickoff and availability_complete
        ),
        "availability_snapshot_status": availability.get("status", "unknown"),
        "availability_snapshot_players_count": len(availability.get("players") or []),
        "availability_snapshot_json": json.dumps(availability, ensure_ascii=False, separators=(",", ":")),
        "actual_home_goals": "",
        "actual_away_goals": "",
        "actual_result": "",
        "fixture_identity_json": fixture_identity_json,
        "fixture_identity_status": identity_status,
        "fixture_identity_schema_version": "openfooty-fixture-identity-v1",
    }


def _score_records(records: Iterable[Mapping[str, Any]], prefix: str) -> dict[str, Any]:
    briers, log_losses, correct, confidences, confidence_hits = [], [], [], [], []
    evaluated = 0
    for row in records:
        actual = outcome_from_score(row.get("actual_home_goals"), row.get("actual_away_goals"))
        probs = _valid_probabilities({
            "home_win": row.get(f"{prefix}_home_win"),
            "draw": row.get(f"{prefix}_draw"),
            "away_win": row.get(f"{prefix}_away_win"),
        })
        if actual is None or probs is None:
            continue
        evaluated += 1
        actual_vector = {name: 1.0 if name == actual else 0.0 for name in OUTCOMES}
        p = [probs["home_win"], probs["draw"], probs["away_win"]]
        y = [actual_vector[name] for name in OUTCOMES]
        briers.append(sum((pi - yi) ** 2 for pi, yi in zip(p, y)))
        actual_probability = probs["home_win"] if actual == "home" else probs["draw"] if actual == "draw" else probs["away_win"]
        log_losses.append(-log(max(actual_probability, 1e-15)))
        picked_key = max(probs, key=probs.get)
        picked = {"home_win": "home", "draw": "draw", "away_win": "away"}[picked_key]
        confidence = probs[picked_key]
        confidences.append(confidence)
        confidence_hits.append(1.0 if picked == actual else 0.0)
        correct.append(picked == actual)
    return {
        "matches": evaluated,
        "accuracy_pct": round(sum(correct) / evaluated * 100, 2) if evaluated else None,
        "multiclass_brier": round(sum(briers) / evaluated, 5) if evaluated else None,
        "log_loss": round(sum(log_losses) / evaluated, 5) if evaluated else None,
        "mean_top_outcome_confidence_pct": round(sum(confidences) / evaluated * 100.0, 2) if evaluated else None,
        "top_outcome_hit_rate_pct": round(sum(confidence_hits) / evaluated * 100.0, 2) if evaluated else None,
    }


# Historical ledger labels, not clients. Retained so retained rows still score.
FREE_FIXTURE_RESULT_PROVIDERS = frozenset({
    "openligadb", "openfootball", "open_matchday", "livescore_football", "bzzoiro",
    "highlightly", "api_ninjas", "espn",
})
OPENFOOTY_RESULT_VERIFICATION = (
    "exact_openfooty_fixture_team_competition_season_and_90_minute_score"
)


def _is_canonical_uuid(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    try:
        return str(uuid.UUID(text)) == text.lower()
    except (ValueError, AttributeError):
        return False


def _is_utc_timestamp(value: Any) -> bool:
    if not value:
        return False
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return False
    return bool(
        parsed.tzinfo is not None
        and parsed.utcoffset() is not None
        and parsed.utcoffset().total_seconds() == 0
    )


def _verified_actual_score(row: Mapping[str, Any]) -> tuple[int, int] | None:
    """Accept only exact provider-specific result verification trails."""
    provider = str(row.get("fixture_provider") or "").strip().casefold()
    result_provider = str(row.get("actual_result_provider") or "").strip().casefold()
    fixture_id = str(row.get("fixture_id") or "").strip()
    verified_fixture_id = str(row.get("actual_result_fixture_id") or "").strip()
    verification = str(row.get("actual_result_verification") or "")

    if provider == "sportmonks":
        if verification != "exact_fixture_team_competition_season_and_score":
            return None
        if result_provider != "sportmonks" or not fixture_id or verified_fixture_id != fixture_id:
            return None
    elif provider in FREE_FIXTURE_RESULT_PROVIDERS:
        if verification != "exact_provider_fixture_team_competition_season_and_90_minute_score":
            return None
        if result_provider != provider or not fixture_id or not verified_fixture_id:
            return None
        if fixture_id != f"{provider}:{verified_fixture_id}":
            return None
    elif provider == "openfooty":
        if result_provider != "openfooty":
            return None
        if verification != OPENFOOTY_RESULT_VERIFICATION:
            return None
        if not _is_canonical_uuid(fixture_id) or verified_fixture_id != fixture_id:
            return None
        if not str(row.get("actual_result_evidence_id") or "").strip():
            return None
        if not _is_utc_timestamp(row.get("actual_result_verified_at")):
            return None
        if not _is_utc_timestamp(row.get("actual_result_recorded_at")):
            return None
        for canonical, result in (
            ("league_id", "actual_result_competition_id"),
            ("season_id", "actual_result_season_id"),
            ("home_team_id", "actual_result_home_team_id"),
            ("away_team_id", "actual_result_away_team_id"),
        ):
            if not str(row.get(canonical) or "").strip():
                return None
            if str(row.get(canonical)) != str(row.get(result)):
                return None
    else:
        return None

    if _parse_datetime(row.get("actual_result_verified_at")) is None:
        return None
    if outcome_from_score(row.get("actual_home_goals"), row.get("actual_away_goals")) is None:
        return None
    try:
        return int(row["actual_home_goals"]), int(row["actual_away_goals"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def _forecast_stage(row: Mapping[str, Any]) -> str:
    return str(row.get("stage") or row.get("forecast_stage") or "unspecified").strip() or "unspecified"


def _is_superseded(row: Mapping[str, Any]) -> bool:
    return bool(
        str(row.get("superseded_by_record_id") or "").strip()
        or str(row.get("superseded_at_utc") or "").strip()
    )


def _is_before_kickoff(row: Mapping[str, Any], timestamp_field: str) -> bool:
    kickoff = _parse_datetime(row.get("kickoff_at"))
    observed = _parse_datetime(row.get(timestamp_field))
    return bool(kickoff and observed and observed < kickoff)


def _fixture_identity(row: Mapping[str, Any]) -> str | None:
    kickoff = _parse_datetime(row.get("kickoff_at"))
    if kickoff is None:
        return None
    provider = str(row.get("fixture_provider") or "").strip().casefold()
    fixture_id = str(row.get("fixture_id") or "").strip()
    if provider == "openfooty":
        return fixture_id if _is_canonical_uuid(fixture_id) else None
    canonical_parts = tuple(
        str(row.get(key) or "").strip()
        for key in ("league_id", "season_id", "home_team_id", "away_team_id")
    )
    if all(canonical_parts):
        return "canonical:" + "|".join((*canonical_parts, kickoff.isoformat()))
    if provider and fixture_id:
        return f"id:{provider}:{fixture_id}"
    parts = (
        str(row.get("competition") or "").strip().casefold(),
        str(row.get("country") or "").strip().casefold(),
        str(row.get("season") or "").strip(),
        str(row.get("home_team") or "").strip().casefold(),
        str(row.get("away_team") or "").strip().casefold(),
        kickoff.isoformat(),
    )
    if not all(parts):
        return None
    return "fixture:" + "|".join(parts)


def _json_player_records(row: Mapping[str, Any]) -> bool:
    try:
        value = json.loads(row.get("player_snapshot_players_json") or "[]")
    except (TypeError, ValueError):
        return False
    return isinstance(value, list) and bool(value)


def _json_team_season_records(row: Mapping[str, Any]) -> bool:
    try:
        value = json.loads(row.get("player_snapshot_teams_json") or "{}")
    except (TypeError, ValueError):
        return False
    return isinstance(value, dict) and any(
        isinstance(team, dict) and bool(team.get("season_statistics"))
        for team in value.values()
    )


def _json_complete_availability_snapshot(row: Mapping[str, Any]) -> bool:
    try:
        value = json.loads(row.get("availability_snapshot_json") or "{}")
    except (TypeError, ValueError):
        return False
    teams = value.get("teams") if isinstance(value, dict) else None
    return bool(
        isinstance(value, dict)
        and value.get("status") == "complete"
        and value.get("complete_teams") == 2
        and isinstance(teams, dict)
        and all(
            isinstance(teams.get(side), dict)
            and teams[side].get("roster_complete") is True
            and bool(teams[side].get("players"))
            for side in ("home", "away")
        )
    )


def _top_outcome_calibration(
    records: Iterable[Mapping[str, Any]],
    prefix: str = "model",
) -> dict[str, Any]:
    """Summarize top-outcome confidence against observed hit rate by bucket."""
    boundaries = ((0, 40), (40, 50), (50, 60), (60, 70), (70, 80), (80, 90), (90, 100.0001))
    buckets = [
        {"lower": lower, "upper": upper, "confidences": [], "hits": []}
        for lower, upper in boundaries
    ]
    total = 0
    for row in records:
        actual = outcome_from_score(row.get("actual_home_goals"), row.get("actual_away_goals"))
        probabilities = _valid_probabilities({
            "home_win": row.get(f"{prefix}_home_win"),
            "draw": row.get(f"{prefix}_draw"),
            "away_win": row.get(f"{prefix}_away_win"),
        })
        if actual is None or probabilities is None:
            continue
        predicted_key = max(probabilities, key=probabilities.get)
        predicted_outcome = {
            "home_win": "home", "draw": "draw", "away_win": "away"
        }[predicted_key]
        confidence_pct = probabilities[predicted_key] * 100.0
        for bucket in buckets:
            if bucket["lower"] <= confidence_pct < bucket["upper"]:
                bucket["confidences"].append(confidence_pct)
                bucket["hits"].append(1.0 if predicted_outcome == actual else 0.0)
                total += 1
                break

    rows = []
    for bucket in buckets:
        count = len(bucket["confidences"])
        lower, upper = bucket["lower"], bucket["upper"]
        label = f"{lower}–{int(upper)}%" if upper < 100 else "90–100%"
        mean_confidence = (
            round(sum(bucket["confidences"]) / count, 2) if count else None
        )
        hit_rate = (
            round(sum(bucket["hits"]) / count * 100.0, 2) if count else None
        )
        rows.append({
            "confidence_bucket": label,
            "matches": count,
            "mean_confidence_pct": mean_confidence,
            "observed_hit_rate_pct": hit_rate,
            "absolute_calibration_gap_pct": (
                round(abs(mean_confidence - hit_rate), 2)
                if mean_confidence is not None and hit_rate is not None else None
            ),
            "sample_status": "sparse" if 0 < count < 20 else "populated" if count >= 20 else "empty",
        })
    return {
        "method": "top predicted outcome confidence compared with observed hit rate",
        "matches": total,
        "bins": rows,
        "note": (
            "Descriptive reliability view only. Empty or sparse bins do not establish "
            "calibration; accumulate more independently verified completed fixtures "
            "before drawing calibration conclusions."
        ),
    }


MINIMUM_DESCRIPTIVE_EVALUATION_FIXTURES = 30
MIN_COMPETITION_SAMPLE = 30


def _evaluation_sample_assessment(verified_fixture_count: int) -> dict[str, Any]:
    """Label evaluation evidence without implying that a small sample validates the model."""
    count = max(0, int(verified_fixture_count))
    if count == 0:
        status = "no_verified_results"
        message = "No independently verified completed pre-kickoff fixtures are available; model performance is not yet measurable."
    elif count < MINIMUM_DESCRIPTIVE_EVALUATION_FIXTURES:
        status = "insufficient_sample"
        message = (
            f"Only {count} unique verified fixture(s) are available. Treat accuracy, "
            "Brier score and log loss as highly provisional; do not claim model "
            "accuracy or calibration from this sample."
        )
    else:
        status = "descriptive_sample"
        message = (
            f"{count} unique verified fixtures are available. Metrics are descriptive "
            "monitoring evidence only; this threshold does not establish calibration, "
            "generalization or predictive reliability."
        )
    return {
        "status": status,
        "verified_unique_fixtures": count,
        "minimum_descriptive_fixtures": MINIMUM_DESCRIPTIVE_EVALUATION_FIXTURES,
        "message": message,
    }


def _competition_metrics(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Return metrics only when the competition sample clears the minimum."""
    metrics = _score_records(rows, "model")
    matches = int(metrics.get("matches") or 0)
    if matches < MIN_COMPETITION_SAMPLE:
        return {
            "matches": matches,
            "sample_status": "insufficient_sample",
            "minimum_matches": MIN_COMPETITION_SAMPLE,
            "accuracy_pct": None,
            "multiclass_brier": None,
            "log_loss": None,
            "mean_top_outcome_confidence_pct": None,
            "top_outcome_hit_rate_pct": None,
        }
    return {**metrics, "sample_status": "eligible", "minimum_matches": MIN_COMPETITION_SAMPLE}


def _error_attribution(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Group incorrect forecasts by the evidence-backed taxonomy category."""
    from prediction_error_taxonomy import classify_prediction_error

    groups: dict[str, dict[str, Any]] = {}
    incorrect = 0
    for row in rows:
        probabilities = _valid_probabilities({
            "home_win": row.get("model_home_win"),
            "draw": row.get("model_draw"),
            "away_win": row.get("model_away_win"),
        })
        actual = outcome_from_score(
            row.get("actual_home_goals"), row.get("actual_away_goals")
        )
        if probabilities is None or actual is None:
            continue
        predicted = max(probabilities, key=probabilities.get)
        if {"home_win": "home", "draw": "draw", "away_win": "away"}[predicted] == actual:
            continue
        try:
            home_goals = int(row.get("actual_home_goals"))
            away_goals = int(row.get("actual_away_goals"))
        except (TypeError, ValueError, OverflowError):
            continue
        incorrect += 1
        classification = classify_prediction_error(
            {
                **dict(row),
                "probabilities": {
                    "home": probabilities["home_win"],
                    "draw": probabilities["draw"],
                    "away": probabilities["away_win"],
                },
                "flags": list(row.get("flags") or []),
                "blockers": list(row.get("blockers") or []),
            },
            actual_home_goals=home_goals,
            actual_away_goals=away_goals,
        )
        for category in classification.get("categories") or []:
            group = groups.setdefault(category, {"count": 0, "reasons": []})
            group["count"] += 1
            reason = (classification.get("reasons") or {}).get(category)
            if reason and reason not in group["reasons"]:
                group["reasons"].append(reason)
    ordered = [
        {"category": category, "count": data["count"], "reasons": data["reasons"][:3]}
        for category, data in sorted(
            groups.items(), key=lambda item: (-item[1]["count"], item[0])
        )
    ]
    return {
        "taxonomy_version": "prediction-error-taxonomy-v1",
        "incorrect_forecasts": incorrect,
        "sample_status": (
            "insufficient_sample" if incorrect < MIN_COMPETITION_SAMPLE else "descriptive_sample"
        ),
        "minimum_matches": MIN_COMPETITION_SAMPLE,
        "categories": ordered[:3],
        "note": (
            "Post-hoc attribution from saved evidence only. Small samples are not a "
            "model-skill or causality claim."
        ),
    }


def evaluate_prediction_ledger(records: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Evaluate one latest valid pre-kickoff forecast per identifiable fixture.

    Timestamp fields and serialized snapshot contents are the source of truth;
    imported boolean flags are not trusted for leakage protection.
    """
    rows = [dict(row) for row in records]
    eligibility_audit = {
        "records_total": len(rows),
        "invalid_probabilities": 0,
        "missing_prediction_timestamp": 0,
        "missing_kickoff_timestamp": 0,
        "at_or_after_kickoff": 0,
        "post_kickoff_forecast": 0,
        "superseded_forecasts": 0,
        "duplicate_forecast": 0,
        "missing_verification": 0,
        "valid_pre_kickoff_records": 0,
    }
    timestamp_eligible = []
    for row in rows:
        if _is_superseded(row):
            eligibility_audit["superseded_forecasts"] += 1
            continue
        probabilities = _valid_probabilities({
            "home_win": row.get("model_home_win"),
            "draw": row.get("model_draw"),
            "away_win": row.get("model_away_win"),
        })
        if probabilities is None:
            eligibility_audit["invalid_probabilities"] += 1
            continue
        predicted_at = _parse_datetime(row.get("predicted_at"))
        if predicted_at is None:
            eligibility_audit["missing_prediction_timestamp"] += 1
            continue
        kickoff_at = _parse_datetime(row.get("kickoff_at"))
        if kickoff_at is None:
            eligibility_audit["missing_kickoff_timestamp"] += 1
            continue
        if predicted_at >= kickoff_at:
            eligibility_audit["at_or_after_kickoff"] += 1
            eligibility_audit["post_kickoff_forecast"] += 1
            continue
        eligibility_audit["valid_pre_kickoff_records"] += 1
        timestamp_eligible.append(row)

    # One active forecast per (fixture, stage), then one scored forecast per
    # fixture so early/updated/final stages do not inflate the model sample.
    latest_by_fixture_stage: dict[tuple[str, str], dict[str, Any]] = {}
    unidentifiable: list[dict[str, Any]] = []
    for row in timestamp_eligible:
        identity = _fixture_identity(row)
        if identity is None:
            unidentifiable.append(row)
            continue
        key = (identity, _forecast_stage(row))
        previous = latest_by_fixture_stage.get(key)
        current_time = _parse_datetime(row.get("predicted_at"))
        previous_time = _parse_datetime(previous.get("predicted_at")) if previous else None
        if previous is None or (current_time and (previous_time is None or current_time > previous_time)):
            latest_by_fixture_stage[key] = row

    eligibility_audit["duplicate_forecast"] = (
        len(timestamp_eligible) - len(latest_by_fixture_stage) - len(unidentifiable)
    )
    latest_by_fixture: dict[str, dict[str, Any]] = {}
    for row in latest_by_fixture_stage.values():
        identity = _fixture_identity(row)
        if identity is None:
            unidentifiable.append(row)
            continue
        previous = latest_by_fixture.get(identity)
        current_time = _parse_datetime(row.get("predicted_at"))
        previous_time = _parse_datetime(previous.get("predicted_at")) if previous else None
        if previous is None or (current_time and (previous_time is None or current_time > previous_time)):
            latest_by_fixture[identity] = row

    eligible = list(latest_by_fixture.values())
    score_present = [
        row for row in eligible
        if outcome_from_score(row.get("actual_home_goals"), row.get("actual_away_goals")) is not None
    ]
    completed = [row for row in score_present if _verified_actual_score(row) is not None]
    unverified_score_rows = [row for row in score_present if _verified_actual_score(row) is None]
    eligibility_audit["missing_verification"] = len(unverified_score_rows)
    opta_rows = [
        row for row in completed
        if _valid_probabilities({
            "home_win": row.get("opta_home_win"), "draw": row.get("opta_draw"),
            "away_win": row.get("opta_away_win"),
        }) is not None
        and _is_before_kickoff(row, "opta_captured_at")
    ]

    # One chronological row per identifiable, completed pre-match fixture.
    # This is descriptive history only; it never feeds the prediction engine.
    performance_history = []
    for row in completed:
        probabilities = _valid_probabilities({
            "home_win": row.get("model_home_win"),
            "draw": row.get("model_draw"),
            "away_win": row.get("model_away_win"),
        })
        actual = outcome_from_score(
            row.get("actual_home_goals"), row.get("actual_away_goals")
        )
        if probabilities is None or actual is None:
            continue
        picked_key = max(probabilities, key=probabilities.get)
        picked = {
            "home_win": "home", "draw": "draw", "away_win": "away"
        }[picked_key]
        one_match = _score_records([row], "model")
        performance_history.append({
            "kickoff_at": str(row.get("kickoff_at") or ""),
            "predicted_at": str(row.get("predicted_at") or ""),
            "competition": str(row.get("competition") or "Unknown"),
            "home_team": str(row.get("home_team") or "Unknown"),
            "away_team": str(row.get("away_team") or "Unknown"),
            "score": f"{row.get('actual_home_goals')}-{row.get('actual_away_goals')}",
            "actual_outcome": actual,
            "predicted_outcome": picked,
            "correct": picked == actual,
            "top_confidence_pct": round(probabilities[picked_key] * 100, 2),
            "brier": one_match["multiclass_brier"],
            "log_loss": one_match["log_loss"],
        })
    performance_history.sort(
        key=lambda item: _parse_datetime(item["kickoff_at"]) or datetime.min.replace(tzinfo=UTC)
    )
    player_snapshots = [
        row for row in eligible
        if _is_before_kickoff(row, "player_snapshot_at") and _json_player_records(row)
    ]
    team_snapshots = [
        row for row in eligible
        if _is_before_kickoff(row, "player_snapshot_at") and _json_team_season_records(row)
    ]
    availability_snapshots = [
        row for row in eligible
        if _is_before_kickoff(row, "availability_snapshot_at")
        and _json_complete_availability_snapshot(row)
    ]
    eligibility_audit.update({
        "unidentifiable_pre_match_records": len(unidentifiable),
        "duplicate_records_excluded": len(timestamp_eligible) - len(eligible) - len(unidentifiable),
        "unique_pre_match_fixtures": len(eligible),
        "completed_with_verified_scores": len(completed),
        "scores_present_but_unverified": len(unverified_score_rows),
        "awaiting_valid_score": len(eligible) - len(score_present),
    })
    return {
        "records_total": len(rows),
        "eligibility_audit": eligibility_audit,
        "pre_match_prediction_records": len(timestamp_eligible),
        "pre_match_predictions": len(eligible),
        "duplicate_records_excluded": len(timestamp_eligible) - len(eligible) - len(unidentifiable),
        "unidentifiable_pre_match_records": len(unidentifiable),
        "completed_pre_match_predictions": len(completed),
        "unverified_score_records": len(unverified_score_rows),
        "player_snapshots_pre_kickoff": len(player_snapshots),
        "team_snapshots_pre_kickoff": len(team_snapshots),
        "availability_snapshots_pre_kickoff": len(availability_snapshots),
        "availability_snapshot_coverage_by_competition": {
            competition: sum(
                1 for row in availability_snapshots
                if str(row.get("competition") or "") == competition
            )
            for competition in sorted({
                str(row.get("competition") or "") for row in availability_snapshots
            })
        },
        "team_snapshot_competitions": len({str(row.get("competition") or "") for row in team_snapshots}),
        "player_snapshot_competitions": len({
            str(row.get("competition") or "") for row in player_snapshots
        }),
        "player_snapshot_coverage_by_competition": {
            competition: sum(1 for row in player_snapshots
                             if str(row.get("competition") or "") == competition)
            for competition in sorted({str(row.get("competition") or "")
                                        for row in player_snapshots})
        },
        "model_metrics_by_competition": {
            competition: _competition_metrics(
                [row for row in completed if str(row.get("competition") or "") == competition]
            )
            for competition in sorted({str(row.get("competition") or "") for row in completed})
        },
        "error_attribution": _error_attribution(completed),
        "evaluation_sample_assessment": _evaluation_sample_assessment(len(completed)),
        "model": _score_records(completed, "model"),
        "market_metrics": {
            "over_1_5": _score_binary_market(
                completed, "model_over_1_5", lambda home, away: home + away >= 2
            ),
            "over_2_5": _score_binary_market(
                completed, "model_over_2_5", lambda home, away: home + away >= 3
            ),
            "btts_yes": _score_binary_market(
                completed, "model_btts_yes", lambda home, away: home > 0 and away > 0
            ),
        },
        "top_outcome_calibration": _top_outcome_calibration(completed, "model"),
        "confidence_bucket_hit_rate": _top_outcome_calibration(completed, "model")["bins"],
        "performance_history": performance_history,
        "opta_same_fixtures": _score_records(opta_rows, "opta"),
        "opta_comparable_fixtures": len(opta_rows),
        "opta_comparison_note": "Opta is scored only on the same deduplicated completed fixtures as the model.",
    }


def _stage_probability_percentages(stage: Mapping[str, Any]) -> tuple[float, float, float] | None:
    probabilities = stage.get("probabilities") or {}
    try:
        values = tuple(float(probabilities[key]) for key in ("home", "draw", "away"))
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if any(not isfinite(value) or value < 0 or value > 1 for value in values):
        return None
    if abs(sum(values) - 1.0) > 1e-6:
        return None
    return tuple(round(value * 100.0, 6) for value in values)


def _non_negative_score(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        score = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return score if score >= 0 else None


def _latest_verified_result(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any] | None:
    valid = []
    for row in rows:
        recorded_at = _parse_datetime(row.get("recorded_at"))
        if recorded_at is None or not _is_utc_timestamp(row.get("recorded_at")):
            continue
        if not str(row.get("evidence_id") or "").strip():
            continue
        if _non_negative_score(row.get("home_score")) is None:
            continue
        if _non_negative_score(row.get("away_score")) is None:
            continue
        valid.append((recorded_at, dict(row)))
    if not valid:
        return None
    latest_at = max(recorded_at for recorded_at, _ in valid)
    latest = [row for recorded_at, row in valid if recorded_at == latest_at]
    scores = {
        (_non_negative_score(row.get("home_score")), _non_negative_score(row.get("away_score")))
        for row in latest
    }
    return latest[0] if len(scores) == 1 else None


def load_openfooty_ledger_rows(
    database_url: str,
    *,
    openfooty_database_url: str | None = None,
    stage_loader=None,
    result_loader=None,
    fixture_loader=None,
) -> list[dict[str, Any]]:
    """Join immutable app stages to verified OpenFooty results.

    ``database_url`` is the app database that owns ``prediction_stages``.
    ``openfooty_database_url`` (or ``OPENFOOTY_APP_READONLY_DATABASE_URL``)
    owns the ``openfooty.v_prediction_*`` views. The join is performed in
    Python on the canonical fixture UUID; no cross-database SQL is attempted.
    """
    if not database_url:
        raise ValueError("DATABASE_URL is required for OpenFooty ledger rows.")
    if stage_loader is None:
        from prediction_stage_postgres import load_prediction_stages

        stage_loader = load_prediction_stages
    if result_loader is None or fixture_loader is None:
        from openfooty_neon_reader import (
            load_openfooty_fixtures,
            load_openfooty_results,
        )

        result_loader = result_loader or load_openfooty_results
        fixture_loader = fixture_loader or load_openfooty_fixtures
    neon_url = (
        openfooty_database_url
        or os.environ.get("OPENFOOTY_APP_READONLY_DATABASE_URL")
        or ""
    ).strip()
    if not neon_url:
        raise ValueError(
            "OPENFOOTY_APP_READONLY_DATABASE_URL is required for OpenFooty results."
        )

    stages = [dict(stage) for stage in stage_loader(database_url)]
    fixture_ids = sorted({
        str(stage.get("fixture_id") or "").strip()
        for stage in stages
        if _is_canonical_uuid(stage.get("fixture_id"))
    })
    if not fixture_ids:
        return []
    fixtures = {
        str(fixture.get("fixture_id") or "").strip(): dict(fixture)
        for fixture in fixture_loader(neon_url, fixture_ids)
    }
    results: dict[str, list[dict[str, Any]]] = {}
    for result in result_loader(neon_url, fixture_ids):
        results.setdefault(str(result.get("fixture_id") or "").strip(), []).append(dict(result))

    ledger: list[dict[str, Any]] = []
    for stage in stages:
        fixture_id = str(stage.get("fixture_id") or "").strip()
        stage_name = str(stage.get("stage") or "").strip()
        if not _is_canonical_uuid(fixture_id) or not stage_name:
            continue
        fixture = fixtures.get(fixture_id)
        if fixture is None:
            continue
        result = _latest_verified_result(results.get(fixture_id, []))
        if result is None:
            continue
        stage_kickoff = _parse_datetime(stage.get("kickoff_at_utc"))
        fixture_kickoff = _parse_datetime(fixture.get("kickoff_utc"))
        predicted_at = _parse_datetime(stage.get("predicted_at_utc"))
        if (
            stage_kickoff is None
            or fixture_kickoff is None
            or stage_kickoff != fixture_kickoff
            or predicted_at is None
            or predicted_at >= stage_kickoff
        ):
            continue
        probabilities = _stage_probability_percentages(stage)
        if probabilities is None:
            continue
        home_score = _non_negative_score(result.get("home_score"))
        away_score = _non_negative_score(result.get("away_score"))
        if home_score is None or away_score is None:
            continue
        competition_id = str(fixture.get("competition_id") or "").strip()
        season_id = str(fixture.get("season_id") or "").strip()
        home_team_id = str(fixture.get("home_team_id") or "").strip()
        away_team_id = str(fixture.get("away_team_id") or "").strip()
        if not all((competition_id, season_id, home_team_id, away_team_id)):
            continue
        ledger.append({
            "record_id": f"openfooty:{fixture_id}:{stage_name}",
            "fixture_id": fixture_id,
            "fixture_provider": "openfooty",
            "stage": stage_name,
            "competition": (
                fixture.get("competition_name")
                or fixture.get("competition_key")
                or competition_id
            ),
            "season": fixture.get("season_name") or fixture.get("season_key") or season_id,
            "league_id": competition_id,
            "season_id": season_id,
            "home_team_id": home_team_id,
            "away_team_id": away_team_id,
            "home_team": fixture.get("home_team") or "",
            "away_team": fixture.get("away_team") or "",
            "kickoff_at": stage.get("kickoff_at_utc"),
            "predicted_at": stage.get("predicted_at_utc"),
            "model_version": stage.get("model_version"),
            "mapping_version": stage.get("mapping_version"),
            "model_home_win": probabilities[0],
            "model_draw": probabilities[1],
            "model_away_win": probabilities[2],
            "actual_home_goals": home_score,
            "actual_away_goals": away_score,
            "actual_result_provider": "openfooty",
            "actual_result_fixture_id": fixture_id,
            "actual_result_verification": OPENFOOTY_RESULT_VERIFICATION,
            "actual_result_verified_at": result.get("recorded_at"),
            "actual_result_recorded_at": result.get("recorded_at"),
            "actual_result_evidence_id": result.get("evidence_id"),
            "actual_result_source_url": result.get("source_url"),
            "actual_result_basis": result.get("result_basis"),
            "actual_result_competition_id": competition_id,
            "actual_result_season_id": season_id,
            "actual_result_home_team_id": home_team_id,
            "actual_result_away_team_id": away_team_id,
        })
    return ledger



IMMUTABLE_PREDICTION_FIELDS = frozenset({
    "feature_snapshot_schema_version", "feature_snapshot_at",
    "feature_snapshot_before_kickoff", "feature_snapshot_json",
    "prediction_action_enabled", "prediction_readiness_decision_json",
    "prediction_component_readiness_json",
    "fixture_identity_schema_version", "fixture_identity_status"
})


def merge_prediction_records(
    existing: Iterable[Mapping[str, Any]], incoming: Iterable[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Merge exported ledgers by stable record ID without overwriting known outcomes."""
    merged: dict[str, dict[str, Any]] = {}
    for row in list(existing) + list(incoming):
        record = dict(row)
        key = str(record.get("record_id") or "")
        if not key:
            continue
        if key not in merged:
            merged[key] = record
            continue
        for field, value in record.items():
            if field in IMMUTABLE_PREDICTION_FIELDS and merged[key].get(field) not in (None, ""):
                continue
            if value is None or value == "":
                continue
            try:
                if value != value:  # noqa: PLR0124 - pandas/numpy NaN from imported CSV cells
                    continue
            except (TypeError, ValueError):
                pass
            merged[key][field] = value
    return list(merged.values())
