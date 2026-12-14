"""Re-shape an OpenFooty v3 response into the horizon-aware readiness input.

The engine owns the evidence. This module only maps it onto the keys
``prediction_stage_readiness`` expects. It never scores, imputes, or invents a
value: a missing count stays missing and becomes an explicit blocker.
"""
from __future__ import annotations

from typing import Any, Mapping


def _coverage_count(profile: Mapping[str, Any], key: str) -> int | None:
    coverage = profile.get("evidence_coverage")
    if not isinstance(coverage, Mapping):
        return None
    block = coverage.get(key)
    if not isinstance(block, Mapping):
        return None
    count = block.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        return None
    return count


def _starting_xi(availability: Mapping[str, Any]) -> bool:
    confirmed = availability.get("starting_xi_confirmed")
    if isinstance(confirmed, bool):
        return confirmed
    players = availability.get("players")
    if not isinstance(players, list):
        return False
    return sum(
        1
        for player in players
        if isinstance(player, Mapping) and player.get("starting") is True
    ) >= 11


def _team_evidence(profile: Any) -> dict[str, Any] | None:
    if not isinstance(profile, Mapping):
        return None
    tactics = profile.get("tactics")
    tactics = tactics if isinstance(tactics, Mapping) else {}
    basis = tactics.get("assessment_basis")
    reviewed = tactics.get("matches_reviewed")
    availability = profile.get("availability")
    availability = availability if isinstance(availability, Mapping) else {}
    status = availability.get("status")
    return {
        "matches": _coverage_count(profile, "recent_matches"),
        "venue": _coverage_count(profile, "venue_matches"),
        "rated_opps": _coverage_count(profile, "rated_opponents"),
        "tactics": basis if basis in {"measured", "provisional", "rule_scored"} else None,
        "tactics_matches_reviewed": (
            reviewed
            if isinstance(reviewed, int) and not isinstance(reviewed, bool)
            else None
        ),
        # Unknown is never availability. A confirmed status is passed through.
        "availability": None if status in (None, "unknown") else status,
        "xi": _starting_xi(availability),
        "missing_results": False,
    }


def build_stage_readiness_evidence(
    response: Mapping[str, Any],
    *,
    stage: str,
    predicted_at_utc: str,
    mapping_fitted: bool = False,
    selected_fixture_id: str | None = None,
) -> dict[str, Any]:
    """Return the ``assess_stage_readiness`` input for one v3 response."""
    if not isinstance(response, Mapping):
        raise ValueError("response must be an object")

    fixture = response.get("fixture")
    fixture = fixture if isinstance(fixture, Mapping) else {}
    identity = fixture.get("canonical_identity")
    identity = identity if isinstance(identity, Mapping) else {}
    lifecycle = fixture.get("lifecycle")
    lifecycle = lifecycle if isinstance(lifecycle, Mapping) else {}
    kickoff_block = fixture.get("kickoff")
    kickoff_block = kickoff_block if isinstance(kickoff_block, Mapping) else {}
    readiness = response.get("fixture_readiness")
    readiness = readiness if isinstance(readiness, Mapping) else {}
    profiles = response.get("team_profiles")
    profiles = profiles if isinstance(profiles, Mapping) else {}

    response_fixture_id = identity.get("fixture_id")
    fixture_ok = (
        response.get("response_status") == "DATA_AVAILABLE"
        and identity.get("status") == "evidence_reviewed"
        and response_fixture_id is not None
        and readiness.get("selection_ready") is True
        and (selected_fixture_id is None or response_fixture_id == selected_fixture_id)
    )

    kickoff_exact = kickoff_block.get("evidence_status") == "exact"
    schedule_evidence = fixture.get("schedule_evidence")
    schedule_conflict = (
        isinstance(schedule_evidence, Mapping)
        and schedule_evidence.get("kickoff_evidence_status") not in (None, "exact")
    )
    confirmation = lifecycle.get("confirmation_status")

    return {
        "fixture_ok": fixture_ok,
        "kickoff": kickoff_block.get("kickoff_at_utc") if kickoff_exact else None,
        "predicted_at": predicted_at_utc,
        "lifecycle_status": lifecycle.get("confirmed_status") or "unknown",
        "kickoff_may_move": (
            confirmation != "confirmed" or not kickoff_exact or schedule_conflict
        ),
        "mapping_fitted": bool(mapping_fitted),
        "home": _team_evidence(profiles.get("home")),
        "away": _team_evidence(profiles.get("away")),
    }
