"""Classify the source of an incorrect forecast from its saved evidence.

Post-match attribution only. It never rewrites a saved forecast, a weight or a
mapping, and every category cites the record field that supports it. When no
specific field supports a cause, the residual is ``random_match_variation``.
"""
from __future__ import annotations

from typing import Any, Mapping

TAXONOMY_VERSION = "prediction-error-taxonomy-v1"
ERROR_CATEGORIES = (
    "incorrect_team_strength_estimate",
    "poor_recent_form_representation",
    "incorrect_opponent_strength_estimate",
    "tactical_mismatch",
    "player_availability_changes",
    "unexpected_team_selection",
    "data_quality_failure",
    "fixture_or_schedule_error",
    "random_match_variation",
)
# Most actionable first; random variation is the residual.
PRIORITY = (
    "data_quality_failure",
    "fixture_or_schedule_error",
    "unexpected_team_selection",
    "player_availability_changes",
    "tactical_mismatch",
    "incorrect_opponent_strength_estimate",
    "poor_recent_form_representation",
    "incorrect_team_strength_estimate",
    "random_match_variation",
)
DATA_QUALITY_MARKERS = ("STALE_RESULTS", "invalid", "stale", "conflict", "missing")


def _outcome(home: int, away: int) -> str:
    if home > away:
        return "home"
    if home == away:
        return "draw"
    return "away"


def _goals(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _signals(
    record: Mapping[str, Any], actual: str, post_match: Mapping[str, Any]
) -> dict[str, str]:
    flags = {str(item) for item in (record.get("flags") or [])}
    blockers = {str(item) for item in (record.get("blockers") or [])}
    post = post_match or {}
    signals: dict[str, str] = {}

    quality = sorted(
        item
        for item in flags | blockers
        if any(marker.casefold() in item.casefold() for marker in DATA_QUALITY_MARKERS)
    )
    if quality:
        signals["data_quality_failure"] = "evidence flagged: " + ", ".join(quality)

    kickoff = record.get("kickoff_at_utc")
    kickoff_changed = (
        isinstance(post.get("kickoff_at_utc"), str)
        and isinstance(kickoff, str)
        and post["kickoff_at_utc"] != kickoff
    )
    if "KICKOFF_MAY_MOVE" in flags or kickoff_changed or post.get("status") in {
        "postponed", "abandoned", "cancelled"
    }:
        signals["fixture_or_schedule_error"] = (
            "kickoff was provisional or changed after the forecast"
        )

    if post.get("lineup_changed") is True:
        signals["unexpected_team_selection"] = (
            "confirmed line-up differed from the forecast expectation"
        )

    if any(item.endswith(":availability_unknown") for item in flags) or (
        post.get("availability_changed") is True
    ):
        signals["player_availability_changes"] = (
            "availability was unknown at forecast time or changed afterwards"
        )

    if any(item.endswith(":tactics_provisional") for item in flags) or any(
        item.endswith(":NO_TACTICS") for item in blockers
    ):
        signals["tactical_mismatch"] = (
            "tactical assessment was provisional or unavailable"
        )

    if any(item.endswith(":few_rated_opps") for item in flags) or any(
        item.endswith(":rated_opps") for item in blockers
    ):
        signals["incorrect_opponent_strength_estimate"] = (
            "opponent-strength coverage was limited"
        )

    if any(item.endswith(":few_matches") for item in flags) or any(
        item.endswith(":matches") for item in blockers
    ):
        signals["poor_recent_form_representation"] = "recent-match coverage was limited"

    difference = (record.get("component_difference") or {}).get("difference")
    if isinstance(difference, (int, float)) and not isinstance(difference, bool):
        if (difference >= 10 and actual == "away") or (
            difference <= -10 and actual == "home"
        ):
            signals["incorrect_team_strength_estimate"] = (
                f"weighted difference {difference} pointed the other way"
            )
    return signals


def classify_prediction_error(
    record: Mapping[str, Any],
    *,
    actual_home_goals: Any,
    actual_away_goals: Any,
    post_match: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the evidence-backed error categories for one saved forecast."""
    if not isinstance(record, Mapping):
        raise ValueError("record must be an object")
    home = _goals(actual_home_goals, "actual_home_goals")
    away = _goals(actual_away_goals, "actual_away_goals")
    actual = _outcome(home, away)
    base = {
        "taxonomy_version": TAXONOMY_VERSION,
        "fixture_id": record.get("fixture_id"),
        "actual_outcome": actual,
        "actual_score": f"{home}-{away}",
    }
    probabilities = record.get("probabilities")
    if not isinstance(probabilities, Mapping) or not all(
        key in probabilities for key in ("home", "draw", "away")
    ):
        return {
            **base,
            "status": "no_probability",
            "correct": None,
            "predicted_outcome": None,
            "categories": [],
            "primary": None,
            "reasons": {},
            "evidence_based": True,
            "note": "No probability was saved, so there is no forecast error to classify.",
        }
    predicted = max(("home", "draw", "away"), key=lambda key: probabilities[key])
    base["predicted_outcome"] = predicted
    if predicted == actual:
        return {
            **base,
            "status": "correct",
            "correct": True,
            "categories": [],
            "primary": None,
            "reasons": {},
            "evidence_based": True,
            "note": "The forecast matched the verified result; no error classification.",
        }
    signals = _signals(record, actual, post_match or {})
    categories = [category for category in PRIORITY if category in signals]
    if "random_match_variation" not in categories:
        categories.append("random_match_variation")
        signals["random_match_variation"] = (
            "no specific evidence-backed cause; residual match variation"
        )
    return {
        **base,
        "status": "incorrect",
        "correct": False,
        "categories": categories,
        "primary": categories[0],
        "reasons": {category: signals[category] for category in categories},
        "evidence_based": True,
        "note": (
            "Post-hoc attribution from the saved evidence; forecasts are never "
            "rewritten to improve their record."
        ),
    }


def classify_stage_records(
    records: list[Mapping[str, Any]],
    results_by_fixture: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Classify every stored stage that has a verified final score."""
    classified = []
    for record in records:
        result = results_by_fixture.get(record.get("fixture_id"))
        if not isinstance(result, Mapping):
            continue
        classified.append(
            classify_prediction_error(
                record,
                actual_home_goals=result.get("home_goals"),
                actual_away_goals=result.get("away_goals"),
                post_match=result.get("post_match"),
            )
        )
    return classified
