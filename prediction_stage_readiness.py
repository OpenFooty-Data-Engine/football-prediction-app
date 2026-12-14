"""Horizon-aware prediction readiness for the three forecast stages.

Implements the readiness rules from Football_Prediction_Minimum_Requirements.pdf
(page 3) with a stage argument. It is deliberately evidence-only: it never
calculates a score, a probability, or an invented value.

The result states are ``FULL``, ``LIMITED``, ``BLOCKED`` and ``SCORES_ONLY``.
``SCORES_ONLY`` means the evidence can support component scores but no fitted
probability mapping exists, so no calibrated probability may be shown.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

from prediction_policy import (
    STAGES,
    availability_unknown_allowed,
    load_policy,
    stage_window,
)

POSTPONED_STATES = frozenset({"postponed", "cancelled", "canceled", "abandoned", "suspended"})
CONFIRMED_STATES = frozenset({"scheduled", "confirmed", "fixture_confirmed"})
TACTICS_STATES = frozenset({"measured", "provisional", "rule_scored"})


def _utc(value: Any) -> datetime | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _team_block(
    side: str,
    team: Any,
    *,
    thresholds: Mapping[str, Mapping[str, int]],
    provisional_min: int,
) -> tuple[list[str], list[str], bool]:
    blockers: list[str] = []
    flags: list[str] = []
    if not isinstance(team, Mapping):
        return [f"{side}:team_evidence_missing"], [], False

    if team.get("missing_results"):
        blockers.append(f"{side}:STALE_RESULTS")

    for key, threshold_name in (
        ("matches", "recent_matches"),
        ("venue", "venue_matches"),
        ("rated_opps", "rated_opponents"),
    ):
        value = team.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            blockers.append(f"{side}:{key}_missing")
            continue
        minimum = thresholds[threshold_name]["minimum"]
        full = thresholds[threshold_name]["full"]
        if value < minimum:
            blockers.append(f"{side}:{key}")
        elif value < full:
            flags.append(f"{side}:few_{key}")

    tactics = team.get("tactics")
    if tactics is None:
        blockers.append(f"{side}:NO_TACTICS")
    elif tactics not in TACTICS_STATES:
        blockers.append(f"{side}:tactics_invalid")
    elif tactics == "provisional":
        reviewed = team.get("tactics_matches_reviewed")
        if isinstance(reviewed, bool) or not isinstance(reviewed, int) or reviewed < provisional_min:
            blockers.append(f"{side}:tactics_insufficient_review")
        else:
            flags.append(f"{side}:tactics_provisional")

    # Unknown availability is reported, never treated as available, and never
    # blocks a forecast at any stage per the approved policy.
    if team.get("availability") is None:
        flags.append(f"{side}:availability_unknown")

    return blockers, flags, bool(team.get("xi"))


def assess_stage_readiness(
    evidence: Mapping[str, Any],
    *,
    stage: str,
    policy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the readiness state for one fixture at one forecast stage."""
    if stage not in STAGES:
        raise ValueError(f"Unknown prediction stage: {stage!r}")
    if not isinstance(evidence, Mapping):
        raise ValueError("Evidence must be an object.")
    current = policy or load_policy()
    thresholds = current["thresholds"]
    provisional_min = int(thresholds["provisional_tactics_min_matches_reviewed"])

    blockers: list[str] = []
    flags: list[str] = []

    kickoff = _utc(evidence.get("kickoff"))
    predicted_at = _utc(evidence.get("predicted_at"))
    if not evidence.get("fixture_ok"):
        blockers.append("FIXTURE")
    if kickoff is None:
        blockers.append("FIXTURE_KICKOFF_UNKNOWN")
    if predicted_at is None:
        blockers.append("FIXTURE_PREDICTED_AT_UNKNOWN")
    elif kickoff is not None and predicted_at >= kickoff:
        blockers.append("FIXTURE")

    lifecycle = str(evidence.get("lifecycle_status") or "scheduled").strip().casefold()
    if lifecycle in POSTPONED_STATES:
        blockers.append(f"FIXTURE_{lifecycle.upper()}")
    elif lifecycle not in CONFIRMED_STATES:
        blockers.append("FIXTURE_UNCONFIRMED")
    if evidence.get("kickoff_may_move"):
        flags.append("KICKOFF_MAY_MOVE")

    home_blockers, home_flags, home_xi = _team_block(
        "home", evidence.get("home"), thresholds=thresholds, provisional_min=provisional_min
    )
    away_blockers, away_flags, away_xi = _team_block(
        "away", evidence.get("away"), thresholds=thresholds, provisional_min=provisional_min
    )
    blockers.extend(home_blockers)
    blockers.extend(away_blockers)
    flags.extend(home_flags)
    flags.extend(away_flags)

    if stage == "final" and not (home_xi and away_xi):
        blockers.append("NO_CONFIRMED_XI")

    if kickoff is not None and predicted_at is not None:
        days_before = (kickoff - predicted_at).total_seconds() / 86400
        window = stage_window(stage, current)
        if "min_days_before_kickoff" in window:
            if not (
                window["min_days_before_kickoff"]
                <= days_before
                <= window["max_days_before_kickoff"]
            ):
                flags.append("STAGE_WINDOW_MISMATCH")

    blockers = sorted(set(blockers))
    flags = sorted(set(flags))

    if blockers:
        status = "BLOCKED"
    elif not evidence.get("mapping_fitted"):
        status = "SCORES_ONLY"
    elif flags:
        status = "LIMITED"
    else:
        status = "FULL"

    evidence_level = {
        "FULL": "full",
        "LIMITED": "limited",
        "SCORES_ONLY": "limited",
        "BLOCKED": "blocked",
    }[status]

    return {
        "status": status,
        "stage": stage,
        "policy_version": current["policy_version"],
        "evidence_level": evidence_level,
        "blockers": blockers,
        "flags": flags,
        "availability_unknown_allowed": availability_unknown_allowed(stage, current),
        "kickoff_utc": kickoff.isoformat() if kickoff else None,
        "predicted_at_utc": predicted_at.isoformat() if predicted_at else None,
        "model_impact": "Readiness only. No score, weight, or probability is calculated here.",
    }


def readiness(
    evidence: Mapping[str, Any],
    *,
    stage: str = "early",
    policy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Backwards-friendly alias for :func:`assess_stage_readiness`."""
    return assess_stage_readiness(evidence, stage=stage, policy=policy)
