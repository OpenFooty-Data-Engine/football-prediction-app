"""Readiness evidence aggregation module."""

from typing import Dict, Any


class ReadinessAggregator:
    def assess(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        teams = payload.get("teams", [])
        freshness = payload.get("freshness_hours", 0)
        max_freshness = payload.get(
            "max_freshness_hours", 24
        )  # explicit operator threshold

        blockers = []
        if len(teams) < 2:
            blockers.append("insufficient_teams")
        if freshness > max_freshness:
            blockers.append("stale_evidence")

        status = "prediction_ready"
        if blockers:
            status = "not_ready"

        return {
            "status": status,
            "blockers": blockers,
            "freshness_hours": freshness,
            "teams_evaluated": len(teams),
        }
